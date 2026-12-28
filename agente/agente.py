import argparse
import hashlib
import http.client
import ipaddress
import json
import os
import socket
import ssl
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import psutil

VERSAO = "1.0.0"
SEM_JANELA = 0x08000000 if sys.platform == "win32" else 0
IGNORADAS = ("loopback", "vethernet", "vmware", "virtualbox", "vboxnet", "hyper-v", "bluetooth", "tap-", "tun", "wsl",
             "npcap", "pseudo", "docker", "veth", "br-", "wireguard", "tailscale")
SCRIPT_SEGURANCA = r"""
$r = @{av=@(); ameacas=@(); falhas=@(); rdp=@()}
try { Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct -ErrorAction Stop | ForEach-Object {
  $r.av += [pscustomobject]@{nome=$_.displayName; ativo=((($_.productState -shr 12) -band 0xF) -eq 1)} } } catch {}
try { $t = @{}; Get-MpThreat -ErrorAction Stop | ForEach-Object { $t[[string]$_.ThreatID] = $_.ThreatName }
  Get-MpThreatDetection -ErrorAction Stop | Sort-Object InitialDetectionTime -Descending | Select-Object -First 20 |
  ForEach-Object { $r.ameacas += [pscustomobject]@{nome=$t[[string]$_.ThreatID];
    quando=$_.InitialDetectionTime.ToString('s'); arquivo=(($_.Resources) -join ', ');
    resolvido=[bool]$_.ActionSuccess} } } catch {}
$ini = (Get-Date).AddMinutes(-10)
try { Get-WinEvent -FilterHashtable @{LogName='Security'; Id=4625; StartTime=$ini} -MaxEvents 500 -ErrorAction Stop |
  ForEach-Object { $r.falhas += [pscustomobject]@{usuario=[string]$_.Properties[5].Value;
    ip=[string]$_.Properties[19].Value} } } catch {}
try { Get-WinEvent -FilterHashtable @{LogName='Security'; Id=4624; StartTime=$ini} -MaxEvents 2000 -ErrorAction Stop |
  Where-Object { $_.Properties[8].Value -eq 10 } | Select-Object -First 50 | ForEach-Object {
  $r.rdp += [pscustomobject]@{usuario=[string]$_.Properties[5].Value; ip=[string]$_.Properties[18].Value;
    quando=$_.TimeCreated.ToString('s')} } } catch {}
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$r | ConvertTo-Json -Compress -Depth 4
"""


class Recusado(Exception):
    pass


def powershell(script, espera):
    if sys.platform != "win32":
        return ""
    programa = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                            "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    try:
        r = subprocess.run([programa, "-NoProfile", "-NonInteractive", "-Command", script],  # noqa: S603
                           capture_output=True, timeout=espera, creationflags=SEM_JANELA)
        return r.stdout.decode("utf-8", "ignore")
    except (OSError, subprocess.SubprocessError):
        return ""


def cache_dns():
    pares = []
    for linha in powershell("Get-DnsClientCache | ForEach-Object { $_.Entry + '|' + $_.Data }", 25).splitlines():
        nome, separador, dado = linha.strip().partition("|")
        if separador and nome:
            pares.append((nome.lower().strip("."), dado.strip()))
    return pares


def placa_util(nome):
    return not any(x in nome.lower() for x in IGNORADAS)


def bytes_rede():
    situacao = psutil.net_if_stats()
    down = up = 0
    for nome, c in psutil.net_io_counters(pernic=True).items():
        if nome != "lo" and placa_util(nome) and nome in situacao and situacao[nome].isup:
            down += c.bytes_recv
            up += c.bytes_sent
    return down, up


def macs(ip_local=""):
    situacao, achados = psutil.net_if_stats(), []
    for nome, enderecos in psutil.net_if_addrs().items():
        if nome == "lo" or not placa_util(nome):
            continue
        ips = [e.address for e in enderecos if e.family == socket.AF_INET]
        for e in enderecos:
            if e.family == psutil.AF_LINK and e.address and set(e.address) - set("0:-"):
                ordem = 0 if ip_local in ips else 1 if nome in situacao and situacao[nome].isup else 2
                achados.append((ordem, e.address))
    return [m for _, m in sorted(achados)][:8]


def externo(ip):
    try:
        return ipaddress.ip_address(ip.split("%")[0]).is_global
    except ValueError:
        return False


def programas(nomes):
    apps, entradas, processos = {}, [], {}
    try:
        conexoes = psutil.net_connections(kind="inet")
    except (psutil.Error, OSError):
        return [], []
    abertas = {c.laddr.port for c in conexoes if c.status == psutil.CONN_LISTEN and c.laddr}
    for c in conexoes:
        if c.status != psutil.CONN_ESTABLISHED or not c.raddr or not externo(c.raddr.ip):
            continue
        if c.pid not in processos:
            nome, caminho = "Sistema", ""
            try:
                p = psutil.Process(c.pid) if c.pid else None
                nome = p.name() if p else nome
                caminho = p.exe() if p else ""
            except (psutil.Error, OSError):
                pass
            processos[c.pid] = nome, caminho
        nome, caminho = processos[c.pid]
        if c.laddr.port in abertas:
            entradas.append({"porta": c.laddr.port, "remoto": c.raddr.ip, "app": nome})
            continue
        a = apps.setdefault((nome, caminho), {"app": nome, "caminho": caminho, "conexoes": 0, "destinos": set()})
        a["conexoes"] += 1
        a["destinos"].add(nomes.get(c.raddr.ip, c.raddr.ip))
    lista = sorted(apps.values(), key=lambda a: -a["conexoes"])[:15]
    return [a | {"destinos": sorted(a["destinos"])[:8]} for a in lista], entradas[:50]


def usuarios():
    try:
        return sorted({u.name for u in psutil.users()})[:5]
    except (psutil.Error, OSError):
        return []


def seguranca():
    try:
        dados = json.loads(powershell(SCRIPT_SEGURANCA, 90) or "null")
        return dados if isinstance(dados, dict) else None
    except ValueError:
        return None


class Canal:
    def __init__(self, config):
        self.token, self.impressao = config["token"], str(config.get("impressao", "")).lower()
        self.internos = [u for u in config["servidores"] if u.startswith("https://")]
        self.externa = config.get("externa", "") if str(config.get("externa", "")).startswith("https://") else ""
        if not self.internos or len(self.impressao) != 64:
            raise ValueError("agente.json incompleto; gere outro no portal")
        self.atual, self.testou, self.ip_local = self.internos[0], 0.0, ""

    def postar(self, url, corpo, espera):
        u = urlsplit(url)
        contexto = ssl.create_default_context()
        if url != self.externa:
            contexto.check_hostname = False
            contexto.verify_mode = ssl.CERT_NONE
        con = http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=espera, context=contexto)
        try:
            con.connect()
            if url != self.externa:
                visto = hashlib.sha256(con.sock.getpeercert(True)).hexdigest()
                if visto != self.impressao:
                    raise ssl.SSLError("o certificado do servidor não é o esperado")
            self.ip_local = con.sock.getsockname()[0]
            con.request("POST", "/api/agente", corpo, {"Content-Type": "application/json",
                                                       "Authorization": f"Bearer {self.token}"})
            r = con.getresponse()
            dados = r.read(65536)
            if r.status in (401, 403):
                raise Recusado
            if r.status != 200:
                raise OSError(f"resposta {r.status}")
            return json.loads(dados)
        finally:
            con.close()

    def enviar(self, pacote):
        corpo = json.dumps(pacote).encode()
        ordem = [self.atual] + [u for u in (*self.internos, self.externa) if u and u != self.atual]
        if self.atual == self.externa and time.monotonic() - self.testou > 60:
            self.testou = time.monotonic()
            ordem = [*self.internos, self.externa]
        for url in ordem:
            try:
                resposta = self.postar(url, corpo, 8 if url == self.externa else 3)
                self.atual = url
                return resposta
            except (OSError, http.client.HTTPException, ValueError):
                continue
        return None


def rodar(config, ciclos=0):
    canal, sites_ligados = Canal(config), False
    bytes_antes, tempo = bytes_rede(), time.monotonic()
    vistos, proximo_dns, proxima_seguranca = None, 0.0, tempo + 20
    pendente_down = pendente_up = feitos = 0
    espera = 3
    extra = {}
    while not ciclos or feitos < ciclos:
        feitos += 1
        time.sleep(espera)
        atual, agora = bytes_rede(), time.monotonic()
        passou = max(agora - tempo, 0.001)
        down, up = max(0, atual[0] - bytes_antes[0]), max(0, atual[1] - bytes_antes[1])
        bytes_antes, tempo = atual, agora
        pendente_down += down
        pendente_up += up
        if agora >= proximo_dns:
            cache = cache_dns() if sites_ligados else []
            extra["programas"], extra["entradas"] = programas({ip: nome for nome, ip in cache if ip})
            if sites_ligados:
                nomes = {nome for nome, _ in cache}
                extra["sites"] = sorted(nomes - (vistos or set()))[:300]
                vistos = nomes
            else:
                for p in extra["programas"]:
                    p["destinos"] = []
            proximo_dns = agora + 30
        if agora >= proxima_seguranca:
            dados = seguranca()
            if dados:
                extra["seguranca"] = dados
            proxima_seguranca = time.monotonic() + 600
        pacote = {"versao": VERSAO, "nome": socket.gethostname(), "macs": macs(canal.ip_local), "usuarios": usuarios(),
                  "down": down / passou, "up": up / passou, "bytes_down": pendente_down, "bytes_up": pendente_up, **extra}
        try:
            resposta = canal.enviar(pacote)
        except Recusado:
            espera = 300
            continue
        espera = 3 if resposta else min(espera * 2, 60)
        if resposta:
            sites_ligados = resposta.get("sites") is True
            pendente_down = pendente_up = 0
            extra = {}


def main():
    pasta = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    ap = argparse.ArgumentParser(description="Agente do Monitor de Rede")
    ap.add_argument("--config", type=Path, default=pasta / "agente.json")
    ap.add_argument("--ciclos", type=int, default=0, help=argparse.SUPPRESS)
    a = ap.parse_args()
    try:
        config = json.loads(a.config.read_text(encoding="utf-8-sig"))
        rodar(config, a.ciclos)
    except (OSError, ValueError, KeyError) as e:
        raise SystemExit(f"Não foi possível iniciar o agente: {e}") from None
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
