import ipaddress
import os
import socket
import struct

CATEGORIAS = {
    "Vídeo": ("youtube.com", "googlevideo.com", "ytimg.com", "netflix.com", "nflxvideo.net", "primevideo.com",
              "globoplay.com", "twitch.tv", "disneyplus.com", "max.com"),
    "Rede social": ("instagram.com", "cdninstagram.com", "facebook.com", "fbcdn.net", "tiktok.com", "tiktokcdn.com",
                    "tiktokv.com", "x.com", "twitter.com", "kwai.com"),
    "Mensagens": ("whatsapp.net", "whatsapp.com", "telegram.org", "discord.com", "discord.gg"),
    "Música": ("spotify.com", "scdn.co", "deezer.com"),
    "Jogos": ("roblox.com", "rbxcdn.com", "steampowered.com", "epicgames.com", "playstation.net", "xboxlive.com",
              "garena.com"),
    "Atualizações": ("windowsupdate.com",),
    "Microsoft": ("microsoft.com", "office.com", "office365.com", "live.com", "sharepoint.com"),
    "Google": ("google.com", "gstatic.com", "googleapis.com"),
    "Apple": ("apple.com", "icloud.com"),
    "Compras": ("mercadolivre.com.br", "shopee.com.br", "amazon.com.br", "magazineluiza.com.br"),
    "Apostas": ("bet365.com", "betano.com", "sportingbet.com"),
}
POR_DOMINIO = {d: c for c, lista in CATEGORIAS.items() for d in lista}
SEGUNDO_NIVEL = {"com", "net", "org", "gov", "edu", "co", "ind", "art", "inf", "adv", "eng", "med", "app", "blog",
                 "bet", "jus", "leg", "mil", "tv", "eco", "ac", "ltd", "plc"}
IGNORAR = ("local", "arpa", "lan", "home", "internal", "localhost", "wpad", "invalid")
TIPOS = ("Computador", "Celular ou tablet", "Impressora", "Equipamento de rede", "TV ou streaming", "Câmera",
         "Casa inteligente", "Videogame", "Servidor", "Não identificado")
PISTAS = (
    ("Celular ou tablet", ("iphone", "ipad", "android", "galaxy", "redmi", "xiaomi", "motorola mobility", "oneplus",
                           "realme", "poco", "pixel", "moto g")),
    ("Impressora", ("epson", "brother", "canon", "zebra", "elgin", "bematech", "printer", "impressora", "lexmark",
                    "ricoh", "kyocera")),
    ("Câmera", ("hikvision", "dahua", "camera", "ipcam", "reolink")),
    ("TV ou streaming", ("roku", "chromecast", "smart-tv", "smarttv", "bravia", "webos", "appletv", "firetv",
                         "tcl", "hisense")),
    ("Videogame", ("playstation", "nintendo", "xbox", "sony interactive")),
    ("Casa inteligente", ("espressif", "tuya", "sonoff", "amazon technologies", "alexa", "echo", "nest")),
    ("Equipamento de rede", ("mikrotik", "ubiquiti", "tp-link", "intelbras", "cisco", "aruba", "d-link", "huawei",
                             "zte", "fiberhome", "nokia", "netgear", "mercusys")),
    ("Computador", ("desktop", "notebook", "laptop", "-pc", "dell", "lenovo", "asustek", "acer", "hewlett", "hp inc",
                    "micro-star", "giga-byte", "gigabyte", "intel", "vmware", "macbook")),
)


def normalizar_dominio(nome):
    if isinstance(nome, bytes):
        nome = nome.decode("ascii", "ignore")
    nome = str(nome).lower().strip().strip(".")
    if not 3 < len(nome) <= 253 or "." not in nome:
        return ""
    if any(not (c.isascii() and (c.isalnum() or c in "-_.")) for c in nome):
        return ""
    return "" if nome.rsplit(".", 1)[-1] in IGNORAR or eh_ip(nome) else nome


def dominio_base(nome):
    partes = nome.split(".")
    if len(partes) >= 3 and len(partes[-1]) == 2 and partes[-2] in SEGUNDO_NIVEL:
        return ".".join(partes[-3:])
    return ".".join(partes[-2:])


def categoria(site):
    return POR_DOMINIO.get(site) or ("Apostas" if site.endswith(".bet.br") else "")


def eh_ip(texto):
    try:
        ipaddress.ip_address(texto)
        return True
    except ValueError:
        return False


def ip_publico(texto):
    try:
        ip = ipaddress.ip_address(str(texto).split("%")[0])
        return ip.is_global and not ip.is_multicast
    except ValueError:
        return False


def normalizar_mac(mac):
    hexa = "".join(c for c in str(mac).lower() if c in "0123456789abcdef")
    if len(hexa) != 12 or hexa in ("0" * 12, "f" * 12) or int(hexa[:2], 16) & 1:
        return ""
    return ":".join(hexa[i:i + 2] for i in range(0, 12, 2))


def mac_aleatorio(mac):
    return bool(mac) and bool(int(mac[:2], 16) & 2)


def fabricante(mac):
    if not mac or mac_aleatorio(mac):
        return ""
    try:
        from scapy.all import conf
        nome = conf.manufdb._get_manuf(mac)
        return "" if nome.lower() == mac else nome
    except Exception:
        return ""


def limpar_texto(valor, limite=80):
    return "".join(c for c in str(valor or "") if c.isprintable()).strip()[:limite]


def adivinhar_tipo(nome, marca, mac, tem_agente=False):
    if tem_agente:
        return "Computador"
    texto = f"{nome} {marca}".lower()
    for tipo, pistas in PISTAS:
        if any(p in texto for p in pistas):
            return tipo
    return "Celular ou tablet" if mac_aleatorio(mac) else "Não identificado"


def tamanho_registro_tls(dados):
    if len(dados) < 6 or dados[0] != 0x16 or dados[5] != 0x01:
        return 0
    return 5 + int.from_bytes(dados[3:5], "big")


def extrair_sni(dados):
    try:
        if len(dados) < 44 or dados[0] != 0x16 or dados[5] != 0x01:
            return ""
        pos = 43
        pos += 1 + dados[pos]
        pos += 2 + int.from_bytes(dados[pos:pos + 2], "big")
        pos += 1 + dados[pos]
        fim = min(pos + 2 + int.from_bytes(dados[pos:pos + 2], "big"), len(dados))
        pos += 2
        while pos + 4 <= fim:
            tipo, tamanho = struct.unpack("!HH", dados[pos:pos + 4])
            pos += 4
            if tipo == 0:
                n = int.from_bytes(dados[pos + 3:pos + 5], "big")
                if pos + 5 + n > len(dados):
                    return ""
                return normalizar_dominio(dados[pos + 5:pos + 5 + n])
            pos += tamanho
    except (IndexError, struct.error):
        pass
    return ""


def nome_netbios(ip, espera=0.8):
    pergunta = (os.urandom(2) + b"\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00\x20CK" + b"A" * 30
                + b"\x00\x00\x21\x00\x01")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(espera)
        try:
            s.sendto(pergunta, (ip, 137))
            dados, origem = s.recvfrom(2048)
            if origem[0] != ip:
                return ""
            for i in range(dados[56]):
                item = dados[57 + i * 18:75 + i * 18]
                if len(item) == 18 and item[15] == 0 and not item[16] & 0x80:
                    return limpar_texto(item[:15].decode("ascii", "ignore"))
        except (OSError, IndexError):
            pass
    return ""
