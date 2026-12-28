import ipaddress
import math
import random
import threading
import time
from datetime import datetime, timedelta

from .banco import Banco
from .monitor import Monitor

APARELHOS = (
    ("3c:22:fb:10:20:01", 1, "Roteador", "Equipamento de rede", 0, 0),
    ("3c:22:fb:10:20:10", 10, "Balcão", "Computador", 1_900_000, 160_000),
    ("3c:22:fb:10:20:11", 11, "Escritório", "Computador", 640_000, 90_000),
    ("3c:22:fb:10:20:12", 12, "Servidor de arquivos", "Servidor", 120_000, 310_000),
    ("3c:22:fb:10:20:20", 20, "Impressora de etiquetas", "Impressora", 900, 400),
    ("3c:22:fb:10:20:30", 30, "Câmera da entrada", "Câmera", 3_000, 260_000),
    ("3c:22:fb:10:20:40", 40, "TV da recepção", "TV ou streaming", 1_100_000, 12_000),
    ("02:22:fb:10:20:50", 50, "Celular da Marina", "Celular ou tablet", 210_000, 32_000),
    ("06:22:fb:10:20:51", 51, "", "", 48_000, 7_000),
)


def criar_demo(porta):
    sorte = random.Random(7)  # noqa: S311
    banco = Banco(":memory:")
    agora = time.time()
    banco.definir(perfil="empresa", nome_rede="Papelaria Aurora", aprendizado_ate=agora + 600, listas_ativas=False,
                  senha="demo", versao_senha="demo", acesso_rede=False, telegram_token="", gateway_mac=APARELHOS[0][0],
                  gateway_ip="192.168.50.1")
    info = {"rede": ipaddress.ip_network("192.168.50.0/24"), "gateway": "192.168.50.1", "ip": "192.168.50.11",
            "mac": APARELHOS[2][0], "nome": "demo", "mascara": "255.255.255.0"}
    m = Monitor(".", info, porta, banco=banco, demo=True)
    e = m.estado
    e.captura, e.inicio = "ligada", agora - 7200
    taxas = {}
    for mac, final, nome, tipo, down, up in APARELHOS:
        d = e.pegar(mac, f"192.168.50.{final}")
        d.apelido, d.tipo_manual, d.fabricante = nome, tipo, ""
        d.primeiro = agora - 86400 * sorte.randint(20, 90) if nome else agora - 1500
        d.confiavel = int(bool(nome))
        d.vigiar = int(nome in ("Servidor de arquivos", "Impressora de etiquetas"))
        taxas[d.id] = down, up
        for i in range(30 if nome else 1):
            dia = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
            fator = sorte.uniform(1500, 5200)
            valores = int(down * fator), int(up * fator)
            banco.gravar("INSERT INTO consumo VALUES(?,?,?,?)", (dia, d.id, *valores))
            if i == 0:
                d.down_hoje, d.up_hoje = valores
    for h in range(720):
        minuto = int(agora // 60) - h * 60
        hora = time.localtime(minuto * 60).tm_hour
        base = 14 + (9 if 18 <= hora <= 22 else 0) + sorte.uniform(0, 5)
        banco.gravar_varios("INSERT OR IGNORE INTO qualidade VALUES(?,?,?,6)",
                            [(minuto - k, base + sorte.uniform(-2, 2), 0) for k in range(60)])
    for horas, minutos, origem in ((29, 12, 0), (76, 4, 0), (131, 38, 0), (300, 7, 1), (512, 55, 0)):
        inicio = agora - horas * 3600
        banco.gravar("INSERT INTO quedas(inicio, fim, origem) VALUES(?,?,?)",
                     (inicio, inicio + minutos * 60, ("Operadora ou modem", "Rede local ou roteador")[origem]))
        banco.gravar("UPDATE qualidade SET falhas=testes, latencia=NULL WHERE minuto BETWEEN ? AND ?",
                     (int(inicio // 60), int(inicio // 60) + minutos))
    banco.definir(aprendizado_ate=1)
    por_final = {d.ip: d for d in e.disp.values()}
    m.regras.alertar("entrada", "critica", por_final["192.168.50.12"], 3389,
                     "Conexão vinda da internet na porta 3389 (Área de Trabalho Remota)",
                     "Origem: 203.0.113.45. Visto na rede.", agora - 840)
    m.regras.alertar("acesso_remoto", "alta", por_final["192.168.50.10"], "AnyDesk", "Programa de acesso remoto: AnyDesk",
                     "AnyDesk.exe está conectado à internet.", agora - 5400)
    novo = por_final["192.168.50.51"]
    m.regras.alertar("novo_dispositivo", "baixa", novo, novo.mac, "Aparelho novo na rede",
                     f"Endereço {novo.mac}. Celulares usam endereço aleatório, então pode ser um aparelho conhecido "
                     "que mudou.", agora - 1500)
    por_final["192.168.50.10"].programas = [
        {"app": "chrome.exe", "caminho": "", "conexoes": 14, "destinos": []},
        {"app": "AnyDesk.exe", "caminho": "", "conexoes": 2, "destinos": []},
        {"app": "OneDrive.exe", "caminho": "", "conexoes": 3, "destinos": []}]

    def animar(passo=0):
        while not m.parar.is_set():
            com_lock(passo)
            passo += 1
            m.parar.wait(1)

    def com_lock(passo):
        with e.lock:
            for i, (id_, (down, up)) in enumerate(taxas.items()):
                d = e.disp[id_]
                onda = max(0.05, 0.75 + 0.45 * math.sin(passo / 9 + i * 1.7) + sorte.uniform(-0.2, 0.2))
                d.ultimo = time.time()
                e.trafego(d, "", int(down * onda), int(up * onda))
            e.pacotes += 900
            e.tique()
        m.internet.testar = lambda _: 16 + 4 * math.sin(passo / 6)
        if passo % 5 == 0:
            m.internet.verificar()

    for passo in range(120):
        com_lock(passo)
    threading.Thread(target=animar, args=(120,), daemon=True).start()
    return m
