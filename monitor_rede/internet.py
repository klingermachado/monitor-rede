import collections
import errno
import socket
import threading
import time

ALVOS = (("1.1.1.1", 443), ("8.8.8.8", 443), ("9.9.9.9", 443))
FALHAS_PARA_QUEDA = 3
INTERVALO = 10
PAUSA = 60


def medir(alvo, espera=2.0):
    inicio = time.perf_counter()
    try:
        with socket.create_connection(alvo, timeout=espera):
            return (time.perf_counter() - inicio) * 1000
    except OSError as e:
        if e.errno in (errno.ECONNREFUSED, 10061):
            return (time.perf_counter() - inicio) * 1000
        return None


def roteador_responde(ip):
    return any(medir((ip, porta), 1.0) is not None for porta in (53, 80, 443)) if ip else False


class Internet:
    def __init__(self, banco, gateway, avisar=None, testar=medir, testar_roteador=roteador_responde):
        self.banco, self.gateway, self.avisar = banco, gateway, avisar
        self.testar, self.testar_roteador = testar, testar_roteador
        self.lock = threading.Lock()
        self.situacao, self.latencia = "verificando", None
        self.falhas = self.vez = 0
        self.primeira_falha = 0.0
        self.origem = ""
        self.recentes = collections.deque(maxlen=60)
        self.ultima = 0.0

    def verificar(self, agora=None):
        agora = agora or time.time()
        if self.ultima and agora - self.ultima > PAUSA:
            self.encerrar(self.ultima)
            self.falhas = 0
            self.situacao = "verificando"
        self.ultima = agora
        alvo = ALVOS[self.vez % len(ALVOS)]
        self.vez += 1
        latencia = self.testar(alvo)
        if latencia is None:
            for outro in ALVOS:
                if outro != alvo:
                    latencia_outro = self.testar(outro)
                    if latencia_outro is not None:
                        latencia = latencia_outro
                        break
        with self.lock:
            self.latencia = latencia
            self.recentes.append((agora, latencia))
            self.banco.gravar(
                "INSERT INTO qualidade VALUES(?,?,?,1) ON CONFLICT(minuto) DO UPDATE SET "
                "latencia=CASE WHEN excluded.latencia IS NULL THEN latencia WHEN latencia IS NULL THEN excluded.latencia "
                "ELSE (latencia*(testes-falhas)+excluded.latencia)/(testes-falhas+1) END, "
                "falhas=falhas+excluded.falhas, testes=testes+1",
                (int(agora // 60), latencia, int(latencia is None)))
        if latencia is None:
            self.falhas += 1
            if self.falhas == 1:
                self.primeira_falha = agora
            if self.falhas == FALHAS_PARA_QUEDA:
                self.origem = "Operadora ou modem" if self.testar_roteador(self.gateway) else "Rede local ou roteador"
                self.situacao = "fora"
        else:
            self.encerrar(agora)
            self.falhas = 0
            self.situacao = "no ar"

    def encerrar(self, fim):
        if self.situacao != "fora":
            return
        self.banco.gravar("INSERT INTO quedas(inicio, fim, origem) VALUES(?,?,?)",
                          (self.primeira_falha, fim, self.origem))
        self.situacao = "no ar"
        if self.avisar and self.banco.cfg("avisar_quedas"):
            self.avisar(f"A internet ficou fora por {duracao(fim - self.primeira_falha)}. "
                        f"Origem provável: {self.origem.lower()}.")

    def foto(self):
        with self.lock:
            medidas = [x for _, x in self.recentes if x is not None]
            return {
                "situacao": self.situacao, "latencia": self.latencia,
                "media": sum(medidas) / len(medidas) if medidas else None,
                "falhas_pct": round(100 * (1 - len(medidas) / len(self.recentes)), 1) if self.recentes else 0,
                "desde": self.primeira_falha if self.situacao == "fora" else 0, "origem": self.origem,
            }

    def rodar(self, parar):
        while not parar.is_set():
            self.verificar()
            parar.wait(3 if self.falhas else INTERVALO)


def duracao(segundos):
    segundos = int(max(0, segundos))
    if segundos < 60:
        return f"{segundos} s"
    if segundos < 3600:
        return f"{segundos // 60} min"
    return f"{segundos // 3600} h {segundos % 3600 // 60:02d} min"


def periodo(banco, dias, agora=None):
    agora = agora or time.time()
    desde = agora - dias * 86400
    quedas = banco.ler("SELECT inicio, fim, origem FROM quedas WHERE fim >= ? ORDER BY inicio DESC", (desde,))
    q = banco.ler("SELECT COUNT(*) AS minutos, SUM(testes) AS testes, SUM(falhas) AS falhas, "
                  "AVG(latencia) AS latencia FROM qualidade WHERE minuto >= ?", (int(desde // 60),))[0]
    fora = sum(x["fim"] - max(x["inicio"], desde) for x in quedas)
    medido = (q["minutos"] or 0) * 60
    return {
        "quedas": quedas, "fora": fora, "medido": medido, "latencia": q["latencia"],
        "falhas_pct": 100 * (q["falhas"] or 0) / q["testes"] if q["testes"] else 0,
        "disponibilidade": max(0.0, 100 * (1 - fora / medido)) if medido else None,
    }
