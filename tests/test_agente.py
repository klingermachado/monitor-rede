import json
import socket
import ssl
import threading
import time

import pytest
from conftest import OUTRO, ROTEADOR, Cliente, regras

import agente as programa


def enviar(monitor, token, dados, ip="192.168.7.20", cab=None):
    c = Cliente(monitor.app, "https://192.168.7.10:8443", ip)
    return c.post("/api/agente", {"nome": "CAIXA-01", "macs": [OUTRO], **dados},
                  cab={"Authorization": f"Bearer {token}", **(cab or {})})


def test_chave_por_computador(monitor):
    id1, t1 = monitor.agentes.criar("Caixa")
    _, t2 = monitor.agentes.criar("Escritório")
    assert enviar(monitor, t1, {}).status_code == 200
    for ruim in ("", "x", f"{id1}.", f"{id1}.errado", t1[:-1], id1 + "." + t2.split(".")[1]):
        assert enviar(monitor, ruim, {}).status_code == 403, ruim
    monitor.agentes.remover(id1)
    assert enviar(monitor, t1, {}).status_code == 403
    assert t2.split(".")[1] not in str(monitor.banco.ler("SELECT * FROM agentes"))


def test_mede_uma_vez_so(monitor):
    _, t = monitor.agentes.criar("Caixa")
    enviar(monitor, t, {"down": 1000, "up": 10, "bytes_down": 3000, "bytes_up": 30})
    d = monitor.estado.disp[OUTRO]
    monitor.estado.trafego(d, "", 9999, 9999)
    monitor.estado.tique()
    assert (d.down_hoje, d.up_hoje, d.down_taxa) == (3000, 30, 1000)
    assert d.nome == "CAIXA-01"


def test_dados_absurdos(monitor):
    _, t = monitor.agentes.criar("Caixa")
    ruins = {"down": float("inf"), "up": float("nan"), "bytes_down": -5, "bytes_up": "x", "programas": [1, {"app": None}],
             "sites": [None, 5, "<b>"], "entradas": "x", "seguranca": {"av": 3, "falhas": [1], "rdp": {}}, "usuarios": {}}
    assert enviar(monitor, t, ruins).status_code == 200
    d = monitor.estado.disp[OUTRO]
    assert (d.agente_down, d.down_hoje, d.up_hoje) == (0, 0, 0)


def test_agente_nao_assume_o_roteador(monitor):
    monitor.estado.pegar(ROTEADOR, "192.168.7.1")
    _, t = monitor.agentes.criar("Caixa")
    assert enviar(monitor, t, {"macs": [ROTEADOR]}).status_code == 400
    assert not monitor.estado.disp[ROTEADOR].agente_id


def test_notebook_fora_e_de_volta(monitor):
    _, t = monitor.agentes.criar("Notebook")
    enviar(monitor, t, {})
    enviar(monitor, t, {}, ip="127.0.0.1", cab={"CF-Connecting-IP": "177.10.20.30"})
    d = monitor.estado.disp[OUTRO]
    assert d.fora and d.ip_externo == "177.10.20.30"
    enviar(monitor, t, {"macs": ["3c:22:fb:00:00:77", OUTRO]}, ip="192.168.7.44")
    assert not d.fora and d.ip == "192.168.7.44" and len(monitor.estado.disp) == 1


def test_alertas_do_computador(monitor):
    _, t = monitor.agentes.criar("Caixa")
    monitor.banco.definir(registrar_sites=True)
    enviar(monitor, t, {
        "sites": ["pool.supportxmr.com", "nordvpn.com"], "entradas": [{"porta": 3389, "remoto": "45.1.1.1"}],
        "programas": [{"app": "AnyDesk.exe"}, {"app": "x.exe", "caminho": r"C:\Users\a\AppData\Local\Temp\x.exe"},
                      {"app": "mshta.exe"}],
        "seguranca": {"av": [{"nome": "Defender", "ativo": False}],
                      "ameacas": [{"nome": "Trojan", "quando": time.strftime("%Y-%m-%dT%H:%M:%S"), "resolvido": False}],
                      "falhas": [{"usuario": "admin", "ip": "45.1.1.1"}] * 12, "rdp": [{"usuario": "ana", "ip": "45.1.1.1"}]}})
    assert {"mineracao", "vpn", "entrada", "acesso_remoto", "pasta_temporaria", "programa_sistema", "antivirus", "ameaca",
            "senha_errada", "rdp"} <= set(regras(monitor))
    enviar(monitor, t, {"seguranca": {"av": [{"nome": "Defender", "ativo": True}]}})
    assert "antivirus" not in regras(monitor)


def test_programas_sem_destinos_quando_registro_desligado(monitor):
    _, t = monitor.agentes.criar("Caixa")
    enviar(monitor, t, {"programas": [{"app": "chrome.exe", "destinos": ["site.com"]}], "sites": ["site.com"]})
    d = monitor.estado.disp[OUTRO]
    assert d.programas[0]["destinos"] == [] and not d.sites


@pytest.fixture
def servidor(monitor):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        monitor.porta_rede = s.getsockname()[1]
    monitor.banco.definir(acesso_rede=True)
    monitor.aplicar_rede()
    assert not monitor.erro_rede
    config = monitor.config_agente(monitor.agentes.criar("Teste")[1])
    config["servidores"] = [f"https://127.0.0.1:{monitor.porta_rede}"]
    return config


def test_agente_real_por_https(monitor, servidor, monkeypatch):
    monkeypatch.setattr(programa.time, "sleep", lambda _: None)
    monkeypatch.setattr(programa, "macs", lambda _: ["3c:22:fb:00:00:55"])
    programa.rodar(servidor, 2)
    d = monitor.estado.disp["3c:22:fb:00:00:55"]
    assert d.nome == socket.gethostname()[:64]


def test_agente_recusa_servidor_falso(monitor, servidor):
    servidor["impressao"] = "0" * 64
    canal = programa.Canal(servidor)
    assert canal.enviar({"nome": "x", "macs": [OUTRO]}) is None
    assert not monitor.estado.disp


def test_agente_so_usa_https(servidor):
    servidor["servidores"] = ["http://127.0.0.1:1"]
    with pytest.raises(ValueError):
        programa.Canal(servidor)


def test_conexoes_presas_nao_travam_o_portal(monitor, servidor):
    presas = [socket.create_connection(("127.0.0.1", monitor.porta_rede)) for _ in range(6)]
    try:
        inicio = time.time()
        resposta = programa.Canal(servidor).postar(servidor["servidores"][0], json.dumps({"macs": [OUTRO]}), 10)
        assert resposta["ok"] and time.time() - inicio < 3
    finally:
        for s in presas:
            s.close()


def test_tls_antigo_recusado(monitor, servidor):
    contexto = ssl.create_default_context()
    contexto.check_hostname, contexto.verify_mode = False, ssl.CERT_NONE
    with socket.create_connection(("127.0.0.1", monitor.porta_rede)) as s, contexto.wrap_socket(s) as t:
        assert t.version() in ("TLSv1.2", "TLSv1.3")


def test_ligar_e_desligar_rede(monitor, servidor):
    monitor.banco.definir(acesso_rede=False)
    monitor.aplicar_rede()
    fim = time.time() + 10
    while time.time() < fim:
        try:
            socket.create_connection(("127.0.0.1", monitor.porta_rede), 1).close()
            time.sleep(0.2)
        except OSError:
            break
    else:
        raise AssertionError("a porta continuou aberta")
    assert threading.active_count() < 100
