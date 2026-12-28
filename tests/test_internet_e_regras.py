import io
import time

import pytest
from conftest import OUTRO, regras

from monitor_rede.avisos import Avisos, enviar_telegram
from monitor_rede.internet import Internet, periodo
from monitor_rede.regras import Regras, ler_lista, nome_aleatorio


def simular(monitor, respostas, passo=10, inicio=None, roteador=True):
    mensagens, inicio = [], inicio or time.time() - 3600
    agora = {"ok": True}
    i = Internet(monitor.banco, "192.168.7.1", mensagens.append, lambda _: 20.0 if agora["ok"] else None, lambda _: roteador)
    for n, ok in enumerate(respostas):
        agora["ok"] = ok
        i.verificar(inicio + n * passo)
    return i, mensagens


def test_queda_registrada_com_inicio_certo(monitor):
    i, mensagens = simular(monitor, [1, 1, 0, 0, 0, 0, 0, 0, 1, 1])
    q = monitor.banco.ler("SELECT fim-inicio AS d, origem FROM quedas")
    assert [(round(x["d"]), x["origem"]) for x in q] == [(60, "Operadora ou modem")]
    assert len(mensagens) == 1 and "1 min" in mensagens[0] and i.situacao == "no ar"


def test_uma_falha_isolada_nao_e_queda(monitor):
    simular(monitor, [1, 0, 1, 0, 0, 1])
    assert monitor.banco.ler("SELECT * FROM quedas") == []


def test_queda_do_roteador(monitor):
    simular(monitor, [0, 0, 0, 1], roteador=False)
    assert monitor.banco.ler("SELECT origem FROM quedas")[0]["origem"] == "Rede local ou roteador"


def test_computador_suspenso_nao_vira_queda(monitor):
    i, _ = simular(monitor, [1, 0, 0, 0])
    i.testar = lambda _: 20.0
    i.verificar(i.ultima + 7200)
    assert monitor.banco.ler("SELECT fim-inicio AS d FROM quedas")[0]["d"] <= 30


def test_media_e_disponibilidade(monitor):
    simular(monitor, [1] * 30 + [0] * 6 + [1] * 24)
    p = periodo(monitor.banco, 7)
    assert p["latencia"] == pytest.approx(20) and 85 < p["disponibilidade"] < 95


def test_lista_de_sites(monitor):
    texto = "# aviso\nhttps://banco-falso.xyz/entrar\n0.0.0.0 golpe.com\nhttps://docs.google.com/x\n[::1\n127.0.0.1 localhost\n"
    assert ler_lista(texto) == {"banco-falso.xyz", "golpe.com"}
    monitor.banco.definir(listas_ativas=True)

    class Resposta(io.BytesIO):
        pass
    monitor.regras.atualizar_lista(lambda *_, **__: Resposta(texto.encode()))
    d = monitor.estado.pegar(OUTRO, "192.168.7.20")
    monitor.estado.visitou(d, "www.golpe.com")
    monitor.estado.visitou(d, "docs.google.com")
    assert regras(monitor).count("site_perigoso") == 1
    monitor.regras.atualizar_lista(lambda *_, **__: Resposta(b"<html>erro</html>"))
    assert "golpe.com" in monitor.regras.perigosos and monitor.banco.cfg("lista_erro")


def test_permitir_vale_para_o_aparelho_e_sobrevive(monitor):
    d = monitor.estado.pegar(OUTRO, "192.168.7.20")
    outro = monitor.estado.pegar("3c:22:fb:00:00:21", "192.168.7.21")
    monitor.regras.agir(monitor.regras.lista()["abertos"][0]["id"], "resolver")
    monitor.regras.entrada(d, 22, "45.1.1.1")
    alerta = next(a for a in monitor.regras.lista()["abertos"] if a["regra"] == "entrada")
    assert monitor.regras.agir(alerta["id"], "permitir")
    novas = Regras(monitor.banco)
    assert not novas.alertar("entrada", "alta", d, 22, "x", "x")
    assert novas.alertar("entrada", "alta", outro, 22, "x", "x")
    assert novas.agir(alerta["id"], "reabrir")
    assert ("entrada", f"22@{OUTRO}") not in novas.permitidos


def test_virus_nao_pode_ser_permitido(monitor):
    d = monitor.estado.pegar(OUTRO, "192.168.7.20")
    monitor.regras.dominio(d, "pool.supportxmr.com", False)
    a = next(a for a in monitor.regras.lista()["abertos"] if a["regra"] == "mineracao")
    assert not a["permitivel"] and not monitor.regras.agir(a["id"], "permitir")


def test_alerta_repetido_soma_em_vez_de_duplicar(monitor):
    d = monitor.estado.pegar(OUTRO, "192.168.7.20")
    for _ in range(50):
        monitor.regras.entrada(d, 3389, "45.1.1.1")
    a = [a for a in monitor.regras.lista()["abertos"] if a["regra"] == "entrada"]
    assert len(a) == 1 and a[0]["contagem"] == 50


def test_programas_comuns_nao_alertam(monitor):
    d = monitor.estado.pegar(OUTRO, "192.168.7.20")
    antes = regras(monitor)
    for app in ("chrome.exe", "uplink.exe", "WhatsApp.exe", "OneDrive.exe", "syncthing.exe"):
        monitor.regras.programa(d, app, rf"C:\Program Files\{app}", [])
    for site in ("mercadolivre.com.br", "supremo.com.br", "stf.jus.br", "googleusercontent.com", "windowsupdate.com"):
        monitor.regras.dominio(d, site, True)
    assert regras(monitor) == antes
    assert nome_aleatorio("xk7qzt9vbwplm") and not nome_aleatorio("mercadolivre")


def test_avisos_respeitam_gravidade(monitor):
    monitor.banco.definir(telegram_token="t", telegram_chat="1", avisar_gravidade="alta", avisar_novos=False)
    a = Avisos(monitor.banco)
    base = {"titulo": "T", "nome": "N"}
    for regra, sev in (("vpn", "media"), ("entrada", "critica"), ("novo_dispositivo", "media"), ("ausente", "alta")):
        a.alerta(base | {"regra": regra, "sev": sev})
    assert a.fila.qsize() == 2


def test_telegram_nao_aceita_destino_forjado():
    for token in ("", "x", "123456:abc/../../x", "1@evil.com:" + "a" * 35):
        with pytest.raises(ValueError):
            enviar_telegram(token, "1234", "oi")


def test_limpeza_apaga_o_que_venceu(monitor):
    velho = time.time() - 40 * 86400
    monitor.banco.gravar("INSERT INTO acessos VALUES(?,?,?,?,?)", (velho, OUTRO, "a.com", "a.com", ""))
    monitor.banco.gravar("INSERT INTO acessos VALUES(?,?,?,?,?)", (time.time(), OUTRO, "b.com", "b.com", ""))
    monitor.banco.limpar()
    assert [x["site"] for x in monitor.banco.ler("SELECT site FROM acessos")] == ["b.com"]
