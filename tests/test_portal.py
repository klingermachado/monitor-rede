import re

from conftest import OUTRO, SENHA, Cliente


def test_nao_existe_senha_padrao(monitor):
    c = Cliente(monitor.app)
    for senha in ("", "admin", "TroqueEstaSenha", None):
        assert c.post("/api/entrar", {"senha": senha}).status_code == 401
    assert c.get("/api/estado").status_code == 401


def test_primeira_configuracao_so_no_proprio_computador(monitor):
    dados = {"senha": SENHA, "perfil": "casa"}
    fora = Cliente(monitor.app, "https://192.168.7.10:8443", "192.168.7.99")
    assert fora.post("/api/configurar", dados).status_code == 403
    assert "ainda não foi configurado" in fora.get("/").text
    local = Cliente(monitor.app)
    assert local.post("/api/configurar", dados, cab={"X-Forwarded-For": "8.8.8.8"}).status_code == 404
    assert local.post("/api/configurar", {"senha": "curta", "perfil": "casa"}).status_code == 400
    assert local.post("/api/configurar", {"senha": "a" * 20, "perfil": "casa"}).status_code == 400
    assert local.post("/api/configurar", dados).status_code == 200
    assert local.post("/api/configurar", dados).status_code == 409


def test_todas_as_rotas_exigem_login(monitor, cliente):
    livres = {"/", "/api/configurar", "/api/entrar", "/api/sair", "/api/agente", "/static/<path:filename>"}
    anonimo, vistas = Cliente(monitor.app), 0
    for regra in monitor.app.url_map.iter_rules():
        if regra.rule in livres:
            continue
        rota = re.sub(r"<int:[^>]+>", "1", regra.rule)
        rota = re.sub(r"<[^>]+>", "x", rota)
        for metodo in regra.methods - {"HEAD", "OPTIONS"}:
            r = anonimo.pedir(metodo, rota)
            assert r.status_code == 401 or r.location == "/", (metodo, rota, r.status_code)
            vistas += 1
    assert vistas >= 19


def test_bloqueia_site_externo_que_aponta_para_o_monitor(monitor, cliente):
    invasor = Cliente(monitor.app, "http://site-malicioso.com:8080")
    invasor.c = cliente.c
    assert invasor.get("/api/estado").status_code == 404
    assert invasor.post("/api/entrar", {"senha": SENHA}).status_code == 404


def test_bloqueia_pedido_forjado_por_outro_site(cliente):
    r = cliente.c.post("/api/ajustes", json={"registrar_sites": False}, base_url=cliente.base)
    assert r.status_code == 403
    assert cliente.post("/api/ajustes", {}, cab={"Origin": "https://outro.com"}).status_code == 403
    r = cliente.c.post("/api/sair", data="{}", base_url=cliente.base, headers={"X-Monitor": "1"})
    assert r.status_code == 403


def test_portal_fechado_pelo_tunel(cliente):
    for cab in ({"CF-Connecting-IP": "200.1.1.1"}, {"X-Forwarded-For": "200.1.1.1"}):
        assert cliente.get("/api/estado", cab=cab).status_code == 404
        assert cliente.get("/", cab=cab).status_code == 404


def test_senha_errada_bloqueia(monitor, cliente):
    outro = Cliente(monitor.app, "https://192.168.7.10:8443", "192.168.7.66")
    codigos = [outro.post("/api/entrar", {"senha": "errada"}).status_code for _ in range(7)]
    assert codigos == [401] * 5 + [429] * 2
    assert outro.post("/api/entrar", {"senha": SENHA}).status_code == 429
    assert Cliente(monitor.app).post("/api/entrar", {"senha": SENHA}).status_code == 200


def test_trocar_senha_derruba_outras_sessoes(monitor, cliente):
    outro = Cliente(monitor.app)
    assert outro.post("/api/entrar", {"senha": SENHA}).status_code == 200
    assert cliente.post("/api/senha", {"atual": "errada", "nova": "outra-senha-456"}).status_code == 403
    assert cliente.post("/api/senha", {"atual": SENHA, "nova": "outra-senha-456"}).status_code == 200
    assert cliente.get("/api/estado").status_code == 200
    assert outro.get("/api/estado").status_code == 401


def test_cookie_e_cabecalhos(monitor, cliente):
    seguro = Cliente(monitor.app, "https://192.168.7.10:8443", "192.168.7.50")
    cookie = seguro.post("/api/entrar", {"senha": SENHA}).headers["Set-Cookie"]
    assert all(x in cookie for x in ("Secure", "HttpOnly", "SameSite=Strict"))
    r = cliente.get("/")
    assert "script-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Frame-Options"] == "DENY"
    assert " style=" not in r.text and "<script>" not in r.text


def test_senha_e_segredos_nao_aparecem(monitor, cliente):
    monitor.banco.definir(telegram_token="123456:" + "A" * 35)
    texto = cliente.get("/api/ajustes").text + cliente.get("/api/estado").text
    assert "AAAA" not in texto and "scrypt" not in texto and monitor.banco.cfg("chave_sessao") not in texto
    assert SENHA.encode() not in (monitor.pasta / "monitor.db").read_bytes()


def test_planilha_nao_vira_formula(monitor, cliente):
    d = monitor.estado.pegar(OUTRO, "192.168.7.20")
    monitor.estado.nomear(d, '=HYPERLINK("http://x";"clique")', "DHCP")
    texto = cliente.get("/planilhas/aparelhos.csv").text
    assert "'=HYPERLINK" in texto and "\n=HYPERLINK" not in texto


def test_nome_malicioso_no_relatorio(monitor, cliente):
    d = monitor.estado.pegar(OUTRO, "192.168.7.20")
    monitor.estado.nomear(d, "<img src=x onerror=alert(1)>", "DHCP")
    monitor.estado.somar(d, 5000, 100)
    r = cliente.get("/relatorio").text
    assert "<img src=x" not in r and "&lt;img" in r


def test_editar_e_esquecer_aparelho(monitor, cliente):
    monitor.estado.pegar(OUTRO, "192.168.7.20")
    rota = f"/api/dispositivos/{OUTRO}"
    assert cliente.post(rota, {"apelido": "TV", "tipo": "TV ou streaming", "vigiar": True}).status_code == 200
    d = cliente.get(rota).json
    assert (d["nome"], d["tipo"], d["vigiar"]) == ("TV", "TV ou streaming", True)
    assert cliente.post(rota, {"tipo": "Foguete"}).status_code == 400
    assert cliente.pedir("DELETE", rota).status_code == 200
    assert cliente.get(rota).status_code == 404


def test_ajustes_recusam_valores_ruins(cliente):
    for ruim in ({"dias_sites": 0}, {"dias_sites": True}, {"dias_sites": "9"}, {"acesso_rede": "sim"},
                 {"url_lista": "file:///etc/passwd"}, {"url_lista": "http://x.com"}, {"telegram_token": "abc"},
                 {"telegram_chat": "abc"}, {"avisar_gravidade": "x"}, {"perfil": "x"}):
        assert cliente.post("/api/ajustes", ruim).status_code == 400, ruim


def test_registro_de_sites_exige_confirmacao_e_apaga_ao_desligar(monitor, cliente):
    d = monitor.estado.pegar(OUTRO, "192.168.7.20")
    monitor.estado.visitou(d, "www.exemplo.com.br")
    monitor.estado.salvar()
    assert monitor.banco.ler("SELECT * FROM acessos") == []
    assert cliente.post("/api/ajustes", {"registrar_sites": True}).status_code == 400
    assert cliente.post("/api/ajustes", {"registrar_sites": True, "ciente": True}).status_code == 200
    monitor.estado.visitou(d, "www.exemplo.com.br")
    monitor.estado.salvar()
    assert monitor.banco.ler("SELECT site FROM acessos") == [{"site": "exemplo.com.br"}]
    cliente.post("/api/ajustes", {"registrar_sites": False})
    assert monitor.banco.ler("SELECT * FROM acessos") == []


def test_corpo_grande_e_json_estranho(cliente):
    assert cliente.post("/api/entrar", {"senha": "x" * 600_000}).status_code in (401, 413)
    for corpo in ([1], "x", 5):
        r = cliente.c.post("/api/ajustes", json=corpo, base_url=cliente.base, headers={"X-Monitor": "1"})
        assert r.status_code == 200
