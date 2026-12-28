import logging
import time

from .nomes import extrair_sni, normalizar_dominio, normalizar_mac, tamanho_registro_tls

registro = logging.getLogger("monitor")
MAX_FLUXOS = 500
MAX_REGISTRO = 16384


class Captura:
    def __init__(self, estado):
        from scapy import all as s
        self.s = s
        self.estado = estado
        self.fluxos = {}

    def lados(self, pkt, ip, v6):
        e, s = self.estado, self.s
        if s.Ether not in pkt:
            return None, None, "", ""
        mac_o, mac_d = normalizar_mac(pkt[s.Ether].src), normalizar_mac(pkt[s.Ether].dst)
        if not mac_d:
            return None, None, "", ""
        if v6:
            if not e.gateway_mac or mac_o == mac_d:
                return None, None, "", ""
            origem = mac_o != e.gateway_mac and mac_d == e.gateway_mac
            destino = mac_o == e.gateway_mac and mac_d != e.gateway_mac
            return (e.pegar(mac_o) if origem else None, e.pegar(mac_d) if destino else None, ip.src, ip.dst)
        origem, destino = e.local(ip.src), e.local(ip.dst)
        if origem == destino:
            return None, None, "", ""
        return (e.pegar(mac_o, ip.src) if origem else None, e.pegar(mac_d, ip.dst) if destino else None,
                ip.src, ip.dst)

    def receber(self, pkt):
        self.estado.pacotes += 1
        try:
            with self.estado.lock:
                self.tratar(pkt)
        except Exception as erro:
            registro.debug("Pacote ignorado: %s", erro)

    def tratar(self, pkt):
        e, s = self.estado, self.s
        if s.ARP in pkt:
            self.arp(pkt[s.ARP])
            return
        v6 = s.IPv6 in pkt
        if not v6 and s.IP not in pkt:
            return
        ip = pkt[s.IPv6] if v6 else pkt[s.IP]
        if s.UDP in pkt:
            self.nomes_locais(pkt, ip, v6)
        saindo, entrando, origem, destino = self.lados(pkt, ip, v6)
        tamanho = getattr(pkt, "wirelen", None) or len(pkt)
        if saindo:
            e.trafego(saindo, destino, up=tamanho)
        elif entrando:
            e.trafego(entrando, origem, down=tamanho)

        if s.UDP in pkt and s.DNS in pkt:
            self.dns(pkt[s.UDP], pkt[s.DNS], saindo or (None if v6 else e.por_ip(ip.src)))
        if s.TCP in pkt:
            tcp = pkt[s.TCP]
            if int(tcp.flags) & 0x12 == 0x02 and e.regras:
                if entrando:
                    e.regras.entrada(entrando, tcp.dport, origem, via="rede")
                elif saindo and saindo.mac != e.meu_mac:
                    e.regras.varredura_portas(saindo, destino, tcp.dport)
            if saindo and tcp.dport == 443:
                self.https(saindo, origem, destino, tcp)

    def arp(self, a):
        e = self.estado
        mac = normalizar_mac(a.hwsrc)
        if not mac or not e.local(a.psrc):
            return
        if a.psrc == e.gateway and not e.aprender_gateway(mac):
            return
        d = e.pegar(mac, a.psrc)
        if d and a.op == 1 and e.regras and mac not in (e.meu_mac, e.gateway_mac):
            e.regras.varredura_arp(d, a.pdst)

    def dns(self, udp, dns, cliente):
        porta = udp.sport if dns.qr else udp.dport
        if porta != 53:
            return
        if not dns.qr:
            if cliente and dns.qd:
                pergunta = dns.qd[0] if isinstance(dns.qd, list) else dns.qd
                self.estado.visitou(cliente, pergunta.qname)
            return
        consultado = ""
        if dns.qd:
            consultado = normalizar_dominio((dns.qd[0] if isinstance(dns.qd, list) else dns.qd).qname)
        for r in self.respostas(dns):
            if r.type in (1, 28):
                self.estado.lembrar_ip(r.rdata, consultado or r.rrname)

    @staticmethod
    def respostas(dns):
        an = dns.an or []
        if not isinstance(an, list):
            an = [an[i] for i in range(min(dns.ancount or 0, 50))]
        return [r for r in an[:50] if getattr(r, "type", 0) and hasattr(r, "rdata")]

    def nomes_locais(self, pkt, ip, v6):
        e, s = self.estado, self.s
        udp = pkt[s.UDP]
        if udp.sport == 5353 and s.DNS in pkt and pkt[s.DNS].qr and not v6:
            for r in self.respostas(pkt[s.DNS]):
                nome = r.rrname.decode("utf-8", "ignore").rstrip(".")
                if r.type == 1 and nome.endswith(".local") and str(r.rdata) == ip.src and e.local(ip.src):
                    d = e.por_ip(ip.src)
                    if d:
                        e.nomear(d, nome[:-6], "mDNS")
        elif udp.dport == 67 and s.DHCP in pkt:
            opcoes = {o[0]: o[1] for o in pkt[s.DHCP].options if isinstance(o, tuple) and len(o) >= 2}
            nome = opcoes.get("hostname")
            if nome:
                pedido = str(opcoes.get("requested_addr") or "")
                d = e.pegar(pkt[s.BOOTP].chaddr[:6].hex(), pedido if e.local(pedido) else "")
                if d:
                    e.nomear(d, nome.decode("utf-8", "ignore") if isinstance(nome, bytes) else nome, "DHCP")

    def https(self, d, origem, destino, tcp):
        carga = bytes(tcp.payload)
        chave = (origem, tcp.sport, destino)
        guardado = self.fluxos.pop(chave, None)
        if guardado:
            inicio, seq, dados = guardado
            if tcp.seq == seq + len(dados):
                carga = dados + carga
            elif carga:
                self.fluxos[chave] = guardado
                return
        else:
            inicio, seq = time.time(), tcp.seq
        total = tamanho_registro_tls(carga)
        if not total:
            return
        nome = extrair_sni(carga)
        if nome:
            self.estado.lembrar_ip(destino, nome)
            self.estado.visitou(d, nome)
        elif len(carga) < min(total, MAX_REGISTRO) and time.time() - inicio < 5:
            if len(self.fluxos) >= MAX_FLUXOS:
                self.fluxos.clear()
            self.fluxos[chave] = (inicio, seq, carga)


def escutar(estado, captura, placa, filtro, parar):
    from scapy.all import AsyncSniffer
    sniffer = AsyncSniffer(iface=placa, prn=captura.receber, store=False, filter=filtro,
                           started_callback=lambda: setattr(estado, "captura", "ligada"))
    sniffer.start()
    while not parar.wait(1):
        if not sniffer.thread.is_alive():
            raise sniffer.exception or RuntimeError("a captura parou")
    sniffer.stop(join=False)


def rodar_captura(estado, info, parar):
    try:
        from scapy.all import conf
        info["iface"] = next((i for i in conf.ifaces.values() if getattr(i, "ip", "") == info["ip"]), info["nome"])
        captura = Captura(estado)
        try:
            escutar(estado, captura, info["iface"], "arp or ip or ip6", parar)
        except Exception as e:
            if "libpcap" not in str(e):
                raise
            escutar(estado, captura, info["iface"], None, parar)
    except Exception as e:
        if not parar.is_set():
            estado.captura = "indisponível"
            registro.info("Captura indisponível, usando o modo básico: %s", e)
