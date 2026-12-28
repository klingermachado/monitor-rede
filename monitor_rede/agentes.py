import hashlib
import hmac
import math
import secrets
import time

from .nomes import ip_publico, limpar_texto, normalizar_mac

MAX_TAXA = 12_500_000_000


def resumo(segredo):
    return hashlib.sha256(segredo.encode()).hexdigest()


def numero(valor, maximo):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        return 0
    return min(max(0, valor), maximo)


def lista(valor, limite, tipo):
    return [x for x in valor[:limite] if isinstance(x, tipo)] if isinstance(valor, list) else []


class Agentes:
    def __init__(self, banco, estado):
        self.banco, self.estado = banco, estado

    def criar(self, nome):
        id_, segredo = secrets.token_hex(6), secrets.token_urlsafe(32)
        self.banco.gravar("INSERT INTO agentes(id, nome, segredo, criado) VALUES(?,?,?,?)",
                          (id_, limpar_texto(nome, 60) or "Computador", resumo(segredo), time.time()))
        return id_, f"{id_}.{segredo}"

    def conferir(self, token):
        id_, _, segredo = str(token).partition(".")
        achado = self.banco.ler("SELECT * FROM agentes WHERE id=?", (id_[:32],))
        guardado = achado[0]["segredo"] if achado else resumo("")
        return achado[0] if hmac.compare_digest(guardado, resumo(segredo[:200])) and achado and segredo else None

    def remover(self, id_):
        self.banco.gravar("DELETE FROM agentes WHERE id=?", (id_,))
        with self.estado.lock:
            for d in self.estado.disp.values():
                if d.agente_id == id_:
                    d.agente_id, d.agente_visto = "", 0.0

    def listar(self):
        with self.estado.lock:
            por_agente = {d.agente_id: d for d in self.estado.disp.values() if d.agente_id}
            agora = time.time()
            return [{"id": a["id"], "nome": a["nome"], "criado": a["criado"], "ultimo": a["ultimo"],
                     "versao": a["versao"], "dispositivo": por_agente[a["id"]].id if a["id"] in por_agente else "",
                     "online": a["id"] in por_agente and por_agente[a["id"]].com_agente(agora)}
                    for a in self.banco.ler("SELECT * FROM agentes ORDER BY nome")]

    def dispositivo(self, agente, macs, ip, fora):
        e = self.estado
        atual = next((d for d in e.disp.values() if d.agente_id == agente["id"]), None)
        if not atual:
            for mac in macs:
                d = e.por_mac(mac)
                if d and mac != e.gateway_mac and not d.agente_id:
                    atual = d
                    break
        if not atual and macs:
            livre = next((m for m in macs if m != e.gateway_mac and m not in e.disp), "")
            atual = e.pegar(livre) if livre else None
        if not atual:
            return None
        atual.agente_id = agente["id"]
        for mac in macs:
            if mac != e.gateway_mac and mac not in e.disp:
                e.apelidos_mac[mac] = atual.id
        atual.ultimo, atual.fora, atual.ip_externo = time.time(), fora, ip if fora else ""
        if not fora:
            atual.ip = ip
        return atual

    def receber(self, agente, j, ip):
        e, regras = self.estado, self.estado.regras
        macs = [m for m in (normalizar_mac(x) for x in lista(j.get("macs"), 8, str)) if m]
        sites_ativos = self.banco.cfg("registrar_sites")
        with e.lock:
            local = ip in ("127.0.0.1", "::1")
            fora = not local and not e.local(ip)
            d = self.dispositivo(agente, macs, e.meu_ip if local else ip, fora)
            if not d:
                return False
            d.agente_visto = time.time()
            d.agente_down, d.agente_up = numero(j.get("down"), MAX_TAXA), numero(j.get("up"), MAX_TAXA)
            e.somar(d, int(numero(j.get("bytes_down"), MAX_TAXA * 60)), int(numero(j.get("bytes_up"), MAX_TAXA * 60)))
            e.nomear(d, j.get("nome"), "Agente")
            d.usuarios = ", ".join(limpar_texto(u, 40) for u in lista(j.get("usuarios"), 5, str))
            if "programas" in j:
                d.programas = []
                for p in lista(j["programas"], 15, dict):
                    destinos = [limpar_texto(x, 120) for x in lista(p.get("destinos"), 8, str)] if sites_ativos else []
                    item = {"app": limpar_texto(p.get("app"), 80), "caminho": limpar_texto(p.get("caminho"), 260),
                            "conexoes": int(numero(p.get("conexoes"), 100000)), "destinos": destinos}
                    d.programas.append(item)
                    regras.programa(d, item["app"], item["caminho"], destinos)
            for site in lista(j.get("sites"), 300, str):
                e.visitou(d, site)
            for x in lista(j.get("entradas"), 50, dict):
                origem = str(x.get("remoto", ""))
                if ip_publico(origem):
                    regras.entrada(d, int(numero(x.get("porta"), 65535)), origem, limpar_texto(x.get("app")))
            if isinstance(j.get("seguranca"), dict):
                regras.computador(d, j["seguranca"])
        self.banco.gravar("UPDATE agentes SET ultimo=?, versao=? WHERE id=?",
                          (time.time(), limpar_texto(j.get("versao"), 20), agente["id"]))
        return True
