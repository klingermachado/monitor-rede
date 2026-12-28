import argparse
import getpass
import ipaddress
import logging
import os
import secrets
import signal
import sys
import threading
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import __version__


def pasta_padrao():
    if sys.platform == "win32":
        comum = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "MonitorRede"
        try:
            import ctypes
            administrador = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except (AttributeError, OSError):
            administrador = False
        return comum if administrador else Path(os.environ.get("LOCALAPPDATA", Path.home())) / "MonitorRede"
    if os.geteuid() == 0:
        return Path("/var/lib/monitor-rede")
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "monitor-rede"


def redefinir_senha(pasta):
    from werkzeug.security import generate_password_hash

    from .banco import Banco
    from .web import SENHA_MINIMA
    if not (pasta / "monitor.db").exists():
        raise SystemExit(f"Nenhum monitor configurado em {pasta}.")
    senha = getpass.getpass(f"Nova senha (mínimo de {SENHA_MINIMA} caracteres): ")
    if len(senha) < SENHA_MINIMA or senha != getpass.getpass("Repita a senha: "):
        raise SystemExit("As senhas são curtas ou diferentes. Nada foi alterado.")
    banco = Banco(pasta / "monitor.db")
    banco.definir(senha=generate_password_hash(senha), versao_senha=secrets.token_hex(8))
    banco.fechar()
    print("Senha alterada. Reinicie o monitor.")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="monitor-rede", description="Mostra quem está na sua rede e se a internet está boa.")
    ap.add_argument("--placa", default="", help="nome ou IP da placa de rede (padrão: a que está em uso)")
    ap.add_argument("--rede", default="", help="faixa da rede, por exemplo 192.168.0.0/24")
    ap.add_argument("--porta", type=int, default=8080, help="porta do portal neste computador")
    ap.add_argument("--porta-rede", type=int, default=8443, help="porta do portal para os outros aparelhos")
    ap.add_argument("--dados", type=Path, help="pasta dos dados")
    ap.add_argument("--sem-captura", action="store_true", help="não lê o tráfego da placa de rede")
    ap.add_argument("--sem-navegador", action="store_true", help="não abre o navegador")
    ap.add_argument("--listar", action="store_true", help="mostra as placas de rede e sai")
    ap.add_argument("--demo", action="store_true", help="abre uma demonstração com dados fictícios")
    ap.add_argument("--redefinir-senha", action="store_true", help="troca a senha do portal")
    ap.add_argument("--versao", action="version", version=f"Monitor de Rede {__version__}")
    a = ap.parse_args(argv)

    from . import rede
    if a.listar:
        for p in rede.interfaces():
            print(f"{p['nome']}: {p['ip']} ({p['mac'] or 'sem MAC'})")
        return
    pasta = (a.dados or pasta_padrao()).resolve()
    if a.redefinir_senha:
        redefinir_senha(pasta)
        return

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%d/%m %H:%M:%S")
    logging.getLogger("scapy").setLevel(logging.ERROR)
    if a.demo:
        from .demo import criar_demo
        monitor = criar_demo(a.porta)
    else:
        try:
            info = rede.detectar(a.placa, a.rede)
        except (ipaddress.AddressValueError, ipaddress.NetmaskValueError, ValueError):
            raise SystemExit("Faixa de rede inválida. Exemplo: 192.168.0.0/24.") from None
        from .monitor import Monitor
        monitor = Monitor(pasta, info, a.porta, a.porta_rede)
        monitor.sinal_encerrar.unlink(missing_ok=True)
        arquivo = RotatingFileHandler(pasta / "monitor.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        arquivo.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logging.getLogger().addHandler(arquivo)
        monitor.iniciar_tarefas(captura=not a.sem_captura)

    endereco = f"http://127.0.0.1:{a.porta}"
    print(f"Monitor de Rede {__version__}. Portal: {endereco}\nDeixe esta janela aberta. Ctrl+C encerra.")
    if not a.sem_navegador:
        threading.Timer(1.5, webbrowser.open, (endereco,)).start()
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        monitor.servir()
    except KeyboardInterrupt:
        pass
    except OSError as e:
        raise SystemExit(f"Não foi possível abrir a porta {a.porta}: {e}. Ele já está aberto? Tente --porta 8090.") from None
