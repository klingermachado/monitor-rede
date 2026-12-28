import logging
import ssl

from cheroot import wsgi
from cheroot.errors import FatalSSLAlert
from cheroot.ssl.builtin import BuiltinSSLAdapter

CONEXOES_POR_IP = 30


class Https(BuiltinSSLAdapter):
    def wrap(self, sock):
        try:
            s = self.context.wrap_socket(sock, server_side=True, do_handshake_on_connect=False)
        except (ssl.SSLError, OSError) as e:
            raise FatalSSLAlert(*e.args) from e
        return s, {"wsgi.url_scheme": "https", "HTTPS": "on"}


class Servidor(wsgi.Server):
    def __init__(self, endereco, app, threads, certificado=None):
        super().__init__(endereco, app, numthreads=threads, server_name="monitor", timeout=10)
        self.max_request_body_size = 512 * 1024
        self.max_request_header_size = 32 * 1024
        if certificado:
            self.ssl_adapter = Https(*certificado)
            self.ssl_adapter.context.minimum_version = ssl.TLSVersion.TLSv1_2

    def process_conn(self, conn):
        if getattr(conn, "ouvida", False):
            super().process_conn(conn)
            return
        conn.ouvida = True
        abertas = sum(getattr(c, "remote_addr", None) == conn.remote_addr for _, c in self._connections._selector.connections)
        if abertas >= CONEXOES_POR_IP:
            conn.close()
        else:
            self._connections.put(conn)

    def error_log(self, msg="", level=20, traceback=False):
        logging.getLogger("monitor").debug("Servidor: %s", msg, exc_info=traceback)
