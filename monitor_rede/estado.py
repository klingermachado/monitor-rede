import collections
import threading
import time
from datetime import datetime

from .nomes import (
    adivinhar_tipo,
    categoria,
    dominio_base,
    fabricante,
    limpar_texto,
    mac_aleatorio,
    normalizar_dominio,
    normalizar_mac,
)

AUSENTE = 210
PESO_NOME = {"": 0, "DNS da rede": 1, "mDNS": 2, "NetBIOS": 3, "DHCP": 3, "Agente": 4, "Este computador": 4}
MAX_DISPOSITIVOS = 5000


class Dispositivo:
    def __init__(self, id_, **dados):
        self.id = id_
        self.mac = self.ip = self.nome = self.origem_nome = self.apelido = ""
        self.fabricante = self.tipo_manual = self.agente_id = ""
        self.primeiro = self.ultimo = time.time()
        self.confiavel = self.vigiar = 0
        for campo, valor in dados.items():
            setattr(self, campo, valor if valor is not None else "")
        self.down_janela = self.up_janela = self.down_taxa = self.up_taxa = 0
        self.down_novo = self.up_novo = 0
        self.down_hoje = self.up_hoje = 0
        self.hist = collections.deque(maxlen=60)
        self.sites = collections.Counter()
        self.bytes_site = collections.Counter()
        self.ultimo_site = {}
        self.tentou_nome = 0.0
        self.agente_visto = self.agente_down = self.agente_up = 0.0
        self.usuarios, self.programas = "", []
        self.fora, self.ip_externo = False, ""
        self.envio_alto = 0
        self.avisou_ausencia = False
        self.mudou = True

    @property
    def rotulo(self):
        return self.apelido or self.nome or self.fabricante or "Aparelho sem nome"

    @property
    def tipo(self):
        return self.tipo_manual or adivinhar_tipo(self.nome, self.fabricante, self.mac, bool(self.agente_id))

    def presente(self, agora):
        return agora - self.ultimo < AUSENTE

    def com_agente(self, agora):
        return agora - self.agente_visto < 15


class Estado:
    def __init__(self, banco, rede, gateway="", meu_ip="", meu_mac=""):
        self.banco, self.rede = banco, rede
        self.gateway, self.meu_ip, self.meu_mac = gateway, meu_ip, normalizar_mac(meu_mac)
        self.gateway_mac = banco.cfg("gateway_mac", "") if banco.cfg("gateway_ip") == gateway else ""
        self.lock = threading.RLock()
        self.regras = None
        self.inicio = time.time()
        self.captura = "desligada"
        self.pacotes = 0
        self.hist = collections.deque(maxlen=120)
        self.ip_nome = collections.OrderedDict()
        self.compartilhados = set()
        self.apelidos_mac = {}
        self.fila_acessos = []
        self.dia = self.hoje()
        self.disp = {}
        for r in banco.ler("SELECT * FROM dispositivos"):
            id_ = r.pop("id")
            self.disp[id_] = Dispositivo(id_, **r)
        for r in banco.ler("SELECT dispositivo, down, up FROM consumo WHERE dia=?", (self.dia,)):
            d = self.disp.get(r["dispositivo"])
            if d:
                d.down_hoje, d.up_hoje = r["down"], r["up"]

    @staticmethod
    def hoje():
        return datetime.now().strftime("%Y-%m-%d")

    def local(self, ip):
        from ipaddress import ip_address
        try:
            a = ip_address(ip)
        except ValueError:
            return False
        return a in self.rede and a not in (self.rede.network_address, self.rede.broadcast_address)

    def por_ip(self, ip):
        achados = [d for d in self.disp.values() if d.ip == ip and not d.fora]
        return max(achados, key=lambda d: d.ultimo) if achados else None

    def por_mac(self, mac):
        id_ = self.apelidos_mac.get(mac, mac)
        return self.disp.get(id_)

    def pegar(self, mac, ip=""):
        mac = normalizar_mac(mac)
        if not mac:
            return None
        id_ = f"{mac}@{ip}" if mac in self.compartilhados and ip else self.apelidos_mac.get(mac, mac)
        d = self.disp.get(id_)
        agora = time.time()
        if d is None:
            if len(self.disp) >= MAX_DISPOSITIVOS:
                return None
            d = self.disp[id_] = Dispositivo(id_, mac=mac, ip=ip, fabricante=fabricante(mac))
            if self.regras and mac != self.meu_mac and mac != self.gateway_mac:
                self.regras.aparelho_novo(d, mac_aleatorio(mac))
        if ip and d.ip != ip:
            d.ip, d.mudou = ip, True
        d.ultimo, d.fora, d.avisou_ausencia = agora, False, False
        return d

    def varredura(self, pares):
        por_mac = collections.defaultdict(set)
        for ip, mac in pares:
            mac = normalizar_mac(mac)
            if mac and self.local(ip):
                por_mac[mac].add(ip)
        with self.lock:
            for mac, ips in por_mac.items():
                if len(ips) > 1:
                    self.compartilhados.add(mac)
                for ip in ips:
                    if ip == self.gateway and not self.aprender_gateway(mac):
                        continue
                    self.pegar(mac, ip)

    def aprender_gateway(self, mac):
        if self.gateway_mac and mac != self.gateway_mac:
            if self.regras:
                self.regras.falso_roteador(self.por_mac(mac), mac)
            return False
        if not self.gateway_mac:
            self.gateway_mac = mac
            self.banco.definir(gateway_mac=mac, gateway_ip=self.gateway)
        return True

    def nomear(self, d, nome, origem):
        nome = limpar_texto(nome, 64)
        if nome and PESO_NOME[origem] >= PESO_NOME.get(d.origem_nome, 0) and (nome, origem) != (d.nome, d.origem_nome):
            d.nome, d.origem_nome, d.mudou = nome, origem, True

    def lembrar_ip(self, ip, nome):
        nome = normalizar_dominio(nome)
        if nome:
            self.ip_nome[str(ip)] = nome
            self.ip_nome.move_to_end(str(ip))
            if len(self.ip_nome) > 50000:
                self.ip_nome.popitem(last=False)

    def trafego(self, d, remoto, down=0, up=0):
        if d.com_agente(time.time()):
            down = up = 0
        d.down_janela += down
        d.up_janela += up
        self.somar(d, down, up)
        if self.banco.cfg("registrar_sites") and (down or up):
            nome = self.ip_nome.get(remoto)
            d.bytes_site[dominio_base(nome) if nome else "outros"] += down + up
            if len(d.bytes_site) > 2000:
                d.bytes_site = collections.Counter(dict(d.bytes_site.most_common(500)))

    def somar(self, d, down, up):
        d.down_novo += down
        d.up_novo += up
        d.down_hoje += down
        d.up_hoje += up

    def visitou(self, d, endereco):
        endereco = normalizar_dominio(endereco)
        if not endereco:
            return
        if self.regras:
            self.regras.dominio(d, endereco, self.banco.cfg("registrar_sites"))
        if not self.banco.cfg("registrar_sites"):
            return
        site, agora = dominio_base(endereco), time.time()
        if agora - d.ultimo_site.get(site, 0) < 30:
            return
        if len(d.ultimo_site) > 2000:
            d.ultimo_site.clear()
        d.ultimo_site[site] = agora
        d.sites[site] += 1
        self.fila_acessos.append((agora, d.id, endereco, site, categoria(site)))

    def tique(self, agora=None, segundos=1.0):
        agora = agora or time.time()
        segundos = max(segundos, 0.001)
        total_d = total_u = 0
        with self.lock:
            if self.hoje() != self.dia:
                self.salvar()
                self.dia = self.hoje()
                for d in self.disp.values():
                    d.down_hoje = d.up_hoje = 0
            for d in self.disp.values():
                if d.com_agente(agora):
                    d.down_taxa, d.up_taxa = int(d.agente_down), int(d.agente_up)
                else:
                    d.down_taxa, d.up_taxa = int(d.down_janela / segundos), int(d.up_janela / segundos)
                d.down_janela = d.up_janela = 0
                d.hist.append((d.down_taxa, d.up_taxa))
                if not d.fora:
                    total_d += d.down_taxa
                    total_u += d.up_taxa
                if self.regras:
                    self.regras.comportamento(d, agora, segundos)
            self.hist.append((total_d, total_u))

    def tem_novidade(self):
        with self.lock:
            return any(d.mudou for d in self.disp.values())

    def salvar(self):
        with self.lock:
            acessos, self.fila_acessos = self.fila_acessos, []
            consumo, fichas = [], []
            for d in self.disp.values():
                if d.down_novo or d.up_novo:
                    consumo.append((self.dia, d.id, d.down_novo, d.up_novo))
                    d.down_novo = d.up_novo = 0
                fichas.append((d.id, d.mac, d.ip, d.nome, d.origem_nome, d.apelido, d.fabricante, d.tipo_manual,
                               d.primeiro, d.ultimo, d.confiavel, d.vigiar, d.agente_id))
                d.mudou = False
            self.banco.gravar_varios("INSERT OR REPLACE INTO dispositivos VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", fichas)
            self.banco.gravar_varios(
                "INSERT INTO consumo VALUES(?,?,?,?) ON CONFLICT(dia, dispositivo) "
                "DO UPDATE SET down=down+excluded.down, up=up+excluded.up", consumo)
            if self.banco.cfg("registrar_sites"):
                self.banco.gravar_varios("INSERT INTO acessos VALUES(?,?,?,?,?)", acessos)

    def esquecer(self, id_):
        with self.lock:
            self.disp.pop(id_, None)
            for tabela in ("consumo", "acessos", "alertas"):
                self.banco.gravar(f"DELETE FROM {tabela} WHERE dispositivo=?", (id_,))  # noqa: S608
            self.banco.gravar("DELETE FROM dispositivos WHERE id=?", (id_,))
            if self.regras:
                self.regras.recarregar()

    def apagar_sites(self):
        with self.lock:
            self.fila_acessos = []
            for d in self.disp.values():
                d.sites.clear()
                d.bytes_site.clear()
                d.ultimo_site.clear()
            self.banco.gravar("DELETE FROM acessos")

    def resumo(self, d, agora):
        roteador = bool(d.ip and d.ip == self.gateway and not d.fora)
        return {
            "id": d.id, "mac": d.mac, "ip": d.ip, "nome": "Roteador" if roteador and not (d.apelido or d.nome) else d.rotulo,
            "nome_original": d.nome,
            "origem_nome": d.origem_nome, "apelido": d.apelido, "fabricante": d.fabricante,
            "tipo": "Equipamento de rede" if roteador and not d.tipo_manual else d.tipo,
            "tipo_manual": d.tipo_manual,
            "online": d.presente(agora), "ultimo": d.ultimo, "primeiro": d.primeiro,
            "confiavel": bool(d.confiavel), "vigiar": bool(d.vigiar),
            "down": d.down_taxa, "up": d.up_taxa, "down_hoje": d.down_hoje, "up_hoje": d.up_hoje,
            "agente": d.com_agente(agora), "tem_agente": bool(d.agente_id), "fora": d.fora,
            "ip_externo": d.ip_externo, "roteador": roteador,
            "este_pc": bool(self.meu_mac and d.mac == self.meu_mac),
            "mac_aleatorio": mac_aleatorio(d.mac),
        }

    def foto(self):
        agora = time.time()
        with self.lock:
            return {
                "agora": agora, "inicio": self.inicio, "rede": str(self.rede), "gateway": self.gateway,
                "captura": self.captura, "pacotes": self.pacotes, "hist": list(self.hist),
                "dispositivos": [self.resumo(d, agora) for d in self.disp.values()],
            }

    def detalhe(self, id_):
        with self.lock:
            d = self.disp.get(id_)
            if not d:
                return None
            self.salvar()
            dados = self.resumo(d, time.time())
            dados.update(hist=list(d.hist), usuarios=d.usuarios, programas=d.programas)
            total = sum(d.bytes_site.values()) or 1
            dados["trafego_sites"] = [{"site": s, "bytes": b, "pct": round(100 * b / total, 1)}
                                      for s, b in d.bytes_site.most_common(10)]
        dados["dias"] = self.banco.ler(
            "SELECT dia, down, up FROM consumo WHERE dispositivo=? ORDER BY dia DESC LIMIT 30", (id_,))
        dados["sites"] = self.banco.ler(
            "SELECT site, categoria, COUNT(*) AS acessos, MAX(ts) AS ultimo FROM acessos WHERE dispositivo=? "
            "GROUP BY site ORDER BY acessos DESC LIMIT 12", (id_,))
        dados["recentes"] = self.banco.ler(
            "SELECT ts, endereco, categoria FROM acessos WHERE dispositivo=? ORDER BY ts DESC LIMIT 25", (id_,))
        return dados
