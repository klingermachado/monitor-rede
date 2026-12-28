import json
import os
import sqlite3
import threading
import time
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS config(chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dispositivos(
  id TEXT PRIMARY KEY, mac TEXT, ip TEXT, nome TEXT, origem_nome TEXT, apelido TEXT DEFAULT '',
  fabricante TEXT, tipo_manual TEXT DEFAULT '', primeiro REAL, ultimo REAL,
  confiavel INTEGER DEFAULT 0, vigiar INTEGER DEFAULT 0, agente_id TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS consumo(
  dia TEXT, dispositivo TEXT, down INTEGER DEFAULT 0, up INTEGER DEFAULT 0, PRIMARY KEY(dia, dispositivo));
CREATE TABLE IF NOT EXISTS acessos(
  ts REAL, dispositivo TEXT, endereco TEXT, site TEXT, categoria TEXT);
CREATE INDEX IF NOT EXISTS ix_acessos ON acessos(dispositivo, ts);
CREATE INDEX IF NOT EXISTS ix_acessos_ts ON acessos(ts);
CREATE TABLE IF NOT EXISTS quedas(id INTEGER PRIMARY KEY, inicio REAL, fim REAL, origem TEXT);
CREATE TABLE IF NOT EXISTS qualidade(minuto INTEGER PRIMARY KEY, latencia REAL, falhas INTEGER, testes INTEGER);
CREATE TABLE IF NOT EXISTS alertas(
  id INTEGER PRIMARY KEY AUTOINCREMENT, chave TEXT, regra TEXT, sev TEXT, dispositivo TEXT, nome TEXT,
  valor TEXT, titulo TEXT, detalhe TEXT, recomendacao TEXT, primeiro REAL, ultimo REAL,
  contagem INTEGER, status TEXT, fechado_em REAL DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_alertas ON alertas(chave, status);
CREATE TABLE IF NOT EXISTS permitidos(regra TEXT, valor TEXT, PRIMARY KEY(regra, valor));
CREATE TABLE IF NOT EXISTS agentes(
  id TEXT PRIMARY KEY, nome TEXT, segredo TEXT, criado REAL, ultimo REAL DEFAULT 0, versao TEXT DEFAULT '');
"""

PADRAO = {
    "perfil": "",
    "nome_rede": "Minha rede",
    "acesso_rede": False,
    "registrar_sites": False,
    "dias_sites": 30,
    "dias_historico": 365,
    "listas_ativas": True,
    "url_lista": "https://phishunt.io/feed.txt",
    "telegram_token": "",
    "telegram_chat": "",
    "avisar_gravidade": "alta",
    "avisar_novos": True,
    "avisar_quedas": True,
    "url_externa": "",
}


def proteger(caminho):
    if os.name == "posix":
        os.chmod(caminho, 0o700 if Path(caminho).is_dir() else 0o600)


class Banco:
    def __init__(self, caminho):
        self.lock = threading.RLock()
        if str(caminho) != ":memory:":
            Path(caminho).parent.mkdir(parents=True, exist_ok=True)
            proteger(Path(caminho).parent)
        self.con = sqlite3.connect(str(caminho), check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        if str(caminho) != ":memory:":
            proteger(caminho)
            self.con.execute("PRAGMA journal_mode=WAL")
            self.con.execute("PRAGMA synchronous=NORMAL")
        self.con.executescript(ESQUEMA)
        self.con.commit()
        self._config = dict(PADRAO)
        for r in self.con.execute("SELECT chave, valor FROM config"):
            self._config[r["chave"]] = json.loads(r["valor"])

    def ler(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.con.execute(sql, args)]

    def gravar(self, sql, args=()):
        with self.lock, self.con:
            return self.con.execute(sql, args)

    def gravar_varios(self, sql, linhas):
        with self.lock, self.con:
            self.con.executemany(sql, linhas)

    def cfg(self, chave, padrao=None):
        with self.lock:
            return self._config.get(chave, padrao)

    def definir(self, **valores):
        with self.lock, self.con:
            for chave, valor in valores.items():
                self._config[chave] = valor
                self.con.execute("INSERT OR REPLACE INTO config VALUES(?,?)", (chave, json.dumps(valor)))

    def limpar(self, agora=None):
        agora = agora or time.time()
        sites = agora - self.cfg("dias_sites") * 86400
        antigo = agora - self.cfg("dias_historico") * 86400
        dia = time.strftime("%Y-%m-%d", time.localtime(antigo))
        with self.lock, self.con:
            self.con.execute("DELETE FROM acessos WHERE ts < ?", (sites,))
            self.con.execute("DELETE FROM consumo WHERE dia < ?", (dia,))
            self.con.execute("DELETE FROM qualidade WHERE minuto < ?", (int(antigo // 60),))
            self.con.execute("DELETE FROM quedas WHERE fim < ?", (antigo,))
            self.con.execute("DELETE FROM alertas WHERE status != 'aberto' AND ultimo < ?", (antigo,))

    def fechar(self):
        with self.lock:
            self.con.close()
