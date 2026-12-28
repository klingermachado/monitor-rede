import json
import logging
import queue
import re
import urllib.error
import urllib.request

registro = logging.getLogger("monitor")
GRAVIDADE = {"critica": 0, "alta": 1, "media": 2, "baixa": 3}
TOKEN = re.compile(r"^\d{5,20}:[A-Za-z0-9_-]{30,64}$")
CHAT = re.compile(r"^-?\d{3,20}$")


def enviar_telegram(token, chat, texto):
    if not TOKEN.match(token or "") or not CHAT.match(chat or ""):
        raise ValueError("Token ou ID da conversa em formato inválido.")
    corpo = json.dumps({"chat_id": chat, "text": texto[:3500]}).encode()
    pedido = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=corpo,
                                    headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=15) as r:  # noqa: S310
            return r.status == 200
    except urllib.error.HTTPError as e:
        motivo = {401: "o token não foi aceito", 404: "o token não foi aceito",
                  400: "conversa não encontrada; envie uma mensagem ao seu bot primeiro",
                  403: "o bot não pode escrever nessa conversa"}.get(e.code, f"erro {e.code}")
        raise ValueError(f"O Telegram recusou: {motivo}.") from None
    except OSError:
        raise ValueError("Não foi possível falar com o Telegram. Confira a internet.") from None


class Avisos:
    def __init__(self, banco, enviar=enviar_telegram):
        self.banco, self.enviar = banco, enviar
        self.fila = queue.Queue(maxsize=200)

    def ativo(self):
        return bool(self.banco.cfg("telegram_token") and self.banco.cfg("telegram_chat"))

    def mensagem(self, texto):
        if self.ativo():
            try:
                self.fila.put_nowait(f"{self.banco.cfg('nome_rede')}: {texto}")
            except queue.Full:
                registro.warning("Fila de avisos cheia; mensagem descartada.")

    def alerta(self, a):
        if a["regra"] == "novo_dispositivo":
            passa = self.banco.cfg("avisar_novos")
        else:
            passa = a["regra"] == "ausente" or GRAVIDADE[a["sev"]] <= GRAVIDADE[self.banco.cfg("avisar_gravidade")]
        if passa:
            self.mensagem(f"{a['titulo']} ({a['nome']}).")

    def rodar(self, parar):
        while not parar.is_set():
            try:
                texto = self.fila.get(timeout=1)
            except queue.Empty:
                continue
            for espera in (5, 30, 120, 0):
                try:
                    self.enviar(self.banco.cfg("telegram_token"), self.banco.cfg("telegram_chat"), texto)
                    break
                except ValueError as e:
                    registro.warning("Aviso não enviado: %s", e)
                    if not espera or parar.wait(espera):
                        break
