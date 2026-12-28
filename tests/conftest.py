import ipaddress

import pytest

from monitor_rede.banco import Banco
from monitor_rede.monitor import Monitor

ROTEADOR, EU, OUTRO = "3c:22:fb:00:00:01", "3c:22:fb:00:00:10", "3c:22:fb:00:00:20"
SENHA = "senha-de-teste-123"


@pytest.fixture
def info():
    return {"rede": ipaddress.ip_network("192.168.7.0/24"), "gateway": "192.168.7.1", "ip": "192.168.7.10",
            "mac": EU, "nome": "teste", "mascara": "255.255.255.0"}


@pytest.fixture
def monitor(tmp_path, info):
    banco = Banco(tmp_path / "monitor.db")
    banco.definir(aprendizado_ate=1, listas_ativas=False)
    m = Monitor(tmp_path, info, banco=banco)
    m.estado.aprender_gateway(ROTEADOR)
    yield m
    m.parar.set()
    if m.servidor_rede:
        m.servidor_rede.stop()
    banco.fechar()


class Cliente:
    def __init__(self, app, base="http://127.0.0.1:8080", ip="127.0.0.1"):
        self.c, self.base, self.ip = app.test_client(), base, ip

    def pedir(self, metodo, rota, corpo=None, cab=None, **k):
        cab = {"X-Monitor": "1"} | (cab or {}) if metodo != "GET" else cab or {}
        if metodo != "GET":
            k["json"] = corpo or {}
        return self.c.open(rota, method=metodo, base_url=self.base, headers=cab,
                           environ_overrides={"REMOTE_ADDR": self.ip}, **k)

    def get(self, rota, **k):
        return self.pedir("GET", rota, **k)

    def post(self, rota, corpo=None, **k):
        return self.pedir("POST", rota, corpo, **k)


@pytest.fixture
def cliente(monitor):
    c = Cliente(monitor.app)
    assert c.post("/api/configurar", {"senha": SENHA, "perfil": "empresa", "nome_rede": "Teste"}).status_code == 200
    return c


def titulos(monitor):
    return [a["titulo"] for a in monitor.regras.lista()["abertos"]]


def regras(monitor):
    return [a["regra"] for a in monitor.regras.lista()["abertos"]]
