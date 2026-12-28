import collections
import logging
import math
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from urllib.parse import urlsplit

from .nomes import categoria, dominio_base, eh_ip, ip_publico, limpar_texto, normalizar_dominio

registro = logging.getLogger("monitor")
ORDEM = {"critica": 0, "alta": 1, "media": 2, "baixa": 3}
APRENDIZADO = 900
ENVIO_ALTO = 1_500_000
MAX_LISTA = 20_000_000

REMOTO_APP = {
    "anydesk": "AnyDesk", "teamviewer": "TeamViewer", "rustdesk": "RustDesk", "ultraviewer": "UltraViewer",
    "supremo": "Supremo", "aeroadmin": "AeroAdmin", "screenconnect": "ScreenConnect", "splashtop": "Splashtop",
    "ammyy": "Ammyy Admin", "radmin": "Radmin", "logmein": "LogMeIn", "rutserv": "Remote Utilities",
    "rfusclient": "Remote Utilities", "dwagent": "DWService", "parsec": "Parsec", "ngrok": "ngrok",
    "cloudflared": "Cloudflare Tunnel", "remoting_host": "Chrome Remote Desktop",
}
REMOTO_SITE = {
    "anydesk.com": "AnyDesk", "teamviewer.com": "TeamViewer", "rustdesk.com": "RustDesk",
    "ultraviewer.net": "UltraViewer", "supremocontrol.com": "Supremo", "aeroadmin.com": "AeroAdmin",
    "screenconnect.com": "ScreenConnect", "splashtop.com": "Splashtop", "ammyy.com": "Ammyy Admin",
    "radmin.com": "Radmin", "logmein.com": "LogMeIn", "remoteutilities.com": "Remote Utilities",
    "dwservice.net": "DWService", "parsec.app": "Parsec", "ngrok.io": "ngrok", "ngrok-free.app": "ngrok",
    "ngrok.app": "ngrok", "trycloudflare.com": "Cloudflare Tunnel",
    "remotedesktop.google.com": "Chrome Remote Desktop", "remotedesktop-pa.googleapis.com": "Chrome Remote Desktop",
}
MINERACAO = ("minexmr.com", "nanopool.org", "2miners.com", "f2pool.com", "supportxmr.com", "hashvault.pro",
             "nicehash.com", "moneroocean.stream", "c3pool.com", "herominers.com", "unmineable.com", "xmrpool.eu",
             "minergate.com", "coinhive.com", "ethermine.org", "viabtc.com")
TOR = ("torproject.org", "tor2web.org")
VPN = ("nordvpn.com", "protonvpn.com", "expressvpn.com", "surfshark.com", "windscribe.com", "hotspotshield.com",
       "hide.me", "psiphon.ca", "psiphon3.com", "ultrasurf.us", "tunnelbear.com", "cyberghostvpn.com",
       "urban-vpn.com", "browsec.com", "zenmate.com", "hola.org", "vpnbook.com", "privateinternetaccess.com",
       "mullvad.net")
ENVIO_ARQUIVOS = ("pastebin.com", "transfer.sh", "gofile.io", "file.io", "temp.sh", "catbox.moe", "0x0.st",
                  "sendspace.com", "mega.nz", "mega.io", "wetransfer.com")
DNS_SEGURO = ("dns.google", "cloudflare-dns.com", "dns.quad9.net", "dns.nextdns.io", "doh.opendns.com",
              "dns.adguard.com", "dns.adguard-dns.com")
FINAIS_SUSPEITOS = {"tk", "ml", "ga", "cf", "gq", "top", "xyz", "zip", "mov", "click", "cam", "rest", "cyou", "icu",
                    "sbs", "buzz", "bond", "monster", "quest", "lol"}
COMPARTILHADOS = {
    "docs.google.com", "drive.google.com", "sites.google.com", "forms.gle", "storage.googleapis.com",
    "firebasestorage.googleapis.com", "docs.googleusercontent.com", "onedrive.live.com", "1drv.ms",
    "forms.office.com", "github.com", "raw.githubusercontent.com", "www.dropbox.com", "dropbox.com",
    "dl.dropboxusercontent.com", "bit.ly", "t.co", "discord.com", "cdn.discordapp.com", "telegra.ph", "t.me",
    "www.google.com", "google.com", "www.youtube.com", "youtube.com",
}
SISTEMA_ALTO = {"mshta.exe", "rundll32.exe", "regsvr32.exe", "certutil.exe", "bitsadmin.exe", "wscript.exe",
                "cscript.exe", "installutil.exe", "msbuild.exe"}
SISTEMA_MEDIO = {"powershell.exe", "pwsh.exe", "cmd.exe"}
ATAQUE = ("xmrig", "nc.exe", "ncat", "netcat", "psexec", "mimikatz", "nmap", "masscan", "lazagne", "cobaltstrike",
          "plink")
PORTAS = {3389: "Área de Trabalho Remota", 22: "SSH", 23: "Telnet", 21: "FTP", 5900: "VNC", 445: "pastas (SMB)",
          139: "pastas (NetBIOS)", 5985: "WinRM", 5986: "WinRM", 1433: "SQL Server", 1521: "Oracle", 3306: "MySQL",
          5432: "PostgreSQL", 3050: "Firebird", 7070: "AnyDesk direto"}
POR_APARELHO = {"envio_alto", "agente_parou", "varredura", "varredura_portas", "entrada", "senha_errada", "rdp",
                "antivirus", "pasta_temporaria", "programa_sistema", "ausente"}
NAO_PERMITIVEIS = {"site_perigoso", "mineracao", "ameaca"}

O_QUE_FAZER = {
    "site_perigoso": "Rode o antivírus nesse aparelho. Se alguém digitou senha ou cartão nesse site, troque a senha "
                     "e avise o banco. Listas públicas podem errar: confira o endereço antes de concluir.",
    "acesso_remoto": "Confirme se o acesso foi combinado, por exemplo com o suporte de um sistema. Se ninguém "
                     "autorizou, desinstale o programa e troque as senhas usadas no computador.",
    "mineracao": "Quase sempre é vírus usando o computador para gerar criptomoeda. Desconecte da rede e rode o antivírus.",
    "tor": "O Tor esconde a navegação. Pergunte a quem usa o aparelho.",
    "vpn": "Uma VPN esconde os acessos. Pergunte a quem usa o aparelho.",
    "envio_arquivos": "Confira se o envio de arquivos era esperado.",
    "dns_seguro": "O navegador esconde parte dos endereços deste monitor. Não é um risco por si só.",
    "apostas": "Site de apostas. Converse com quem usa o aparelho, se for o caso.",
    "final_suspeito": "Muitos golpes usam endereços com esse final. Confira se o site é conhecido.",
    "nome_aleatorio": "Vírus costumam usar nomes assim, mas serviços legítimos também. Confira se o site é conhecido.",
    "programa_sistema": "Vírus usam programas do próprio Windows para baixar arquivos. Veja o que estava rodando.",
    "ferramenta": "Ferramenta comum em ataques. Confirme se foi instalada por quem cuida dos computadores.",
    "pasta_temporaria": "Instaladores fazem isso por pouco tempo. Se continuar, verifique o arquivo com o antivírus.",
    "entrada": "Alguém da internet tentou conectar neste aparelho. Se não foi liberado de propósito, remova o "
               "redirecionamento de porta no roteador.",
    "antivirus": "Ligue a proteção em tempo real nesse computador.",
    "ameaca": "Confira o arquivo e rode uma verificação completa. Se o antivírus não removeu, tire o computador da rede.",
    "senha_errada": "Alguém pode estar tentando adivinhar a senha. Se a origem for a internet, feche o acesso remoto.",
    "rdp": "Confirme se esse acesso remoto foi autorizado.",
    "falso_roteador": "Se você trocou o roteador, clique em Permitir. Se não trocou, localize o aparelho por esse MAC "
                      "e desconecte: pode ser alguém tentando espionar a rede.",
    "varredura": "O aparelho está procurando outros na rede. Vírus fazem isso, mas scanners e câmeras também.",
    "varredura_portas": "O aparelho tentou conectar em muitos endereços. Verifique com o antivírus.",
    "novo_dispositivo": "Se você reconhece o aparelho, dê um nome a ele. Se não reconhece, troque a senha do Wi-Fi.",
    "envio_alto": "Confira se é backup ou envio de vídeo. Se ninguém reconhece, verifique o aparelho.",
    "agente_parou": "O computador está na rede, mas o agente não envia dados. Reinicie o computador ou reinstale o agente.",
    "ausente": "Confira se o aparelho está ligado e com o cabo ou Wi-Fi conectado.",
}


def termina(nome, dominios):
    return next((d for d in dominios if nome == d or nome.endswith("." + d)), "")


def entropia(texto):
    return -sum(n / len(texto) * math.log2(n / len(texto)) for n in collections.Counter(texto).values())


def nome_aleatorio(rotulo):
    vogais = sum(c in "aeiou" for c in rotulo)
    return len(rotulo) >= 12 and entropia(rotulo) > 3.3 and vogais / len(rotulo) < 0.25


def ler_data(texto):
    try:
        return datetime.fromisoformat(str(texto)).timestamp()
    except (ValueError, OSError, OverflowError):
        return None


def ler_lista(texto):
    hosts = set()
    for linha in texto.splitlines():
        linha = linha.strip()
        if not linha or linha[0] in "#!":
            continue
        try:
            host = urlsplit(linha).hostname if "://" in linha else linha.split()[-1]
        except ValueError:
            continue
        host = normalizar_dominio(host or "")
        if host and host not in COMPARTILHADOS:
            hosts.add(host)
    return hosts


class Regras:
    def __init__(self, banco, avisos=None):
        self.banco, self.avisos = banco, avisos
        self.lock = threading.RLock()
        self.perigosos = set(banco.cfg("lista_hosts", []))
        self.arp, self.syn = {}, {}
        self.inicio = time.time()
        if not banco.cfg("aprendizado_ate"):
            banco.definir(aprendizado_ate=time.time() + APRENDIZADO)
        self.recarregar()

    def recarregar(self):
        with self.lock:
            linhas = self.banco.ler("SELECT * FROM alertas WHERE status='aberto' OR fechado_em > ?",
                                    (time.time() - 86400,))
            self.ativos = {}
            for a in sorted(linhas, key=lambda x: x["id"]):
                self.ativos[a["chave"]] = a
            self.sujos = set()
            self.permitidos = {(r["regra"], r["valor"]) for r in self.banco.ler("SELECT regra, valor FROM permitidos")}

    @staticmethod
    def permissao(regra, valor, dispositivo):
        return regra, f"{valor}@{dispositivo}" if regra in POR_APARELHO else valor

    def alertar(self, regra, sev, d, valor, titulo, detalhe, ts=None):
        agora = time.time()
        ts, valor = ts or agora, str(valor)[:200]
        id_, nome = (d.id, d.rotulo) if d else ("", "Rede")
        with self.lock:
            if self.permissao(regra, valor, id_) in self.permitidos:
                return False
            chave = f"{regra}|{id_}|{valor}"
            a = self.ativos.get(chave)
            if a and (a["status"] == "aberto" or agora - a["fechado_em"] < 43200):
                a["ultimo"] = max(a["ultimo"], ts)
                a["contagem"] += 1
                self.sujos.add(chave)
                return False
            a = {"chave": chave, "regra": regra, "sev": sev, "dispositivo": id_, "nome": nome, "valor": valor,
                 "titulo": titulo[:200], "detalhe": detalhe[:1000], "recomendacao": O_QUE_FAZER[regra],
                 "primeiro": ts, "ultimo": ts, "contagem": 1, "status": "aberto", "fechado_em": 0}
            cursor = self.banco.gravar(
                f"INSERT INTO alertas({','.join(a)}) VALUES({','.join('?' * len(a))})", tuple(a.values()))  # noqa: S608
            a["id"] = cursor.lastrowid
            self.ativos[chave] = a
        registro.info("Alerta %s: %s (%s)", sev, titulo, nome)
        if self.avisos:
            self.avisos.alerta(a)
        return True

    def salvar(self):
        with self.lock:
            linhas = [(a["ultimo"], a["contagem"], a["id"]) for c in self.sujos if (a := self.ativos.get(c))]
            self.sujos.clear()
            self.banco.gravar_varios("UPDATE alertas SET ultimo=?, contagem=? WHERE id=?", linhas)

    def agir(self, id_, acao, estado=None):
        with self.lock:
            achado = self.banco.ler("SELECT * FROM alertas WHERE id=?", (id_,))
            if not achado:
                return False
            a, agora = achado[0], time.time()
            if acao == "resolver":
                self.banco.gravar("UPDATE alertas SET status='resolvido', fechado_em=? WHERE id=?", (agora, id_))
            elif acao == "reabrir":
                regra, valor = self.permissao(a["regra"], a["valor"], a["dispositivo"])
                self.banco.gravar("DELETE FROM permitidos WHERE regra=? AND valor=?", (regra, valor))
                self.banco.gravar("UPDATE alertas SET status='aberto', fechado_em=0 WHERE id=?", (id_,))
            elif acao == "permitir" and a["regra"] not in NAO_PERMITIVEIS:
                if a["regra"] == "falso_roteador":
                    if estado:
                        estado.gateway_mac = a["valor"]
                        self.banco.definir(gateway_mac=a["valor"], gateway_ip=estado.gateway)
                    self.banco.gravar("UPDATE alertas SET status='permitido', fechado_em=? WHERE id=?", (agora, id_))
                else:
                    alvo = self.permissao(a["regra"], a["valor"], a["dispositivo"])
                    self.banco.gravar("INSERT OR IGNORE INTO permitidos VALUES(?,?)", alvo)
                    for b in self.banco.ler("SELECT id, regra, valor, dispositivo FROM alertas WHERE status='aberto'"):
                        if self.permissao(b["regra"], b["valor"], b["dispositivo"]) == alvo:
                            self.banco.gravar("UPDATE alertas SET status='permitido', fechado_em=? WHERE id=?",
                                              (agora, b["id"]))
            else:
                return False
            self.salvar()
            self.recarregar()
            return True

    def fechar(self, regra, d):
        with self.lock:
            for a in [a for a in self.ativos.values()
                      if a["regra"] == regra and a["dispositivo"] == d.id and a["status"] == "aberto"]:
                self.banco.gravar("UPDATE alertas SET status='resolvido', fechado_em=? WHERE id=?",
                                  (time.time(), a["id"]))
                del self.ativos[a["chave"]]

    def lista(self):
        campos = ("id", "regra", "sev", "dispositivo", "nome", "titulo", "detalhe", "recomendacao", "primeiro",
                  "ultimo", "contagem", "status")
        self.salvar()
        with self.lock:
            abertos = sorted((a for a in self.ativos.values() if a["status"] == "aberto"),
                             key=lambda a: (ORDEM[a["sev"]], -a["ultimo"]))
            por_disp = {}
            for a in abertos:
                r = por_disp.setdefault(a["dispositivo"], {"qtd": 0, "pior": a["sev"]})
                r["qtd"] += 1
            fechados = self.banco.ler("SELECT * FROM alertas WHERE status != 'aberto' ORDER BY fechado_em DESC LIMIT 50")

        def publico(a):
            return {c: a[c] for c in campos} | {"permitivel": a["regra"] not in NAO_PERMITIVEIS}

        return {"abertos": [publico(a) for a in abertos[:200]], "total": len(abertos), "por_dispositivo": por_disp,
                "fechados": [publico(a) for a in fechados],
                "aprendendo": time.time() < self.banco.cfg("aprendizado_ate")}

    def aparelho_novo(self, d, aleatorio):
        if time.time() < self.banco.cfg("aprendizado_ate"):
            return
        marca = f", fabricante {d.fabricante.rstrip('.')}" if d.fabricante else ""
        extra = " Celulares usam endereço aleatório, então pode ser um aparelho conhecido que mudou." if aleatorio else ""
        self.alertar("novo_dispositivo", "baixa" if aleatorio else "media", d, d.mac, "Aparelho novo na rede",
                     f"Endereço {d.mac}{marca}.{extra}")

    def falso_roteador(self, d, mac):
        self.alertar("falso_roteador", "critica", d, mac, "Outro aparelho respondeu como se fosse o roteador",
                     f"O endereço do roteador passou a responder pelo MAC {mac}, diferente do conhecido.")

    def comportamento(self, d, agora, segundos):
        d.envio_alto = d.envio_alto + segundos if d.up_taxa > ENVIO_ALTO else 0
        if 120 <= d.envio_alto < 120 + segundos:
            self.alertar("envio_alto", "media", d, "envio", "Envio de dados alto por 2 minutos",
                         f"Enviou mais de {ENVIO_ALTO * 8 / 1e6:.0f} Mbps sem parar.")
        if d.vigiar:
            if d.presente(agora) and not d.avisou_ausencia:
                self.fechar_se_houver("ausente", d)
            elif not d.presente(agora) and not d.avisou_ausencia and agora - self.inicio > 240:
                d.avisou_ausencia = True
                self.fechar("ausente", d)
                self.esquecer_recente("ausente", d)
                self.alertar("ausente", "alta", d, "ausente", "Aparelho vigiado saiu da rede",
                             f"{d.rotulo} parou de responder às {datetime.fromtimestamp(d.ultimo):%H:%M}.", d.ultimo)
        if (d.agente_id and d.agente_visto and not d.fora and agora - d.agente_visto > 600 and d.presente(agora)):
            self.alertar("agente_parou", "media", d, "agente", "O agente parou de enviar dados",
                         "O computador responde na rede, mas o agente está em silêncio há mais de 10 minutos.")

    def fechar_se_houver(self, regra, d):
        a = self.ativos.get(f"{regra}|{d.id}|{regra}")
        if a and a["status"] == "aberto":
            self.fechar(regra, d)

    def esquecer_recente(self, regra, d):
        with self.lock:
            self.ativos.pop(f"{regra}|{d.id}|{regra}", None)

    def janela(self, mapa, d, item, limite):
        agora = time.time()
        inicio, itens = mapa.get(d.id, (0, None))
        if agora - inicio > 60:
            if len(mapa) > 5000:
                mapa.clear()
            inicio, itens = agora, set()
            mapa[d.id] = (inicio, itens)
        if len(itens) < limite:
            itens.add(item)
            return len(itens) == limite
        return False

    def varredura_arp(self, d, alvo):
        if self.janela(self.arp, d, alvo, 50):
            self.alertar("varredura", "alta", d, "arp", "Aparelho procurando outros na rede",
                         "Procurou 50 endereços em menos de 1 minuto.")

    def varredura_portas(self, d, destino, porta):
        if self.janela(self.syn, d, (destino, porta), 250):
            self.alertar("varredura_portas", "alta", d, "portas", "Aparelho testando muitas conexões",
                         "Tentou conectar em 250 endereços ou portas diferentes em menos de 1 minuto.")

    def entrada(self, d, porta, origem, app="", via="agente"):
        servico = PORTAS.get(porta)
        quem = f" Programa: {app}." if app else ""
        self.alertar("entrada", "critica" if servico else "alta", d, porta,
                     f"Conexão vinda da internet na porta {porta}" + (f" ({servico})" if servico else ""),
                     f"Origem: {origem}.{quem} Visto {'pelo agente' if via == 'agente' else 'na rede'}.")

    def dominio(self, d, nome, completo):
        site = dominio_base(nome)
        perigoso = nome not in COMPARTILHADOS and (nome in self.perigosos or
                                                  (nome.startswith("www.") and nome[4:] in self.perigosos))
        if perigoso:
            self.alertar("site_perigoso", "critica", d, nome, f"Site em lista de golpes: {nome}",
                         "O endereço está em uma lista pública de sites falsos ou perigosos.")
        if termina(nome, MINERACAO):
            self.alertar("mineracao", "critica", d, site, "Mineração de criptomoeda",
                         f"O aparelho falou com {nome}, um servidor de mineração.")
        if not completo:
            return
        remoto = termina(nome, REMOTO_SITE)
        if remoto:
            self.alertar("acesso_remoto", "media", d, REMOTO_SITE[remoto],
                         f"Programa de acesso remoto: {REMOTO_SITE[remoto]}", f"O aparelho falou com {nome}.")
        if termina(nome, TOR):
            self.alertar("tor", "alta", d, "tor", "Uso do Tor", f"Acesso a {nome}.")
        if termina(nome, VPN):
            self.alertar("vpn", "media", d, site, f"VPN ou proxy: {site}", f"Acesso a {nome}.")
        if termina(nome, ENVIO_ARQUIVOS):
            self.alertar("envio_arquivos", "baixa", d, site, f"Site de envio de arquivos: {site}", f"Acesso a {nome}.")
        if termina(nome, DNS_SEGURO):
            self.alertar("dns_seguro", "baixa", d, site, "Navegador usando DNS seguro", f"Uso de {nome}.")
        if categoria(site) == "Apostas":
            self.alertar("apostas", "baixa", d, site, f"Site de apostas: {site}", f"Acesso a {nome}.")
        if not perigoso:
            if nome.rsplit(".", 1)[-1] in FINAIS_SUSPEITOS:
                self.alertar("final_suspeito", "baixa", d, site, f"Site com final suspeito: {site}", f"Acesso a {nome}.")
            if nome_aleatorio(site.split(".")[0]):
                self.alertar("nome_aleatorio", "baixa", d, site, f"Site com nome aleatório: {site}", f"Acesso a {nome}.")

    def programa(self, d, app, caminho, destinos):
        a = app.lower()
        para = f" Destinos: {', '.join(destinos[:5])}." if destinos else ""
        remoto = next((nome for pista, nome in REMOTO_APP.items() if a.startswith(pista) or f"_{pista}" in a), "")
        if remoto:
            self.alertar("acesso_remoto", "alta", d, remoto, f"Programa de acesso remoto: {remoto}",
                         f"{app} está conectado à internet.{para}")
        if a in SISTEMA_ALTO or a in SISTEMA_MEDIO:
            self.alertar("programa_sistema", "alta" if a in SISTEMA_ALTO else "media", d, a,
                         f"Programa do Windows usando a internet: {app}", f"Confira o que ele estava fazendo.{para}")
        if a.startswith(ATAQUE):
            self.alertar("ferramenta", "alta", d, a, f"Ferramenta usada em ataques: {app}", f"Arquivo: {caminho}.{para}")
        if "\\temp\\" in caminho.lower():
            self.alertar("pasta_temporaria", "media", d, a, f"Programa rodando da pasta temporária: {app}",
                         f"Arquivo: {caminho}.{para}")

    def computador(self, d, dados):
        def itens(chave, limite):
            valor = dados.get(chave)
            valor = valor if isinstance(valor, list) else [valor]
            return [x for x in valor[:limite] if isinstance(x, dict)]

        antivirus = itens("av", 10)
        if antivirus and not any(x.get("ativo") for x in antivirus):
            nomes = ", ".join(limpar_texto(x.get("nome")) for x in antivirus)
            self.alertar("antivirus", "alta", d, "desligado", "Antivírus desligado", f"Instalado e desligado: {nomes}.")
        elif antivirus:
            self.fechar("antivirus", d)
        for t in itens("ameacas", 20):
            nome = limpar_texto(t.get("nome"), 120) or "ameaça sem nome"
            ts = ler_data(t.get("quando"))
            if ts and ts < time.time() - 30 * 86400:
                continue
            removida = bool(t.get("resolvido"))
            self.alertar("ameaca", "alta" if removida else "critica", d, f"{nome}|{limpar_texto(t.get('quando'), 30)}",
                         f"Antivírus encontrou: {nome}",
                         f"Arquivo: {limpar_texto(t.get('arquivo'), 300) or 'não informado'}. "
                         + ("O antivírus removeu." if removida else "O antivírus não conseguiu remover."), ts)
        origens = collections.defaultdict(list)
        for f in itens("falhas", 500):
            origem = str(f.get("ip") or "")
            origens[origem if eh_ip(origem) else ""].append(limpar_texto(f.get("usuario"), 40) or "?")
        for origem, usuarios in origens.items():
            if len(usuarios) >= 10:
                externo = ip_publico(origem)
                interno = not origem or origem in ("127.0.0.1", "::1")
                self.alertar("senha_errada", "critica" if externo else "media" if interno else "alta", d,
                             origem or "local", f"{len(usuarios)} tentativas de senha erradas",
                             f"Origem: {origem or 'o próprio computador'}. Usuários: {', '.join(sorted(set(usuarios))[:10])}.")
        for r in itens("rdp", 50):
            origem, usuario = str(r.get("ip") or ""), limpar_texto(r.get("usuario"), 40)
            if eh_ip(origem):
                externo = ip_publico(origem)
                self.alertar("rdp", "critica" if externo else "baixa", d, f"{origem}|{usuario}",
                             "Acesso remoto vindo da internet" if externo else "Acesso remoto ao computador",
                             f"{usuario} entrou a partir de {origem}.", ler_data(r.get("quando")))

    def atualizar_lista(self, abrir=urllib.request.urlopen):
        url = self.banco.cfg("url_lista")
        if not self.banco.cfg("listas_ativas") or not str(url).startswith("https://"):
            self.perigosos = set()
            return
        try:
            pedido = urllib.request.Request(url, headers={"User-Agent": "MonitorRede/1.0"})  # noqa: S310
            with abrir(pedido, timeout=60) as r:
                dados = r.read(MAX_LISTA + 1)
            if len(dados) > MAX_LISTA:
                raise ValueError("lista grande demais")
            hosts = ler_lista(dados.decode("utf-8", "ignore"))
            if not hosts:
                raise ValueError("lista vazia ou em formato desconhecido")
            self.perigosos = hosts
            self.banco.definir(lista_hosts=sorted(hosts), lista_quando=time.time(), lista_erro="")
        except (OSError, ValueError) as e:
            self.banco.definir(lista_erro=str(e)[:150])
            registro.warning("Lista de sites perigosos não atualizada: %s", e)

    def rodar_lista(self, parar):
        while not parar.is_set():
            self.atualizar_lista()
            parar.wait(6 * 3600)
