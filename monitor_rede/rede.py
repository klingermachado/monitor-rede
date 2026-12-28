import ipaddress
import logging
import os
import re
import socket
import subprocess
import sys
import time

import psutil

from .nomes import nome_netbios, normalizar_mac

SEM_JANELA = 0x08000000 if sys.platform == "win32" else 0
LIMITE_VARREDURA = 1024
registro = logging.getLogger("monitor")


def ip_da_rota():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def interfaces():
    familia_mac = psutil.AF_LINK
    saida = []
    for nome, enderecos in psutil.net_if_addrs().items():
        mac = next((normalizar_mac(e.address) for e in enderecos if e.family == familia_mac), "")
        for e in enderecos:
            if e.family == socket.AF_INET and not e.address.startswith("127."):
                saida.append({"nome": nome, "ip": e.address, "mascara": e.netmask or "255.255.255.0", "mac": mac})
    return saida


def gateway_padrao():
    try:
        from scapy.all import conf
        gw = conf.route.route("0.0.0.0")[2]  # noqa: S104
        return "" if gw == "0.0.0.0" else gw  # noqa: S104
    except Exception:
        return ""


def detectar(placa="", rede=""):
    placas = interfaces()
    ip = ip_da_rota()
    escolhida = next((p for p in placas if placa and placa in (p["nome"], p["ip"])), None)
    if placa and not escolhida:
        raise SystemExit(f"Placa não encontrada: {placa}. Use --listar para ver as opções.")
    escolhida = escolhida or next((p for p in placas if p["ip"] == ip), None) or (placas[0] if placas else None)
    if not escolhida:
        raise SystemExit("Nenhuma placa de rede ativa. Conecte o computador à rede e abra de novo.")
    faixa = ipaddress.ip_network(rede or f"{escolhida['ip']}/{escolhida['mascara']}", strict=False)
    if faixa.version != 4:
        raise SystemExit("Informe a faixa da rede em IPv4, por exemplo 192.168.0.0/24.")
    gw = gateway_padrao()
    if gw and ipaddress.ip_address(gw) not in faixa:
        gw = ""
    return {**escolhida, "rede": faixa, "gateway": gw}


def alvos(faixa, meu_ip):
    if faixa.num_addresses > LIMITE_VARREDURA:
        faixa = ipaddress.ip_network(f"{meu_ip}/24", strict=False)
    return [str(ip) for ip in faixa.hosts() if str(ip) != meu_ip]


def ler_tabela_arp(texto):
    pares = []
    for linha in texto.splitlines():
        ip = re.search(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b", linha)
        mac = re.search(r"\b([0-9a-fA-F]{1,2}(?:[:-][0-9a-fA-F]{1,2}){5})\b", linha)
        if ip and mac:
            completo = ":".join(p.zfill(2) for p in re.split("[:-]", mac.group(1)))
            if normalizar_mac(completo):
                pares.append((ip.group(1), normalizar_mac(completo)))
    return pares


def tabela_arp():
    if os.path.exists("/proc/net/arp"):
        with open("/proc/net/arp", encoding="ascii", errors="ignore") as f:
            return ler_tabela_arp("\n".join(x for x in f if " 0x0 " not in x))
    comando = "arp"
    if sys.platform == "win32":
        comando = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "arp.exe")
    try:
        saida = subprocess.run([comando, "-a" if sys.platform == "win32" else "-an"], capture_output=True,  # noqa: S603
                               timeout=20, creationflags=SEM_JANELA).stdout
        return ler_tabela_arp(saida.decode("ascii", "ignore"))
    except (OSError, subprocess.SubprocessError):
        return []


def varrer_sem_captura(info):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setblocking(False)
        for i, ip in enumerate(alvos(info["rede"], info["ip"])):
            try:
                s.sendto(b"\0", (ip, 9))
            except OSError:
                pass
            if i % 32 == 31:
                time.sleep(0.15)
    time.sleep(3)
    return tabela_arp()


def varrer_com_captura(info):
    from scapy.all import ARP, Ether, srp
    destino = Ether(dst="ff:ff:ff:ff:ff:ff") / ARP(pdst=alvos(info["rede"], info["ip"]))
    respostas, _ = srp(destino, timeout=3, retry=1, verbose=0, iface=info.get("iface"))
    return [(r.psrc, r.hwsrc) for _, r in respostas]


def rodar_varredura(estado, info, parar, intervalo=60):
    while not parar.is_set():
        try:
            pares = varrer_com_captura(info) if estado.captura == "ligada" else varrer_sem_captura(info)
            estado.varredura(pares)
        except Exception as e:
            registro.warning("Varredura falhou: %s", e)
        with estado.lock:
            eu = estado.pegar(info["mac"], info["ip"])
            if eu:
                estado.nomear(eu, socket.gethostname(), "Este computador")
        parar.wait(intervalo)


def rodar_nomes(estado, parar):
    while not parar.wait(5):
        agora = time.time()
        with estado.lock:
            pendentes = [(d.id, d.ip) for d in estado.disp.values()
                         if not d.nome and d.ip and not d.fora and d.presente(agora) and agora - d.tentou_nome > 600]
        for id_, ip in pendentes[:20]:
            nome, origem = nome_netbios(ip), "NetBIOS"
            if not nome:
                try:
                    nome, origem = socket.gethostbyaddr(ip)[0].split(".")[0], "DNS da rede"
                except OSError:
                    nome = ""
            with estado.lock:
                d = estado.disp.get(id_)
                if d:
                    d.tentou_nome = time.time()
                    estado.nomear(d, nome, origem)


def rodar_consumo_proprio(estado, info, parar):
    anterior = None
    while not parar.wait(1):
        if estado.captura == "ligada":
            anterior = None
            continue
        c = psutil.net_io_counters(pernic=True).get(info["nome"])
        if c and anterior:
            with estado.lock:
                eu = estado.por_mac(estado.meu_mac)
                if eu:
                    estado.trafego(eu, "", max(0, c.bytes_recv - anterior[0]), max(0, c.bytes_sent - anterior[1]))
        anterior = (c.bytes_recv, c.bytes_sent) if c else None
