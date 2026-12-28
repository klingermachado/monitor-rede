import random
import socket
import threading
import time

import pytest
from conftest import EU, OUTRO, ROTEADOR, regras, titulos
from scapy.all import ARP, BOOTP, DHCP, DNS, DNSQR, DNSRR, IP, TCP, UDP, Ether, IPv6, Raw

from monitor_rede.captura import Captura
from monitor_rede.estado import Estado
from monitor_rede.nomes import dominio_base, extrair_sni, normalizar_dominio, normalizar_mac
from monitor_rede.rede import alvos, ler_tabela_arp


def ola_tls(nome, enchimento=0):
    sni = nome.encode()
    extensoes = b""
    if enchimento:
        extensoes += b"\x00\x15" + enchimento.to_bytes(2, "big") + bytes(enchimento)
    lista = b"\x00" + len(sni).to_bytes(2, "big") + sni
    extensoes += b"\x00\x00" + (len(lista) + 2).to_bytes(2, "big") + len(lista).to_bytes(2, "big") + lista
    corpo = b"\x03\x03" + bytes(32) + b"\x00" + b"\x00\x02\x13\x01" + b"\x01\x00" + len(extensoes).to_bytes(2, "big") + extensoes
    mensagem = b"\x01" + len(corpo).to_bytes(3, "big") + corpo
    return b"\x16\x03\x01" + len(mensagem).to_bytes(2, "big") + mensagem


@pytest.fixture
def captura(monitor):
    monitor.banco.definir(registrar_sites=True)
    c = Captura(monitor.estado)
    return lambda *pacotes: [c.receber(Ether(bytes(p))) for p in pacotes]


def saida(ip="192.168.7.20", mac=OUTRO, destino="93.184.216.34"):
    return Ether(src=mac, dst=ROTEADOR) / IP(src=ip, dst=destino)


def entrada(ip="192.168.7.20", mac=OUTRO, origem="93.184.216.34"):
    return Ether(src=ROTEADOR, dst=mac) / IP(src=origem, dst=ip)


def test_consumo_ipv4_e_ipv6(monitor, captura):
    captura(entrada() / TCP(sport=443) / Raw(b"x" * 1000), saida() / TCP(dport=443, flags="A") / Raw(b"y" * 100))
    d = monitor.estado.disp[OUTRO]
    v4 = d.down_hoje, d.up_hoje
    assert v4 == (1054, 154)
    captura(Ether(src=ROTEADOR, dst=OUTRO) / IPv6(src="2606:4700::1", dst="2804:14c::20") / TCP() / Raw(b"x" * 1000),
            Ether(src=OUTRO, dst=ROTEADOR) / IPv6(src="2804:14c::20", dst="2606:4700::1") / TCP() / Raw(b"y" * 100))
    assert d.down_hoje > v4[0] + 1000 and d.up_hoje > v4[1] + 100
    assert len(monitor.estado.disp) == 1


def test_trafego_interno_nao_conta(monitor, captura):
    captura(Ether(src=OUTRO, dst=EU) / IP(src="192.168.7.20", dst="192.168.7.10") / TCP() / Raw(b"x" * 900))
    assert not monitor.estado.disp


def test_troca_de_ip_mantem_historico(monitor, captura):
    captura(entrada() / TCP() / Raw(b"x" * 500), entrada("192.168.7.99") / TCP() / Raw(b"x" * 500))
    assert list(monitor.estado.disp) == [OUTRO]
    assert monitor.estado.disp[OUTRO].ip == "192.168.7.99"


def test_repetidor_com_varios_ips_nao_mistura(monitor):
    monitor.estado.varredura([("192.168.7.30", OUTRO), ("192.168.7.31", OUTRO)])
    assert {d.ip for d in monitor.estado.disp.values()} == {"192.168.7.30", "192.168.7.31"}


def test_dados_sobrevivem_ao_reinicio(monitor, captura):
    captura(entrada() / TCP() / Raw(b"x" * 1000))
    monitor.estado.disp[OUTRO].apelido = "Caixa"
    monitor.estado.salvar()
    monitor.estado.salvar()
    novo = Estado(monitor.banco, monitor.info["rede"], monitor.info["gateway"])
    assert (novo.disp[OUTRO].apelido, novo.disp[OUTRO].down_hoje) == ("Caixa", 1054)


def test_dns_e_https(monitor, captura):
    pergunta = DNSQR(qname="www.exemplo.com.br")
    captura(saida(destino="8.8.8.8") / UDP(sport=5000, dport=53) / DNS(rd=1, qd=pergunta),
            entrada(origem="8.8.8.8") / UDP(sport=53, dport=5000) / DNS(
                qr=1, qd=pergunta, an=DNSRR(rrname="cdn.outro.net", rdata="93.184.216.34")),
            entrada() / TCP(sport=443) / Raw(b"x" * 1000))
    d = monitor.estado.disp[OUTRO]
    assert d.bytes_site["exemplo.com.br"] == 1054
    captura(saida() / TCP(sport=6000, dport=443, flags="PA") / Raw(ola_tls("loja.teste.com")))
    assert d.sites["teste.com"] == 1


def test_dns_para_o_roteador(monitor, captura):
    captura(Ether(src=OUTRO, dst=ROTEADOR) / IP(src="192.168.7.20", dst="192.168.7.1") / UDP(sport=5, dport=53)
            / DNS(rd=1, qd=DNSQR(qname="www.exemplo.com")))
    monitor.estado.pegar(OUTRO, "192.168.7.20")
    captura(Ether(src=OUTRO, dst=ROTEADOR) / IP(src="192.168.7.20", dst="192.168.7.1") / UDP(sport=5, dport=53)
            / DNS(rd=1, qd=DNSQR(qname="www.exemplo.com")))
    assert monitor.estado.disp[OUTRO].sites["exemplo.com"] == 1


def test_https_dividido_em_pacotes(monitor, captura):
    dados = ola_tls("dividido.com", 1700)
    captura(saida() / TCP(sport=7000, dport=443, flags="A", seq=100) / Raw(dados[:1400]),
            saida() / TCP(sport=7000, dport=443, flags="PA", seq=1500) / Raw(dados[1400:]))
    assert monitor.estado.disp[OUTRO].sites["dividido.com"] == 1


def test_nome_por_dhcp(monitor, captura):
    captura(Ether(src=OUTRO, dst="ff:ff:ff:ff:ff:ff") / IP(src="0.0.0.0", dst="255.255.255.255") / UDP(sport=68, dport=67)
            / BOOTP(chaddr=bytes.fromhex(OUTRO.replace(":", "")))
            / DHCP(options=[("message-type", "request"), ("requested_addr", "192.168.7.20"), ("hostname", b"TV-Sala"), "end"]))
    assert monitor.estado.disp[OUTRO].nome == "TV-Sala"


def test_falso_roteador_e_troca_legitima(monitor, captura):
    falso = Ether(src=OUTRO) / ARP(op=2, psrc="192.168.7.1", hwsrc=OUTRO)
    captura(falso)
    assert regras(monitor) == ["falso_roteador"]
    assert monitor.estado.gateway_mac == ROTEADOR
    id_ = monitor.regras.lista()["abertos"][0]["id"]
    assert monitor.regras.agir(id_, "permitir", monitor.estado)
    assert monitor.estado.gateway_mac == OUTRO
    captura(falso)
    assert "falso_roteador" not in regras(monitor)


def test_varreduras_e_entrada(monitor, captura):
    captura(*[Ether(src=OUTRO) / ARP(op=1, psrc="192.168.7.20", hwsrc=OUTRO, pdst=f"192.168.7.{i}") for i in range(2, 60)])
    captura(entrada(origem="45.9.9.9") / TCP(dport=3389, flags="S"))
    assert {"varredura", "entrada", "novo_dispositivo"} <= set(regras(monitor))
    assert any("Área de Trabalho Remota" in t for t in titulos(monitor))


def test_pacotes_estragados_nao_derrubam(monitor):
    c, sorte = Captura(monitor.estado), random.Random(3)
    bases = [bytes(saida() / TCP(dport=443) / Raw(ola_tls("a.com"))),
             bytes(entrada() / UDP(sport=53) / DNS(qr=1, qd=DNSQR(qname="a.com"), an=DNSRR(rrname="a.com", rdata="1.2.3.4")))]
    for _ in range(3000):
        b = bytearray(sorte.choice(bases))
        for _ in range(sorte.randint(1, 8)):
            b[sorte.randrange(len(b))] = sorte.randrange(256)
        c.receber(Ether(bytes(b[:sorte.randint(14, len(b))])))
    assert monitor.estado.pacotes == 3000
    for i in range(400):
        extrair_sni(ola_tls("a.com")[:i % 80])


def test_rede_cheia_de_macs_falsos_tem_limite(monitor):
    for i in range(6000):
        monitor.estado.pegar(f"3c:22:fb:{i >> 16:02x}:{i >> 8 & 255:02x}:{i & 255:02x}")
    assert len(monitor.estado.disp) == 5000


def test_tabela_arp_dos_sistemas():
    windows = ("Interface: 192.168.0.5 --- 0x4\r\n  192.168.0.1    a4-91-b1-00-00-01   dinâmico\r\n"
               "  224.0.0.22  01-00-5e-00-00-16 estático\r\n")
    mac = "? (192.168.0.1) at a4:91:b1:0:0:1 on en0 ifscope [ethernet]\n? (192.168.0.9) at (incomplete) on en0"
    assert ler_tabela_arp(windows) == ler_tabela_arp(mac) == [("192.168.0.1", "a4:91:b1:00:00:01")]


def test_varredura_nao_dispara_em_rede_enorme():
    import ipaddress
    assert len(alvos(ipaddress.ip_network("10.0.0.0/8"), "10.1.2.3")) == 253


def test_enderecos():
    assert dominio_base("www.loja.com.br") == "loja.com.br"
    assert dominio_base("a.b.exemplo.com") == "exemplo.com"
    assert normalizar_dominio(b"WWW.Exemplo.com.") == "www.exemplo.com"
    for ruim in ("<b>.com", "tv.local", "1.2.3.4", "x", "a" * 300 + ".com"):
        assert normalizar_dominio(ruim) == ""
    assert normalizar_mac("01:00:5e:00:00:01") == normalizar_mac("ff:ff:ff:ff:ff:ff") == ""


def test_aparelho_vigiado(monitor):
    d = monitor.estado.pegar(OUTRO, "192.168.7.20")
    d.vigiar, monitor.regras.inicio = 1, 0
    for _ in range(2):
        d.ultimo = time.time() - 600
        monitor.estado.tique()
        monitor.estado.tique()
        assert regras(monitor).count("ausente") == 1
        monitor.estado.pegar(OUTRO, "192.168.7.20")
        monitor.estado.tique()
        assert "ausente" not in regras(monitor)


def test_virada_do_dia(monitor):
    d = monitor.estado.pegar(OUTRO, "192.168.7.20")
    monitor.estado.somar(d, 1000, 10)
    ontem, monitor.estado.dia = monitor.estado.dia, "2020-01-01"
    monitor.estado.tique()
    assert d.down_hoje == 0
    assert monitor.banco.ler("SELECT dia, down FROM consumo") == [{"dia": "2020-01-01", "down": 1000}]
    assert monitor.estado.dia == ontem


def test_aparelho_novo_e_gravado_sem_esperar(monitor):
    threading.Thread(target=monitor.manutencao, daemon=True).start()
    time.sleep(1.5)
    monitor.estado.pegar(OUTRO, "192.168.7.20")
    time.sleep(2.2)
    assert monitor.banco.ler("SELECT id FROM dispositivos") == [{"id": OUTRO}]
    assert not monitor.estado.tem_novidade()


def test_instalador_encerra_sem_perder_consumo(monitor):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        monitor.porta = s.getsockname()[1]
    principal = threading.Thread(target=monitor.servir, daemon=True)
    principal.start()
    threading.Thread(target=monitor.manutencao, daemon=True).start()
    d = monitor.estado.pegar(OUTRO, "192.168.7.20")
    time.sleep(2.5)
    monitor.estado.somar(d, 777, 7)
    monitor.sinal_encerrar.touch()
    principal.join(15)
    assert not principal.is_alive() and not monitor.sinal_encerrar.exists()
    assert monitor.banco.ler("SELECT down, up FROM consumo") == [{"down": 777, "up": 7}]
