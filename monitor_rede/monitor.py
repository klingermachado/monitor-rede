import logging
import socket
import threading
import time
from pathlib import Path

from . import certificado, rede
from .agentes import Agentes
from .avisos import Avisos
from .banco import Banco
from .captura import rodar_captura
from .estado import Estado
from .internet import Internet
from .regras import Regras
from .servidor import Servidor
from .web import criar_app

registro = logging.getLogger("monitor")


class Monitor:
    def __init__(self, pasta, info, porta=8080, porta_rede=8443, banco=None, demo=False):
        self.pasta, self.info = Path(pasta), info
        self.porta, self.porta_rede, self.demo = porta, porta_rede, demo
        self.banco = banco or Banco(self.pasta / "monitor.db")
        self.avisos = Avisos(self.banco)
        self.estado = Estado(self.banco, info["rede"], info["gateway"], info["ip"], info["mac"])
        self.regras = self.estado.regras = Regras(self.banco, None if demo else self.avisos)
        self.internet = Internet(self.banco, info["gateway"], self.avisos.mensagem)
        self.agentes = Agentes(self.banco, self.estado)
        self.parar = threading.Event()
        self.lock_rede = threading.Lock()
        self.servidor_rede = self.servidor_local = None
        self.sinal_encerrar = self.pasta / "encerrar"
        self.erro_rede = ""
        self.app = criar_app(self)

    def endereco(self):
        return f"https://{self.info['ip']}:{self.porta_rede}" if self.banco.cfg("acesso_rede") else ""

    def config_agente(self, token):
        cert, _ = certificado.garantir(self.pasta, self.info["ip"])
        return {"servidores": [self.endereco(), f"https://{socket.gethostname()}:{self.porta_rede}"],
                "impressao": certificado.impressao(cert), "token": token,
                "externa": self.banco.cfg("url_externa")}

    def aplicar_rede(self):
        with self.lock_rede:
            ligar = self.banco.cfg("acesso_rede")
            if not ligar and self.servidor_rede:
                servidor, self.servidor_rede = self.servidor_rede, None
                threading.Thread(target=servidor.stop, daemon=True).start()
            elif ligar and not self.servidor_rede:
                self.erro_rede = ""
                try:
                    servidor = Servidor(("0.0.0.0", self.porta_rede), self.app, 16,  # noqa: S104
                                        certificado.garantir(self.pasta, self.info["ip"]))
                    servidor.prepare()
                except (OSError, ValueError) as e:
                    self.erro_rede = f"Não foi possível abrir a porta {self.porta_rede}: {e}"
                    registro.error(self.erro_rede)
                    return
                self.servidor_rede = servidor
                threading.Thread(target=servidor.serve, daemon=True, name="portal-rede").start()

    def manutencao(self):
        anterior, limpeza, salvamento = time.monotonic(), 0.0, 0.0
        while not self.parar.wait(1):
            agora = time.monotonic()
            try:
                self.estado.tique(segundos=agora - anterior)
                if self.sinal_encerrar.exists():
                    self.sinal_encerrar.unlink()
                    registro.info("Encerrando a pedido do instalador")
                    self.servidor_local.stop()
                    return
                if agora - salvamento > 10 or self.estado.tem_novidade():
                    self.estado.salvar()
                    self.regras.salvar()
                    salvamento = agora
                if agora - limpeza > 3600 or not limpeza:
                    self.banco.limpar()
                    limpeza = agora
            except Exception:
                registro.exception("Falha na manutenção")
            anterior = agora

    def iniciar_tarefas(self, captura=True):
        tarefas = [
            (self.manutencao, ()), (self.internet.rodar, (self.parar,)), (self.avisos.rodar, (self.parar,)),
            (self.regras.rodar_lista, (self.parar,)), (rede.rodar_varredura, (self.estado, self.info, self.parar)),
            (rede.rodar_nomes, (self.estado, self.parar)),
            (rede.rodar_consumo_proprio, (self.estado, self.info, self.parar)),
        ]
        if captura:
            tarefas.append((rodar_captura, (self.estado, self.info, self.parar)))
        for alvo, args in tarefas:
            threading.Thread(target=alvo, args=args, daemon=True, name=alvo.__name__).start()

    def servir(self):
        local = self.servidor_local = Servidor(("127.0.0.1", self.porta), self.app, 10)
        local.prepare()
        if not self.demo:
            self.aplicar_rede()
        try:
            local.serve()
        finally:
            local.stop()
            self.encerrar()

    def encerrar(self):
        self.parar.set()
        if self.servidor_rede:
            self.servidor_rede.stop()
        self.internet.encerrar(self.internet.ultima)
        self.estado.salvar()
        self.regras.salvar()
