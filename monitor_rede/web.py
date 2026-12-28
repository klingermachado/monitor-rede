import csv
import functools
import io
import ipaddress
import secrets
import socket
import threading
import time
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from flask import Flask, Response, jsonify, redirect, render_template, request, session
from flask.sessions import SecureCookieSessionInterface
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash

from . import __version__
from .avisos import CHAT, GRAVIDADE, TOKEN, enviar_telegram
from .internet import duracao, periodo
from .nomes import TIPOS, eh_ip, limpar_texto

SENHA_MINIMA = 10
MENSAGENS = {400: "Pedido inválido.", 404: "Não encontrado.", 405: "Não permitido.", 413: "Dados grandes demais.",
             415: "Formato não aceito."}


class Sessao(SecureCookieSessionInterface):
    def get_cookie_secure(self, app):
        return request.is_secure


class Limite:
    def __init__(self, tentativas=5, espera=60, total=50):
        self.tentativas, self.espera, self.total = tentativas, espera, total
        self.lock = threading.Lock()
        self.falhas = {}

    def _limpar(self, agora):
        for k in [k for k, (_, ate) in self.falhas.items() if ate < agora - 900]:
            del self.falhas[k]

    def bloqueado(self, quem):
        agora = time.time()
        with self.lock:
            n, ate = self.falhas.get(quem, (0, 0))
            geral, geral_ate = self.falhas.get("*", (0, 0))
            faltam = max(ate if n >= self.tentativas else 0, geral_ate if geral >= self.total else 0) - agora
            return max(0, int(faltam + 0.999))

    def falhou(self, quem):
        agora = time.time()
        with self.lock:
            self._limpar(agora)
            for chave, limite in ((quem, self.tentativas), ("*", self.total)):
                n = self.falhas.get(chave, (0, 0))[0] + 1
                self.falhas[chave] = (n, agora + min(3600, self.espera * 2 ** max(0, min(n - limite, 6))))

    def acertou(self, quem):
        with self.lock:
            self.falhas.pop(quem, None)


def celula(valor):
    texto = str(valor if valor is not None else "").replace("\r", " ").replace("\n", " ")
    return "'" + texto if texto.lstrip()[:1] in ("=", "+", "-", "@", "\t") else texto


def planilha(nome, cabecalho, linhas):
    saida = io.StringIO()
    w = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    w.writerow(cabecalho)
    w.writerows([celula(v) for v in linha] for linha in linhas)
    return Response("\ufeff" + saida.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename={nome}.csv"})


def data_hora(ts):
    return datetime.fromtimestamp(ts).strftime("%d/%m/%Y %H:%M") if ts else ""


def tamanho(n):
    for unidade in ("B", "kB", "MB", "GB"):
        if n < 1000:
            return f"{n:.0f} {unidade}" if unidade in ("B", "kB") else f"{n:.1f} {unidade}".replace(".", ",")
        n /= 1000
    return f"{n:.2f} TB".replace(".", ",")


def erro(texto, codigo=400):
    return jsonify(erro=texto), codigo


def criar_app(monitor):
    app = Flask(__name__)
    banco, estado, regras = monitor.banco, monitor.estado, monitor.regras
    if not banco.cfg("chave_sessao"):
        banco.definir(chave_sessao=secrets.token_hex(32))
    app.secret_key = banco.cfg("chave_sessao")
    app.session_interface = Sessao()
    app.config.update(SESSION_COOKIE_NAME="monitor", SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
                      PERMANENT_SESSION_LIFETIME=timedelta(hours=12), MAX_CONTENT_LENGTH=512 * 1024,
                      SESSION_REFRESH_EACH_REQUEST=False)
    limite, limite_agente = Limite(), Limite(20, 60, 500)
    app.jinja_env.filters.update(data=data_hora, tamanho=tamanho, duracao=duracao)
    maquina = socket.gethostname().lower()
    nomes_locais = {"localhost", maquina, maquina + ".local", maquina + ".lan", maquina + ".home"}

    def anfitriao():
        try:
            return (urlsplit("//" + request.host).hostname or "").lower()
        except ValueError:
            return ""

    def por_tunel():
        return any(request.headers.get(h) for h in ("CF-Connecting-IP", "X-Forwarded-For", "Forwarded", "X-Real-IP"))

    def neste_computador():
        nome = anfitriao()
        return (request.remote_addr in ("127.0.0.1", "::1") and not por_tunel()
                and nome in ("localhost", "127.0.0.1", "::1"))

    def logado():
        return monitor.demo or (session.get("versao") == banco.cfg("versao_senha") and bool(banco.cfg("senha")))

    def corpo():
        j = request.get_json(silent=True)
        return j if isinstance(j, dict) else {}

    def restrito(f):
        @functools.wraps(f)
        def w(*a, **k):
            if not logado():
                return erro("Entre de novo para continuar.", 401) if request.path.startswith("/api/") else redirect("/")
            return f(*a, **k)
        return w

    @app.before_request
    def porteiro():
        if request.path == "/api/agente":
            return None
        nome = anfitriao()
        if por_tunel() or not (eh_ip(nome) or nome in nomes_locais):
            return erro("Não encontrado.", 404)
        if request.method not in ("GET", "HEAD"):
            origem = request.headers.get("Origin")
            if request.headers.get("X-Monitor") != "1" or not request.is_json or (
                    origem and origem != request.host_url.rstrip("/")):
                return erro("Pedido recusado.", 403)
            if monitor.demo and request.path != "/api/demo":
                return erro("Na demonstração, as alterações ficam desligadas.", 403)
        return None

    @app.after_request
    def cabecalhos(r):
        r.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["Referrer-Policy"] = "no-referrer"
        r.headers["X-Frame-Options"] = "DENY"
        r.headers["Cache-Control"] = "no-cache" if request.path.startswith("/static/") else "no-store"
        return r

    @app.errorhandler(HTTPException)
    def falha_http(e):
        return erro(MENSAGENS.get(e.code, "Não foi possível atender o pedido."), e.code)

    @app.errorhandler(Exception)
    def falha(e):
        app.logger.exception("Erro no portal")
        return erro("Erro interno. Veja o arquivo monitor.log.", 500)

    @app.get("/")
    def inicio():
        if logado():
            return render_template("painel.html", versao=__version__, tipos=TIPOS, demo=monitor.demo)
        if not banco.cfg("senha"):
            return render_template("entrada.html", modo="configurar" if neste_computador() else "aguardando",
                                   minimo=SENHA_MINIMA)
        return render_template("entrada.html", modo="entrar", minimo=SENHA_MINIMA)

    def entrar(versao):
        session.clear()
        session.permanent = True
        session["versao"] = versao

    def nova_senha(senha):
        versao = secrets.token_hex(8)
        banco.definir(senha=generate_password_hash(senha), versao_senha=versao)
        entrar(versao)

    def senha_ruim(senha):
        if not isinstance(senha, str) or not SENHA_MINIMA <= len(senha) <= 200:
            return f"Use uma senha com pelo menos {SENHA_MINIMA} caracteres."
        if len(set(senha)) < 5:
            return "Use uma senha menos repetitiva."
        return ""

    @app.post("/api/configurar")
    def configurar():
        if banco.cfg("senha"):
            return erro("O monitor já foi configurado.", 409)
        if not neste_computador():
            return erro("Faça a primeira configuração no computador onde o monitor está instalado.", 403)
        j = corpo()
        ruim = senha_ruim(j.get("senha"))
        if ruim:
            return erro(ruim)
        if j.get("perfil") not in ("casa", "empresa"):
            return erro("Escolha casa ou empresa.")
        banco.definir(perfil=j["perfil"], nome_rede=limpar_texto(j.get("nome_rede"), 40) or "Minha rede")
        nova_senha(j["senha"])
        return jsonify(ok=True)

    @app.post("/api/entrar")
    def api_entrar():
        quem = request.remote_addr
        espera = limite.bloqueado(quem)
        if espera:
            return erro(f"Muitas tentativas. Aguarde {duracao(espera)}.", 429)
        senha, guardada = corpo().get("senha"), banco.cfg("senha")
        if guardada and isinstance(senha, str) and len(senha) <= 200 and check_password_hash(guardada, senha):
            limite.acertou(quem)
            entrar(banco.cfg("versao_senha"))
            return jsonify(ok=True)
        limite.falhou(quem)
        return erro("Senha incorreta.", 401)

    @app.post("/api/sair")
    def sair():
        session.clear()
        return jsonify(ok=True)

    @app.post("/api/senha")
    @restrito
    def trocar_senha():
        j, quem = corpo(), request.remote_addr
        if limite.bloqueado(quem):
            return erro("Muitas tentativas. Aguarde um pouco.", 429)
        if not isinstance(j.get("atual"), str) or not check_password_hash(banco.cfg("senha"), j["atual"][:200]):
            limite.falhou(quem)
            return erro("A senha atual não confere.", 403)
        ruim = senha_ruim(j.get("nova"))
        if ruim:
            return erro(ruim)
        limite.acertou(quem)
        nova_senha(j["nova"])
        return jsonify(ok=True)

    @app.get("/api/estado")
    @restrito
    def api_estado():
        dados = estado.foto()
        alertas = regras.lista()
        for d in dados["dispositivos"]:
            d["alertas"] = alertas["por_dispositivo"].get(d["id"])
        dados.update(alertas=alertas, internet=monitor.internet.foto(), nome_rede=banco.cfg("nome_rede"),
                     perfil=banco.cfg("perfil"), registrar_sites=banco.cfg("registrar_sites"))
        return jsonify(dados)

    @app.post("/api/alertas/<int:id_>")
    @restrito
    def api_alerta(id_):
        if not regras.agir(id_, corpo().get("acao"), estado):
            return erro("Não foi possível alterar esse alerta.")
        return jsonify(ok=True)

    @app.get("/api/dispositivos/<path:id_>")
    @restrito
    def api_dispositivo(id_):
        dados = estado.detalhe(id_)
        return jsonify(dados) if dados else erro("Aparelho não encontrado.", 404)

    @app.post("/api/dispositivos/<path:id_>")
    @restrito
    def api_editar(id_):
        j = corpo()
        with estado.lock:
            d = estado.disp.get(id_)
            if not d:
                return erro("Aparelho não encontrado.", 404)
            if "tipo" in j and j["tipo"] not in ("", *TIPOS):
                return erro("Tipo desconhecido.")
            if "apelido" in j:
                d.apelido = limpar_texto(j["apelido"], 60)
            if "tipo" in j:
                d.tipo_manual = j["tipo"]
            for campo in ("confiavel", "vigiar"):
                if campo in j:
                    setattr(d, campo, int(j[campo] is True))
            if d.confiavel:
                regras.fechar("novo_dispositivo", d)
            if not d.vigiar:
                regras.fechar("ausente", d)
            estado.salvar()
        return jsonify(ok=True)

    @app.delete("/api/dispositivos/<path:id_>")
    @restrito
    def api_esquecer(id_):
        estado.esquecer(id_)
        return jsonify(ok=True)

    @app.get("/api/internet")
    @restrito
    def api_internet():
        dias = 30 if request.args.get("dias") == "30" else 7
        dados = periodo(banco, dias)
        dados["horas"] = banco.ler(
            "SELECT minuto/60*3600 AS hora, AVG(latencia) AS latencia, SUM(falhas) AS falhas, SUM(testes) AS testes "
            "FROM qualidade WHERE minuto >= ? GROUP BY minuto/60 ORDER BY hora", (int(time.time() // 60) - dias * 1440,))
        return jsonify(dados)

    def ajustes_publicos():
        chaves = ("perfil", "nome_rede", "acesso_rede", "registrar_sites", "dias_sites", "dias_historico",
                  "listas_ativas", "url_lista", "telegram_chat", "avisar_gravidade", "avisar_novos", "avisar_quedas",
                  "url_externa", "lista_quando", "lista_erro")
        return {c: banco.cfg(c) for c in chaves} | {
            "telegram_token": bool(banco.cfg("telegram_token")), "lista_total": len(regras.perigosos),
            "endereco": monitor.endereco(), "erro_rede": monitor.erro_rede}

    @app.get("/api/ajustes")
    @restrito
    def api_ajustes():
        return jsonify(ajustes_publicos())

    @app.post("/api/ajustes")
    @restrito
    def api_salvar_ajustes():
        j, novo = corpo(), {}
        for c in ("acesso_rede", "registrar_sites", "listas_ativas", "avisar_novos", "avisar_quedas"):
            if c in j:
                if not isinstance(j[c], bool):
                    return erro("Valor inválido.")
                novo[c] = j[c]
        for c, menor, maior in (("dias_sites", 1, 180), ("dias_historico", 30, 1825)):
            if c in j:
                if type(j[c]) is not int or not menor <= j[c] <= maior:
                    return erro(f"Informe um número de dias entre {menor} e {maior}.")
                novo[c] = j[c]
        if "perfil" in j:
            if j["perfil"] not in ("casa", "empresa"):
                return erro("Escolha casa ou empresa.")
            novo["perfil"] = j["perfil"]
        if "nome_rede" in j:
            novo["nome_rede"] = limpar_texto(j["nome_rede"], 40) or "Minha rede"
        if "avisar_gravidade" in j:
            if j["avisar_gravidade"] not in GRAVIDADE:
                return erro("Gravidade desconhecida.")
            novo["avisar_gravidade"] = j["avisar_gravidade"]
        for c in ("url_lista", "url_externa"):
            if c in j:
                url = str(j[c]).strip()[:300]
                partes = urlsplit(url)
                if url and (partes.scheme != "https" or not partes.hostname or partes.username):
                    return erro("O endereço precisa começar com https://.")
                novo[c] = url
        if j.get("telegram_token"):
            if not TOKEN.match(str(j["telegram_token"]).strip()):
                return erro("O token do Telegram está em formato inválido.")
            novo["telegram_token"] = str(j["telegram_token"]).strip()
        if "telegram_chat" in j:
            chat = str(j["telegram_chat"]).strip()
            if chat and not CHAT.match(chat):
                return erro("O ID da conversa do Telegram tem só números.")
            novo["telegram_chat"] = chat
        if j.get("telegram_remover") is True:
            novo.update(telegram_token="", telegram_chat="")
        if novo.get("registrar_sites") and not banco.cfg("registrar_sites") and j.get("ciente") is not True:
            return erro("Confirme que as pessoas foram avisadas antes de registrar sites.")
        ligar_lista = {"url_lista", "listas_ativas"} & {c for c in novo if novo[c] != banco.cfg(c)}
        banco.definir(**novo)
        if novo.get("registrar_sites") is False:
            estado.apagar_sites()
        if ligar_lista:
            threading.Thread(target=regras.atualizar_lista, daemon=True).start()
        if "acesso_rede" in novo:
            monitor.aplicar_rede()
        return jsonify(ajustes_publicos())

    @app.post("/api/telegram")
    @restrito
    def api_telegram():
        try:
            enviar_telegram(banco.cfg("telegram_token"), banco.cfg("telegram_chat"),
                            f"{banco.cfg('nome_rede')}: teste do Monitor de Rede. Os avisos vão chegar aqui.")
        except ValueError as e:
            return erro(str(e))
        return jsonify(ok=True)

    @app.delete("/api/sites")
    @restrito
    def api_apagar_sites():
        estado.apagar_sites()
        return jsonify(ok=True)

    @app.get("/api/agentes")
    @restrito
    def api_agentes():
        return jsonify(agentes=monitor.agentes.listar(), acesso_rede=banco.cfg("acesso_rede"),
                       endereco=monitor.endereco())

    @app.post("/api/agentes")
    @restrito
    def api_criar_agente():
        if not banco.cfg("acesso_rede"):
            return erro("Ligue primeiro o acesso pela rede, em Ajustes.")
        _, token = monitor.agentes.criar(corpo().get("nome"))
        return jsonify(monitor.config_agente(token))

    @app.delete("/api/agentes/<id_>")
    @restrito
    def api_remover_agente(id_):
        monitor.agentes.remover(id_)
        return jsonify(ok=True)

    @app.post("/api/agente")
    def api_agente():
        ip = request.remote_addr or ""
        if ip in ("127.0.0.1", "::1") and por_tunel():
            externo = (request.headers.get("CF-Connecting-IP") or "").strip()
            ip = str(ipaddress.ip_address(externo)) if eh_ip(externo) else "externo"
        if limite_agente.bloqueado(ip):
            return erro("Muitas tentativas.", 429)
        autorizacao = request.headers.get("Authorization", "")
        agente = monitor.agentes.conferir(autorizacao[7:]) if autorizacao.startswith("Bearer ") else None
        if not agente:
            limite_agente.falhou(ip)
            return erro("Agente não autorizado.", 403)
        if not monitor.agentes.receber(agente, corpo(), ip):
            return erro("Dados incompletos.")
        return jsonify(ok=True, sites=banco.cfg("registrar_sites"))

    @app.get("/planilhas/aparelhos.csv")
    @restrito
    def csv_aparelhos():
        return planilha("aparelhos", ["nome", "tipo", "ip", "mac", "fabricante", "conectado", "visto_pela_ultima_vez",
                                      "download_hoje_mb", "upload_hoje_mb"],
                        [(d["nome"], d["tipo"], d["ip"], d["mac"], d["fabricante"], "sim" if d["online"] else "não",
                          data_hora(d["ultimo"]), f"{d['down_hoje'] / 1e6:.1f}".replace(".", ","),
                          f"{d['up_hoje'] / 1e6:.1f}".replace(".", ",")) for d in estado.foto()["dispositivos"]])

    @app.get("/planilhas/alertas.csv")
    @restrito
    def csv_alertas():
        regras.salvar()
        return planilha("alertas", ["situacao", "gravidade", "primeira_vez", "ultima_vez", "ocorrencias", "aparelho",
                                    "alerta", "detalhe"],
                        [(a["status"], a["sev"], data_hora(a["primeiro"]), data_hora(a["ultimo"]), a["contagem"],
                          a["nome"], a["titulo"], a["detalhe"])
                         for a in banco.ler("SELECT * FROM alertas ORDER BY ultimo DESC LIMIT 20000")])

    @app.get("/planilhas/quedas.csv")
    @restrito
    def csv_quedas():
        return planilha("quedas", ["inicio", "fim", "duracao_minutos", "origem_provavel"],
                        [(data_hora(q["inicio"]), data_hora(q["fim"]),
                          f"{(q['fim'] - q['inicio']) / 60:.1f}".replace(".", ","), q["origem"])
                         for q in banco.ler("SELECT * FROM quedas ORDER BY inicio DESC")])

    @app.get("/planilhas/sites.csv")
    @restrito
    def csv_sites():
        estado.salvar()
        return planilha("sites", ["data_hora", "aparelho", "endereco", "site", "categoria"],
                        [(data_hora(a["ts"]), a["rotulo"], a["endereco"], a["site"], a["categoria"]) for a in banco.ler(
                            "SELECT a.*, COALESCE(NULLIF(d.apelido,''), NULLIF(d.nome,''), d.mac, '') AS rotulo "
                            "FROM acessos a LEFT JOIN dispositivos d ON d.id=a.dispositivo ORDER BY ts DESC LIMIT 200000")])

    @app.get("/relatorio")
    @restrito
    def relatorio():
        dias = 30 if request.args.get("dias") == "30" else 7
        estado.salvar()
        regras.salvar()
        agora = time.time()
        dia = datetime.fromtimestamp(agora - (dias - 1) * 86400).strftime("%Y-%m-%d")
        consumo = banco.ler(
            "SELECT c.dispositivo, SUM(c.down) AS down, SUM(c.up) AS up, "
            "COALESCE(NULLIF(d.apelido,''), NULLIF(d.nome,''), NULLIF(d.fabricante,''), 'Aparelho sem nome') AS nome "
            "FROM consumo c LEFT JOIN dispositivos d ON d.id=c.dispositivo WHERE c.dia >= ? GROUP BY c.dispositivo "
            "ORDER BY SUM(c.down)+SUM(c.up) DESC LIMIT 15", (dia,))
        alertas = banco.ler("SELECT * FROM alertas WHERE ultimo >= ? AND sev != 'baixa' ORDER BY "
                            "CASE sev WHEN 'critica' THEN 0 WHEN 'alta' THEN 1 ELSE 2 END, ultimo DESC LIMIT 60",
                            (agora - dias * 86400,))
        novos = banco.ler("SELECT * FROM dispositivos WHERE primeiro >= ? ORDER BY primeiro DESC LIMIT 60",
                          (agora - dias * 86400,))
        return render_template("relatorio.html", dias=dias, agora=agora, inicio=agora - dias * 86400,
                               nome_rede=banco.cfg("nome_rede"), internet=periodo(banco, dias, agora), consumo=consumo,
                               alertas=alertas, novos=novos, total=len(estado.disp),
                               gravidades={"critica": "Crítico", "alta": "Alto", "media": "Médio"})

    return app
