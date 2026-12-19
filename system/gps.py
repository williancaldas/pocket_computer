# gps.py — app "GPS": navegacao de bicicleta com mapa offline no Mirim
#
# GPS u-blox (frases NMEA, 1 posicao por segundo), por um destes dois caminhos, escolhido sozinho:
#   I2C (DDC, endereco 0x42): modulos com SDA/SCL nos pinos (NEO-M8/M9/M10, SAM-M10Q, Qwiic...)
#     VCC -> 3V3   GND -> GND   SDA -> D5   SCL -> D4  (mesmo barramento do CardKB, PN532 e RTC)
#   UART: GY-GPS6MU2 (NEO-6M, 9600 baud), que so tem TX/RX nos pinos
#     VCC -> 3V3   GND -> GND   TX -> D6 (GPIO43), com resistor de 1 kOhm em serie   RX -> nao liga
# Comunicacao (Config do app ou aba GPS do app Web): Automatico procura 0x42 no I2C e, se nao achar, le a UART;
# I2C ou UART forcam um dos dois. Baud e pinos da UART tambem ficam no /gps.json.
# A antena ceramica precisa ver o ceu; o primeiro fix leva de 30 s a alguns minutos (LED do modulo pisca).
#
# Mapas e rotas ficam em /sd/mapas/ (mapas.py):
#   <nome>.map           ruas em metros a partir do centro (binario, ~100 KB)
#   <nome>.gra           grafo das ruas, para calcular rotas no app Web
#   <rota>_rota.json     rota de bicicleta com as curvas
#   ciclovias.cic        ciclovias do DF inteiro (ciclovias.py), por cima de qualquer mapa
# O mapa se baixa pelo proprio Mirim (menu "Baixar mapa", precisa do Wi-Fi), pela aba GPS do app Web
# ou no PC (python3 descktop/mapa_osm.py). A rota se monta na aba GPS do app Web, clicando no mapa.
# Os passeios com o GPS de verdade ficam gravados em /sd/gps/passeios/ (CSV + resumo; GPX pelo app Web).
#
# Telas: mapa a esquerda (a direcao da bike fica para cima), velocidade, distancia e media embaixo,
# proxima curva e dados do GPS a direita.
# Teclas: Esc sai   + - zoom   N norte para cima/rumo para cima   R zera a viagem
#         D marca um ponto onde voce esta e pede um nome (/sd/gps/pontos.json; aparece no mapa e no app Web)
#         C mostra ou esconde as ciclovias (azul separada, amarela pintada na rua, roxa dividida)
#         setas movem o mapa (norte para cima); Enter volta a seguir a bike (sozinho apos 20 s, com GPS)
#         Simulacao: Espaco pausa   < > (ou , .) mudam a velocidade (1x a 8x)

import math, time, struct, json, framebuf
from array import array
import tema, ui, storage, canvas, espera
import term as T
import telas as TL
from telas import T_BRANCO, T_CLARO, T_CINZA, T_LARANJA, T_AMARELO, T_VERDE, T_VERMELHO

UART_ID = 1
I2C_LOTE = 64       # bytes lidos por transacao I2C (curto, para nao segurar o teclado)
FUSO_H = -3         # hora de Brasilia (se o relogio nao disser outro)

CFG = '/gps.json'
PADRAO = {
    'modo': 'auto',       # auto: I2C 0x42 e, sem ele, UART   i2c   uart
    'i2c_end': 0x42,      # endereco DDC padrao dos modulos u-blox
    'uart_rx': 43,        # D6 do XIAO: recebe o TX do modulo
    'uart_tx': 42,        # pad MTMS (GPIO 42) atras do XIAO: o unico livre (D7 = MISO do SD, D0-D3 ocupados)
    'tx_fio': False,      # True: o pad 42 esta ligado ao RX do modulo (A-GPS e 10 Hz pela UART)
    'baud': 9600,
    'mapa': 'brasilia',   # /sd/mapas/<mapa>.map
    'rota': 'brasilia',   # /sd/mapas/<rota>_rota.json ('' = pedalar livre)
    'zoom': 2,            # zoom inicial (0 perto .. 9 longe)
    'norte': False,       # True: norte para cima; False: direcao da bike para cima
    'gravar': True,       # grava os passeios no cartao
    'raio_km': 2,         # tamanho do mapa baixado (meio lado do quadrado)
    'perfil': 'bike',     # rota: bike (ciclovias e ruas calmas) ou curta
    'agps': True,         # antes de navegar: manda hora/posicao (e AssistNow, com token) ao modulo
    'chip': 'auto',       # auto: pelas frases ($GP = NEO-6, $GN = M8/M10)  u6: NEO-6M (AID)  m8: M8/M10, BZ-251 (MGA)
    'agps_token': '',     # token AssistNow Online (portal Thingstream da u-blox); vazio = so hora e posicao
    'hotspot_ssid': '',   # rede do celular (roteador movel); tentada antes do wifi.json
    'hotspot_senha': '',
    'recalcular': True,   # saiu da rota: calcula de novo ate o destino (precisa do .gra)
    'ult_pos': None,      # [lat, lon] do ultimo fix: ajuda o A-GPS
    'hz': 1,              # posicoes por segundo (M8/M10 com fio TX ou I2C: 1, 5 ou 10)
    'bussola': True,      # usa a bussola QMC5883 (0x0D, no I2C do teclado) se existir
    'bussola_cal': None,  # [ox, oy, sx, sy]: calibracao (Configurar > Calibrar a bussola)
    'bussola_inv': False, # modulo de cabeca para baixo
    'bussola_off': 0.0,   # angulo entre a bussola e a bike (aprende sozinho andando)
    'declinacao': -22.0,  # declinacao magnetica (Brasilia ~ -22 graus)
    'ciclovias': True,    # desenha as ciclovias do DF por cima do mapa (tecla C)
    'vento': True,        # busca vento e chuva (Open-Meteo) quando ja esta com internet; vale 3 h
    'clima': None,        # o ultimo vento/chuva baixado
}
HZ = (1, 5, 10)
CHIPS = (('auto', 'automatico'), ('u6', 'u-blox 6/7 (NEO-6M)'), ('m8', 'u-blox M8/M10 (BZ-251)'))

BAUDS = (4800, 9600, 38400, 57600, 115200)
PINOS_RX = ((43, 'D6'),)   # o resto ja tem dono: D7 = MISO do SD, D0/D1 bateria, D2/D3 display
MODOS = (('auto', 'Automatico'), ('i2c', 'I2C'), ('uart', 'UART'))


def ler_cfg():
    c = dict(PADRAO)
    try:
        with open(CFG) as f:
            c.update(json.load(f))
    except (OSError, ValueError):
        pass
    if c['uart_rx'] not in [g for g, _ in PINOS_RX]:     # pinos antigos (D7 = MISO do SD!) voltam ao D6
        c['uart_rx'] = 43
    c['uart_tx'] = 42
    return c


def salvar_cfg(c):
    with open(CFG, 'w') as f:
        json.dump(c, f)


PONTOS_MAX = 300


def arq_pontos():
    return storage.MOUNT + '/gps/pontos.json'


def ler_pontos():
    """Pontos marcados: [{'nome', 'lat', 'lon', 'quando', 'mapa'}]."""
    try:
        with open(arq_pontos()) as f:
            v = json.load(f)
        return v if isinstance(v, list) else []
    except (OSError, ValueError):
        return []


def salvar_pontos(v):
    import os
    try:
        os.mkdir(storage.MOUNT + '/gps')
    except OSError:
        pass
    with open(arq_pontos(), 'w') as f:
        json.dump(v[-PONTOS_MAX:], f)


def pino_nome(n):
    for g, d in PINOS_RX:
        if g == n:
            return d
    return 'GPIO%d' % n

W, H = canvas.W, canvas.H
NOME_MAPA = ''
rgb = canvas.rgb
FUNDO = tema.tela(tema.FUNDO)
FUNDO_MAPA = tema.tela(tema.PAINEL)
GRADE = tema.tela(tema.GRADE)
LINHA = tema.tela(tema.LINHA)
TXT = tema.tela(tema.TXT)
DIM = tema.tela(tema.DIM)
CINZA = tema.tela(tema.CINZA)
VERDE = tema.tela(tema.VERDE)
VERDE_ESC = tema.tela(tema.VERDE_ESC)
BRANCO = tema.tela(tema.BRANCO)
LARANJA = tema.tela(tema.LARANJA)
VERMELHO = tema.tela(tema.VERMELHO)
# cor de cada tipo de via (0 grande, 1 media, 2 rua, 3 ciclovia)
COR_VIA = (rgb(92, 118, 116), rgb(70, 94, 94), rgb(44, 64, 66), rgb(44, 96, 118))
ORDEM = {2: 0, 3: 1, 1: 2, 0: 3}         # desenha as ruas pequenas primeiro e as grandes por cima

MX, MY, MW, MH = 7, 29, 194, 134         # area do mapa na tela
ZOOM = (2.0, 1.2, 0.7, 0.4, 0.22, 0.12, 0.06, 0.03, 0.015, 0.007)   # pixels por metro
ESCALA = (25, 50, 100, 200, 400, 500, 1000, 2000, 5000, 10000)     # barra de escala em metros para cada zoom
VEL_SIM = (1, 2, 4, 8)

c = None             # Canvas da tela inteira
mfb = None           # FrameBuffer so do mapa (recorta as linhas na moldura)


# ---------------- projecao: lat/lon <-> metros ----------------
class Proj:
    def __init__(self, lat0, lon0):
        self.lat0, self.lon0 = lat0, lon0
        self.kx = 111320.0 * math.cos(math.radians(lat0))
        self.ky = 110540.0

    def xy(self, lat, lon):
        return (lon - self.lon0) * self.kx, (lat - self.lat0) * self.ky

    def latlon(self, x, y):
        return self.lat0 + y / self.ky, self.lon0 + x / self.kx


def rumo_de(dx, dy):
    return math.degrees(math.atan2(dx, dy)) % 360


# ---------------- mapa ----------------
class Mapa:
    def __init__(self, caminho):
        with open(caminho, 'rb') as f:
            d = bytearray(f.read())
        if d[:8] != b'MIRIMAP1':
            raise ValueError('arquivo de mapa invalido')
        lat0, lon0, n = struct.unpack_from('<ddH', d, 8)
        self.proj = Proj(lat0, lon0)
        self.vias = []
        off = 26
        for _ in range(n):
            t, ln, npt, x0, y0, x1, y1 = struct.unpack_from('<BBH4h', d, off)
            off += 12
            nome = bytes(d[off:off + ln]).decode()
            off += ln
            pts = array('h', d[off:off + npt * 4])     # x0 y0 x1 y1 ... em metros
            off += npt * 4
            self.vias.append((t, x0, y0, x1, y1, nome, pts))
        self.vias.sort(key=lambda v: ORDEM.get(v[0], 0))

    def rua_perto(self, x, y, raio=25):
        """Nome da via mais proxima (ate `raio` metros)."""
        melhor, nome = raio * raio, ''
        for t, x0, y0, x1, y1, n, p in self.vias:
            if not n or x < x0 - raio or x > x1 + raio or y < y0 - raio or y > y1 + raio:
                continue
            for i in range(0, len(p) - 2, 2):
                d = dist2_seg(x, y, p[i], p[i + 1], p[i + 2], p[i + 3])[0]
                if d < melhor:
                    melhor, nome = d, n
        return nome


def dist2_seg(x, y, ax, ay, bx, by):
    """Distancia ao quadrado do ponto ao segmento AB e a fracao (0..1) da projecao."""
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    f = 0.0 if L == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / L))
    px, py = ax + dx * f - x, ay + dy * f - y
    return px * px + py * py, f


# ---------------- rota e curvas ----------------
class Rota:
    def __init__(self, dados, proj):
        self.x, self.y, self.s = array('f'), array('f'), array('f')
        s = 0.0
        for la, lo in dados['pontos']:
            x, y = proj.xy(la, lo)
            if len(self.x):
                s += math.sqrt((x - self.x[-1]) ** 2 + (y - self.y[-1]) ** 2)
            self.x.append(x); self.y.append(y); self.s.append(s)
        self.total = s
        self.fim = tuple(dados['pontos'][-1]) if dados['pontos'] else None     # destino, para recalcular
        alt, ad = dados.get('alt'), dados.get('alt_d')
        self.alt = None
        if alt and ad and len(alt) == len(ad) > 1 and ad[-1] > 0:
            k = s / ad[-1]                                           # distancias do perfil na escala da rota
            self.alt, self.alt_d = array('f', alt), array('f', [d * k for d in ad])
        self.cols = None                                             # colunas do perfil na tela (cache)
        self.ruas = dados.get('ruas', [])
        self.curvas = [(self.s[k['i']], k['dir'], k.get('rua', '')) for k in dados.get('curvas', [])]
        self.k = 0                 # segmento onde a bike esta

    def ponto(self, s):
        """Posicao e rumo a `s` metros do inicio."""
        s = max(0.0, min(self.total, s))
        k = self.k if self.s[self.k] <= s else 0
        while k < len(self.s) - 2 and self.s[k + 1] < s:
            k += 1
        seg = (self.s[k + 1] - self.s[k]) or 1e-6
        f = (s - self.s[k]) / seg
        dx, dy = self.x[k + 1] - self.x[k], self.y[k + 1] - self.y[k]
        self.k = k
        return self.x[k] + dx * f, self.y[k] + dy * f, rumo_de(dx, dy)

    def localizar(self, x, y):
        """Distancia percorrida ao longo da rota e o quanto a bike esta fora dela (metros)."""
        n = len(self.x) - 1

        def busca(a, b):
            melhor = (1e18, 0, 0.0)
            for k in range(a, b):
                d, f = dist2_seg(x, y, self.x[k], self.y[k], self.x[k + 1], self.y[k + 1])
                if d < melhor[0]:
                    melhor = (d, k, f)
            return melhor

        d, k, f = busca(max(0, self.k - 3), min(n, self.k + 30))
        if d > 60 * 60:                          # se perdeu: procura na rota toda
            d, k, f = busca(0, n)
        self.k = k
        return self.s[k] + (self.s[k + 1] - self.s[k]) * f, math.sqrt(d)

    def alt_em(self, s):
        a, d = self.alt, self.alt_d
        if s <= d[0]:
            return a[0]
        for i in range(1, len(d)):
            if d[i] >= s:
                f = (s - d[i - 1]) / ((d[i] - d[i - 1]) or 1)
                return a[i - 1] + (a[i] - a[i - 1]) * f
        return a[-1]

    def sobe(self, s, janela=500):
        """Metros de subida nos proximos `janela` metros."""
        tot, z, passo = 0.0, self.alt_em(s), 25
        x = s
        while x < min(self.total, s + janela):
            x += passo
            z2 = self.alt_em(x)
            if z2 > z:
                tot += z2 - z
            z = z2
        return tot

    def proxima(self, s):
        """(metros ate a proxima manobra, direcao, rua). No fim: 'chegada'."""
        for sc, dr, rua in self.curvas:
            if sc > s + 2:
                return sc - s, dr, rua
        return self.total - s, 'chegada', ''

    def rua(self):
        return self.ruas[min(self.k + 1, len(self.ruas) - 1)] if self.ruas else ''


# ---------------- GPS real (NMEA) ----------------
def _i2c_gps(end=0x42):
    """Barramento I2C do teclado, se houver um u-blox em `end` nele; senao None."""
    i2c = T.KB.i2c if getattr(T, 'KB', None) else None
    if i2c is None:
        return None
    T.I2C_LOCK.acquire()
    try:
        return i2c if end in i2c.scan() else None
    except OSError:
        return None
    finally:
        T.I2C_LOCK.release()


class GPS:
    def __init__(self, proj, cfg=None):
        cfg = cfg or ler_cfg()
        modo = cfg.get('modo', 'auto')
        self.end = int(cfg.get('i2c_end', 0x42))
        self.i2c = _i2c_gps(self.end) if modo in ('auto', 'i2c') else None
        self.u = None
        self.tx, self.baud, self.tx_fio = 42, 9600, False
        if self.i2c:
            self.modo, self.nome, self.desc = 'i2c', 'GPS u-blox', 'I2C 0x%02X' % self.end
        elif modo == 'i2c':
            raise OSError('nenhum GPS no I2C 0x%02X' % self.end)
        else:
            from machine import UART, Pin
            rx, tx, baud = int(cfg.get('uart_rx', 43)), int(cfg.get('uart_tx', 42)), int(cfg.get('baud', 9600))
            # o D6 e o TX do console serial do MicroPython (UART0): sem isto ele segue como saida e cala o GPS
            Pin(rx, Pin.IN, Pin.PULL_UP)
            self.u = UART(UART_ID, baudrate=baud, tx=Pin(tx), rx=Pin(rx), rxbuf=2048, txbuf=1024)
            self.tx, self.baud = tx, baud
            self.tx_fio = bool(cfg.get('tx_fio'))
            self.modo, self.nome = 'uart', 'GPS UART'
            self.desc = 'UART %s %d' % (pino_nome(rx), baud)
        self.proj = proj
        self.data = None          # (ano, mes, dia) UTC, da frase RMC
        self.hms = None           # (h, m, s) UTC
        self.buf = b''
        self.bytes = 0
        self.fix = False
        self.lat = self.lon = None
        self.x = self.y = 0.0
        self.vel = 0.0            # km/h
        self.rumo = 0.0
        self.sats = 0
        self.hdop = 99.0
        self.alt = 0.0
        self.hora = ''
        self.novo = False         # chegou posicao nova desde a ultima leitura
        self.ultimas = []         # ultimas frases (tela de diagnostico)

    def _ler_i2c(self):
        """DDC da u-blox: registradores 0xFD-0xFE = bytes esperando; 0xFF = fluxo NMEA."""
        dados = b''
        T.I2C_LOCK.acquire()
        try:
            for _ in range(8):                       # ate 8 lotes por chamada
                n = self.i2c.readfrom_mem(self.end, 0xFD, 2)
                n = (n[0] << 8) | n[1]
                if n == 0 or n == 0xFFFF:
                    break
                dados += self.i2c.readfrom_mem(self.end, 0xFF, min(n, I2C_LOTE))
                if n <= I2C_LOTE:
                    break
        except OSError:
            pass
        finally:
            T.I2C_LOCK.release()
        return dados.replace(b'\xff', b'')           # 0xFF = "sem dado" no DDC

    def atualizar(self, dt_ms=0):
        if self.i2c:
            dados = self._ler_i2c()
        else:
            n = self.u.any()
            dados = self.u.read(n) if n else None
        if dados:
            self.bytes += len(dados)
            self.buf += dados
        while b'\n' in self.buf:
            ln, self.buf = self.buf.split(b'\n', 1)
            self._frase(ln.strip())
        if len(self.buf) > 300:
            self.buf = b''

    def _frase(self, ln):
        if not ln.startswith(b'$') or b'*' not in ln:
            return
        corpo, soma = ln[1:].split(b'*', 1)
        x = 0
        for b in corpo:
            x ^= b
        try:
            if x != int(soma[:2].decode(), 16):
                return
            f = corpo.decode().split(',')
        except (ValueError, UnicodeError):
            return
        self.ultimas = (self.ultimas + [ln.decode()[:40]])[-12:]
        tipo = f[0][2:]
        try:
            if tipo == 'RMC' and len(f) > 8:
                self.hora = f[1][:2] + ':' + f[1][2:4] if len(f[1]) >= 4 else ''
                if len(f[1]) >= 6:
                    self.hms = (int(f[1][:2]), int(f[1][2:4]), int(f[1][4:6]))
                if len(f) > 9 and len(f[9]) == 6:
                    self.data = (2000 + int(f[9][4:6]), int(f[9][2:4]), int(f[9][:2]))
                self.fix = f[2] == 'A'
                if self.fix:
                    self.lat = _graus(f[3], f[4])
                    self.lon = _graus(f[5], f[6])
                    self.vel = float(f[7] or 0) * 1.852
                    if f[8] and self.vel > 3:                # parado, o rumo do GPS e ruido
                        self.rumo = float(f[8])
                    if self.proj is None:                    # sem mapa: o centro e o primeiro fix
                        self.proj = Proj(self.lat, self.lon)
                    self.x, self.y = self.proj.xy(self.lat, self.lon)
                    self.novo = True
            elif tipo == 'GGA' and len(f) > 9:
                self.sats = int(f[7] or 0)
                self.hdop = float(f[8] or 99)
                self.alt = float(f[9] or 0)
        except ValueError:
            pass

    def chip(self, cfg, espera_ms=1500):
        """'u6' (NEO-6: frases $GP...) ou 'm8' (M8/M10: frases $GN...). Le um pouco se ainda nao viu nada."""
        c = cfg.get('chip', 'auto')
        if c in ('u6', 'm8'):
            return c
        t = time.ticks_ms()
        while not self.ultimas and time.ticks_diff(time.ticks_ms(), t) < espera_ms:
            self.atualizar()
            time.sleep_ms(50)
        return 'm8' if any(f.startswith('$GN') for f in self.ultimas) else 'u6'

    def enviar(self, msgs):
        """Manda mensagens UBX ao modulo (A-GPS). Devolve quantas foram; 0 se nao ha fio TX."""
        n = 0
        if self.i2c:
            for m in msgs:
                i = 0
                while i < len(m):                         # lotes de 32 bytes; o DDC quer 2 ou mais por escrita
                    j = i + 32 if len(m) - i - 32 >= 2 else len(m)
                    T.I2C_LOCK.acquire()
                    try:
                        self.i2c.writeto(self.end, m[i:j])
                    finally:
                        T.I2C_LOCK.release()
                    i = j
                n += 1
                time.sleep_ms(3)
        elif self.u and self.tx_fio:
            for m in msgs:
                self.u.write(m)
                n += 1
                time.sleep_ms(len(m) * 10000 // self.baud + 3)    # o tempo de sair pela serial + folga
        return n

    def fechar(self):
        if self.u:
            try:
                self.u.deinit()
            except Exception:
                pass


def _graus(v, hemis):
    """'1547.4300','S' -> -15.79050"""
    p = v.index('.')
    g = float(v[:p - 2]) + float(v[p - 2:]) / 60
    return -g if hemis in ('S', 'W') else g


# ---------------- simulacao: pedala sozinho pela rota ----------------
class Simulacao:
    nome = 'PASSEIO TESTE'

    def __init__(self, rota, proj, nome=''):
        self.rota, self.proj = rota, proj
        self.rota_nome = nome
        self.s = 0.0
        self.fix = True
        self.vel = 0.0
        self.alvo = 19.0
        self.rumo = 0.0
        self.sats, self.hdop, self.alt, self.hora = 9, 0.9, 1172.0, ''
        self.bytes = 0
        self.mult = 1
        self.pausa = False
        self.novo = False
        self.x, self.y, self.rumo = rota.ponto(0)
        self.lat, self.lon = proj.latlon(self.x, self.y)

    def atualizar(self, dt_ms):
        if self.pausa:
            self.vel = 0.0
            return
        dt = dt_ms / 1000 * self.mult
        falta, dr, _ = self.rota.proxima(self.s)
        alvo = self.alvo + 3 * math.sin(self.s / 180)            # varia como numa pedalada de verdade
        if dr != 'chegada' and falta < 60:
            alvo = min(alvo, 9 + falta * 0.18)                   # freia antes da curva
        if dr == 'chegada' and falta < 1:
            alvo = 0.0
        self.vel += max(-6 * dt, min(3 * dt, alvo - self.vel))   # acelera devagar, freia mais rapido
        self.vel = max(0.0, self.vel)
        self.s = min(self.rota.total, self.s + self.vel / 3.6 * dt)
        x, y, r = self.rota.ponto(self.s)
        self.x, self.y = x, y
        d = (r - self.rumo + 540) % 360 - 180                    # gira o rumo suavemente
        self.rumo = (self.rumo + max(-120 * dt, min(120 * dt, d))) % 360
        self.novo = True
        self.lat, self.lon = self.proj.latlon(x, y)
        if self.rota.alt:
            self.alt = self.rota.alt_em(self.s)                 # altitude do perfil da rota

    def fechar(self):
        pass


# ---------------- desenho ----------------
# digitos grandes no estilo do placar (3x5 blocos)
DIG = {'0': '111101101101111', '1': '010110010010111', '2': '111001111100111', '3': '111001111001111',
       '4': '101101111001001', '5': '111100111001111', '6': '111100111101111', '7': '111001001001001',
       '8': '111101111101111', '9': '111101111001111', '-': '000000111000000', ' ': '000000000000000',
       ':': '0' * 3 + '010' + '000' + '010' + '000', '.': '000000000000010'}


def digitos(s, x, y, cor, b=4):
    for ch in s:
        m = DIG.get(ch, DIG[' '])
        larg = 1 if ch in '.:' else 3
        col0 = 1 if ch in '.:' else 0
        for i in range(15):
            if m[i] == '1':
                c.rect(x + (i % 3 - col0) * b, y + (i // 3) * b, b, b, cor, True)
        x += (larg + 1) * b
    return x


def espacado(s, x, y, cor):
    for i, ch in enumerate(s):
        c.text(ch, x + i * 12, y, cor)


def barra(x, y, w, frac, cor):
    c.hline(x, y + 1, w, LINHA)
    c.rect(x, y, max(0, int(w * min(1.0, frac))), 3, cor, True)


def seta(x, y, dr, cor):
    """Icone 30x30 da manobra."""
    if dr == 'chegada':
        c.rect(x + 9, y + 2, 2, 26, cor, True)
        for i in range(4):
            for j in range(3):
                if (i + j) % 2 == 0:
                    c.rect(x + 11 + i * 4, y + 2 + j * 4, 4, 4, cor, True)
        return
    if dr == 'retorno':
        c.rect(x + 20, y + 10, 4, 18, cor, True)
        c.rect(x + 8, y + 6, 16, 4, cor, True)
        c.rect(x + 8, y + 6, 4, 14, cor, True)
        c.poly(x, y, array('h', (3, 18, 17, 18, 10, 27)), cor, True)
        return
    if dr in ('direita', 'esquerda', 'leve direita', 'leve esquerda'):
        dirt = dr.endswith('direita')
        sx = 1 if dirt else -1
        cx = x + 15 - sx * 6
        c.rect(cx - 2, y + 14, 4, 15, cor, True)                        # haste
        if dr.startswith('leve'):
            for i in range(9):                                          # diagonal
                c.rect(cx - 2 + sx * i, y + 14 - i, 4, 4, cor, True)
            tx, ty = cx + sx * 10, y + 3
            c.poly(0, 0, array('h', (tx - sx * 2, ty, tx + sx * 3, ty + 9, tx - sx * 9, ty)), cor, True)
        else:
            c.rect(min(cx, cx + sx * 14), y + 10, 15, 4, cor, True)     # braco para o lado
            tx = cx + sx * 22
            c.poly(0, 0, array('h', (tx, y + 12, tx - sx * 8, y + 4, tx - sx * 8, y + 20)), cor, True)
        return
    c.rect(x + 13, y + 9, 4, 20, cor, True)                             # em frente
    c.poly(0, 0, array('h', (x + 15, y + 1, x + 7, y + 11, x + 23, y + 11)), cor, True)


def marcador(fb, cx, cy, ang, cor):
    """Triangulo da bike apontando para `ang` graus (0 = para cima na tela)."""
    a = math.radians(ang)
    sa, ca = math.sin(a), math.cos(a)
    pts = array('h')
    for px, py in ((0, -8), (6, 6), (0, 3), (-6, 6)):
        pts.append(int(cx + px * ca - py * sa))
        pts.append(int(cy + px * sa + py * ca))
    fb.poly(0, 0, pts, cor, True)
    fb.poly(0, 0, pts, FUNDO_MAPA, False)


def desenhar_mapa(mapa, rota, trilha, est):
    fb = mfb
    fb.fill(FUNDO_MAPA)
    for gx in range(0, MW, 16):                                         # pontinhos de grade, como no jogo
        for gy in range(8, MH, 16):
            fb.pixel(gx + 4, gy, GRADE)
    s = ZOOM[est['zoom']]
    centro = est.get('centro')                                          # "ver a rota": quadro fixo na rota toda
    px, py = centro or (est['x'], est['y'])
    giro = 0.0 if est['norte'] or centro else est['rumo']
    a = math.radians(giro)
    k1, k2 = math.cos(a) * s, math.sin(a) * s
    cx = MW // 2
    cy = MH // 2 if est['norte'] or centro else MH * 2 // 3
    r = (MW + MH) / s                                                   # raio visivel em metros (folgado)
    x0, x1, y0, y1 = px - r, px + r, py - r, py + r

    def tela(x, y):
        dx, dy = x - px, y - py
        return int(cx + dx * k1 - dy * k2), int(cy - dx * k2 - dy * k1)

    if mapa:
        for t, a0, b0, a1, b1, nome, p in mapa.vias:
            if a1 < x0 or a0 > x1 or b1 < y0 or b0 > y1 or (t > 1 and s < 0.02):     # bem de longe, so as vias maiores
                continue
            cor = COR_VIA[t]
            grossa = t < 2 and s >= 0.2
            dx, dy = p[0] - px, p[1] - py
            ax, ay = int(cx + dx * k1 - dy * k2), int(cy - dx * k2 - dy * k1)
            for i in range(2, len(p), 2):
                dx, dy = p[i] - px, p[i + 1] - py
                bx, by = int(cx + dx * k1 - dy * k2), int(cy - dx * k2 - dy * k1)
                fb.line(ax, ay, bx, by, cor)
                if grossa:
                    fb.line(ax + 1, ay, bx + 1, by, cor)
                    fb.line(ax, ay + 1, bx, by + 1, cor)
                ax, ay = bx, by
    if est.get('cic'):
        est['cic'].desenhar(fb, est.get('proj'), px, py, k1, k2, cx, cy, r)
    if rota:
        feito = est.get('s', 0.0)
        n = len(rota.x)
        ax, ay = tela(rota.x[0], rota.y[0])
        for i in range(1, n):
            bx, by = tela(rota.x[i], rota.y[i])
            if not ((ax < -40 and bx < -40) or (ax > MW + 40 and bx > MW + 40) or
                    (ay < -40 and by < -40) or (ay > MH + 40 and by > MH + 40)):
                cor = VERDE_ESC if rota.s[i] <= feito else VERDE
                for ox, oy in ((0, 0), (1, 0), (0, 1), (1, 1)):
                    fb.line(ax + ox, ay + oy, bx + ox, by + oy, cor)
            ax, ay = bx, by
        fx, fy = tela(rota.x[-1], rota.y[-1])                           # chegada
        fb.ellipse(fx, fy, 4, 4, LARANJA, True)
        fb.ellipse(fx, fy, 1, 1, FUNDO_MAPA, True)
    for nome, lat, lon in est.get('pontos', ()):                         # pontos marcados (tecla D)
        pj = est.get('proj')
        if pj is None:
            break
        qx, qy = tela(*pj.xy(lat, lon))
        if -10 < qx < MW + 10 and -10 < qy < MH + 10:
            for d in range(4):
                fb.hline(qx - d, qy - 3 + d, 2 * d + 1, LARANJA)
                fb.hline(qx - d, qy + 3 - d, 2 * d + 1, LARANJA)
            if s >= 0.4 and nome:
                fb.text(nome[:8], qx + 6, qy - 3, LARANJA)
    if len(trilha) > 3:                                                 # caminho feito de verdade
        ax, ay = tela(trilha[0], trilha[1])
        for i in range(2, len(trilha), 2):
            bx, by = tela(trilha[i], trilha[i + 1])
            fb.line(ax, ay, bx, by, BRANCO if not rota else VERDE_ESC)
            ax, ay = bx, by
    if est['fix']:
        if centro:
            marcador(fb, *tela(est['x'], est['y']), est['rumo'] - giro, BRANCO)
        else:
            marcador(fb, cx, cy, est['rumo'] - giro, BRANCO)
    # norte e escala
    if not est['norte']:
        a = math.radians(-giro)
        nx, ny = int(MW - 12 + 7 * math.sin(a)), int(12 - 7 * math.cos(a))
        fb.line(MW - 12, 12, nx, ny, LARANJA)
        fb.text('N', nx - 3, ny - 4, LARANJA)
    else:
        fb.text('N', MW - 14, 4, LARANJA)
    m = ESCALA[est['zoom']]
    lw = int(m * s)
    fb.hline(MW - 6 - lw, MH - 6, lw, DIM)
    fb.vline(MW - 6 - lw, MH - 9, 4, DIM); fb.vline(MW - 7, MH - 9, 4, DIM)
    rot = '%dm' % m if m < 1000 else '%dkm' % (m // 1000)
    fb.text(rot, MW - 6 - len(rot) * 8, MH - 18, DIM)
    rua = est.get('rua', '')
    if rua:
        rua = rua[:(MW - 16) // 8 - 7]
        fb.rect(3, MH - 14, len(rua) * 8 + 4, 11, FUNDO_MAPA, True)
        fb.text(rua, 5, MH - 12, TXT)
    c.blit(mfb, MX, MY)


def perfil_rota(rota, s, x0=8, y0=200, w=150, h=18):
    """Mini perfil de altitude: verde o que ja foi, cinza o que falta, branco onde a bike esta."""
    if rota.cols is None:
        zs = [rota.alt_em(rota.total * i / (w - 1)) for i in range(w)]
        zmin, zmax = min(zs), max(zs)
        rng = max(zmax - zmin, 15.0)                             # rota plana nao vira montanha
        rota.cols = bytes(2 + int((z - zmin) / rng * (h - 3)) for z in zs)
    agora = int(s / (rota.total or 1) * (w - 1))
    for i in range(w):
        hh = rota.cols[i]
        c.vline(x0 + i, y0 + h - hh, hh, VERDE_ESC if i < agora else CINZA)
    c.vline(x0 + agora, y0, h, BRANCO)


def fmt_dist(m):
    if m >= 1000:
        return '%.1f km' % (m / 1000)
    return '%d m' % (int(m) // 10 * 10 if m > 50 else int(m))


def desenhar(fonte, mapa, rota, trilha, est):
    c.fill(FUNDO)
    # topo
    c.text(ui.MARCA, 6, 4, DIM)
    c.text('ROTAS', 6 + len(ui.MARCA) * 8, 4, BRANCO)
    if isinstance(fonte, Simulacao):
        dir_ = 'PAUSA' if fonte.pausa else 'SIMULACAO  %dx' % fonte.mult
        corr = LARANJA if fonte.pausa else VERDE
    elif fonte.fix:
        dir_, corr = ('REC ' if est.get('rec') else '') + 'GPS . %d SAT' % fonte.sats, VERDE
    else:
        dir_, corr = 'BUSCANDO SAT', LARANJA
    c.text(dir_, W - 6 - len(dir_) * 8, 4, corr)
    c.hline(4, 14, W - 8, LINHA)

    # mapa
    espacado('MAPA', 8, 18, TXT)
    c.text((NOME_MAPA or 'sem mapa').upper()[:10], 118, 18, DIM)
    c.rect(MX - 1, MY - 1, MW + 2, MH + 2, LINHA)
    desenhar_mapa(mapa, rota, trilha, est)
    if not fonte.fix:
        msg = 'aguardando satelites'
        c.rect(MX + 10, MY + MH // 2 - 8, MW - 20, 16, FUNDO, True)
        c.text(msg, MX + (MW - len(msg) * 8) // 2, MY + MH // 2 - 4, LARANJA)

    # placar embaixo do mapa
    y = 168
    c.text('KM/H', 8, y, DIM); c.text('KM', 78, y, DIM); c.text('MEDIA', 140, y, DIM)
    v = fonte.vel if fonte.fix else 0
    digitos('%2d' % min(99, int(v + 0.5)), 8, y + 11, VERDE)
    digitos('%.1f' % min(99.9, est['dist'] / 1000) if est['dist'] < 9950 else '%d' % (est['dist'] // 1000),
            78, y + 11, BRANCO)
    digitos('%2d' % min(99, int(est['media'] + 0.5)), 140, y + 11, CINZA)
    if rota and rota.alt:                                        # perfil de subidas da rota
        frac = est.get('s', 0) / (rota.total or 1)
        perfil_rota(rota, est.get('s', 0))
        sob = rota.sobe(est.get('s', 0))
        c.text('+%dm' % sob, 164, 206, LARANJA if sob >= 20 else DIM)
    elif rota:
        frac = est.get('s', 0) / (rota.total or 1)
        barra(8, 208, 150, frac, VERDE)
        c.text('%d%%' % int(frac * 100), 166, 206, DIM)
    else:
        c.text(('para ' + est['destino'])[:18] if est.get('destino') else 'sem rota', 8, 206, DIM)

    # painel da direita
    px = 212
    c.text(fonte.nome, px, 18, VERDE)
    c.text((fonte.desc if not isinstance(fonte, Simulacao) else 'rota ' + fonte.rota_nome)[:13], px, 27, DIM)
    c.text('PROXIMA', px, 42, TXT)
    c.text('CURVA', px + 64, 42, DIM)
    if rota and fonte.fix:
        falta, dr, rua_c = rota.proxima(est.get('s', 0.0))
        if est.get('fora', 0) > 40:
            c.text('FORA DA ROTA', px, 56, VERMELHO)
            c.text('%d m da linha' % est['fora'], px, 68, DIM)
        else:
            cor = LARANJA if falta < 50 and dr != 'chegada' else VERDE
            seta(px, 54, dr, cor)
            dd = '%d' % (int(falta) // 10 * 10 if falta > 50 else int(falta))
            if falta >= 1000:
                dd = '%.1f' % (falta / 1000)
            fim = digitos(dd, px + 36, 60, BRANCO, 3)
            c.text('km' if falta >= 1000 else 'm', fim + 2, 70, DIM)
            c.text(dr.upper()[:13], px, 88, cor)                # a seta ja mostra o lado: o texto cabe inteiro
            c.text((rua_c or ' ')[:13], px, 98, TXT)
    elif est.get('destino'):
        c.text('DESTINO', px, 56, LARANJA)
        c.text(est['destino'][:13], px, 68, TXT)
        c.text('calculando...' if fonte.fix else 'esperando GPS', px, 82, DIM)
    else:
        c.text('sem rota' if fonte.fix else '--', px, 60, DIM)

    y = 114
    c.text('RUMO', px, y, TXT)
    pontos = ('N', 'NE', 'L', 'SE', 'S', 'SO', 'O', 'NO')
    c.text('%s %03d' % (pontos[int((fonte.rumo + 22.5) // 45) % 8], int(fonte.rumo)), px + 48, y, VERDE)
    y += 14
    cl = est.get('clima')
    if cl:                                                       # vento em relacao a bike
        lado, v = est['vrel'](cl, est['rumo'])
        c.text('VENTO', px, y, TXT)
        c.text('km/h', W - 6 - 32, y, DIM)
        cor = LARANJA if lado == 'contra' and v >= 8 else VERDE if lado == 'favor' else TXT
        c.text('%s %d' % ({'contra': 'contra', 'favor': 'a favor', 'lado': 'de lado'}[lado], v), px, y + 11, cor)
    else:
        c.text('SINAL', px, y, TXT)
        q = 0.0 if not fonte.fix else max(0.05, min(1.0, (5 - fonte.hdop) / 4))
        c.text('%.2f' % q, px + 70, y + 10, LARANJA if q < 0.5 else VERDE)
        barra(px, y + 11, 64, q, LARANJA if q < 0.5 else VERDE)
    y += 24
    t = est['tempo'] // 1000
    linhas = (('TEMPO', '%d:%02d:%02d' % (t // 3600, t // 60 % 60, t % 60)),
              ('MAX KM/H', '%.1f' % est['max']),
              ('ALT', '%dm' % fonte.alt),
              ('SAT', '%d' % fonte.sats),
              ('CHUVA', '%dmin' % cl['chuva_min']) if cl and cl.get('chuva_min') is not None else ('HDOP', '%.1f' % fonte.hdop))
    for rot, val in linhas:
        c.text(rot, px, y, DIM)
        c.text(val, W - 6 - len(val) * 8, y, TXT)
        y += 10
    bat = ui.bateria_pct()
    c.text('Bateria', px, y + 4, DIM)
    c.text('%s' % ('%d%%' % bat if bat is not None else '--'), W - 6 - 32, y + 4, LARANJA)

    # rodape
    av = est.get('aviso')
    if av and time.ticks_diff(av[1], time.ticks_ms()) > 0:
        c.rect(MX + 6, MY + 4, MW - 12, 13, FUNDO, True)
        c.rect(MX + 6, MY + 4, MW - 12, 13, LARANJA)
        c.text(av[0][:(MW - 20) // 8], MX + 10, MY + 7, LARANJA)
    c.hline(4, 224, W - 8, LINHA)
    if est.get('centro'):
        rod = 'setas movem +/- zoom Enter volta'
    elif isinstance(fonte, Simulacao):
        rod = 'ESC +/- C ciclo ESP pausa <>vel'
    else:
        rod = 'ESC +/- N mapa C ciclo D ponto'
    c.text(rod, 6, 229, DIM)
    tm = time.localtime()
    c.text('%02d:%02d' % (tm[3], tm[4]), W - 46, 229, DIM)
    c.show()


# ---------------- arquivos ----------------
def pasta():
    """Pasta dos mapas: /sd/mapas com o cartao, senao /mapas na flash."""
    import os
    for p in ((storage.MOUNT + '/mapas') if storage.mounted() else None, '/mapas'):
        if p:
            try:
                os.stat(p)
                return p
            except OSError:
                pass
    return (storage.MOUNT + '/mapas') if storage.mounted() else None


ERRO_ROTA = ''


def carregar(cfg):
    """(mapa, rota) da configuracao; qualquer um pode ser None. Se a rota nao abrir, o motivo fica em ERRO_ROTA."""
    global ERRO_ROTA
    ERRO_ROTA = ''
    p = pasta()
    if not p or not cfg.get('mapa'):
        return None, None
    try:
        mapa = Mapa(p + '/' + cfg['mapa'] + '.map')
    except OSError:
        return None, None
    rota = None
    if cfg.get('rota'):
        try:
            with open(p + '/' + cfg['rota'] + '_rota.json') as f:
                dados = json.load(f)
            rota = Rota(dados, mapa.proj)
            if len(rota.x) < 2:
                rota, ERRO_ROTA = None, 'a rota nao tem pontos'
        except OSError:
            ERRO_ROTA = 'arquivo %s_rota.json nao encontrado' % cfg['rota']
        except (ValueError, KeyError, IndexError, TypeError) as e:
            ERRO_ROTA = 'arquivo da rota com erro: %s' % e
    return mapa, rota


# ---------------- passeios gravados ----------------
class Gravador:
    """Grava o passeio em /sd/gps/passeios/AAAAMMDD_HHMMSS.csv (um ponto a cada 3 s andando)
    e, ao sair, o resumo em .json. O app Web mostra no mapa e exporta em GPX."""
    PASTA = '/gps/passeios'

    def __init__(self):
        self.nome = None
        self.t = 0
        self.ult = None
        self.n = 0
        self.ok = storage.mounted()
        self.erro = ''
        self.inicio = ''

    def _local(self, fonte):
        """(ano, mes, dia, h, m, s) na hora local: do relogio, se confiavel, senao do GPS."""
        try:
            import relogio
            if relogio.confiavel():
                return time.localtime()[:6]
            fuso = relogio.fuso()
        except Exception:
            fuso = FUSO_H
        if fonte.data and fonte.hms:
            a, m, d = fonte.data
            h, mi, s = fonte.hms
            dia = _dias(a, m, d)
            seg = h * 3600 + mi * 60 + s + int(fuso * 3600)
            dia += seg // 86400
            seg %= 86400
            a, m, d = _civil(dia)
            return a, m, d, seg // 3600, seg // 60 % 60, seg % 60
        return time.localtime()[:6]

    def ponto(self, fonte, est):
        if not self.ok or not fonte.fix or fonte.lat is None:
            return
        t = time.ticks_ms()
        if self.ult is not None and time.ticks_diff(t, self.t) < 3000:
            return
        if self.ult is not None and fonte.vel < 2 and time.ticks_diff(t, self.t) < 30000:
            return                                         # parado: um ponto a cada 30 s
        self.t = t
        lt = self._local(fonte)
        try:
            if self.nome is None:
                import os
                base = storage.MOUNT + '/gps'
                for d in (base, base + '/passeios'):
                    try:
                        os.mkdir(d)
                    except OSError:
                        pass
                self.nome = storage.MOUNT + self.PASTA + '/%04d%02d%02d_%02d%02d%02d' % lt
                self.inicio = '%04d-%02d-%02d %02d:%02d:%02d' % lt
                with open(self.nome + '.csv', 'w') as f:
                    f.write('hora,lat,lon,kmh,alt\n')
            with open(self.nome + '.csv', 'a') as f:
                f.write('%02d:%02d:%02d,%.6f,%.6f,%.1f,%d\n' % (lt[3], lt[4], lt[5], fonte.lat, fonte.lon,
                                                               fonte.vel, int(fonte.alt)))
            self.ult = (fonte.lat, fonte.lon)
            self.n += 1
            est['rec'] = True
        except OSError as e:
            self.ok = False
            self.erro = str(e)
            est['rec'] = False

    def fechar(self, est, cfg):
        if not self.nome or self.n < 2:
            if self.nome:
                try:
                    import os
                    os.remove(self.nome + '.csv')
                except OSError:
                    pass
            return None
        r = {'inicio': self.inicio, 'pontos': self.n, 'metros': int(est['dist']),
             'tempo_s': est['tempo'] // 1000, 'mov_s': est['mov'] // 1000,
             'media': round(est['media'], 1), 'max': round(est['max'], 1),
             'mapa': cfg.get('mapa', ''), 'rota': cfg.get('rota', '')}
        if est.get('desempenho'):
            r['desempenho'] = est['desempenho']
        try:
            with open(self.nome + '.json', 'w') as f:
                json.dump(r, f)
        except OSError:
            pass
        return self.nome


def _dias(a, m, d):
    """Dias desde 1970-01-01 (algoritmo days_from_civil)."""
    a -= m <= 2
    era = (a if a >= 0 else a - 399) // 400
    ae = a - era * 400
    dd = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    de = ae * 365 + ae // 4 - ae // 100 + dd
    return era * 146097 + de - 719468


def _civil(z):
    z += 719468
    era = (z if z >= 0 else z - 146096) // 146097
    de = z - era * 146097
    ae = (de - de // 1460 + de // 36524 - de // 146096) // 365
    a = ae + era * 400
    dd = de - (365 * ae + ae // 4 - ae // 100)
    mp = (5 * dd + 2) // 153
    d = dd - (153 * mp + 2) // 5 + 1
    m = mp + (3 if mp < 10 else -9)
    return a + (m <= 2), m, d


# ---------------- laco principal ----------------
def abrir_ciclovias():
    """As ciclovias do DF, ou None se faltar o arquivo, o modulo ou memoria: o mapa abre do mesmo jeito."""
    try:
        import ciclovias
        return ciclovias.abrir()
    except (ImportError, MemoryError, ValueError):
        return None


def alternar_ciclovias(est, cfg):
    if est.get('cic'):
        est['cic'], msg = None, 'ciclovias escondidas'
    else:
        est['cic'] = abrir_ciclovias()
        msg = 'ciclovias no mapa' if est['cic'] else 'falta ciclovias.cic'
    est['aviso'] = (msg, time.ticks_add(time.ticks_ms(), 2500))
    cfg['ciclovias'] = bool(est['cic'])
    c2 = ler_cfg()                                     # cfg pode ter mapa e zoom so desta vez: grava so a escolha
    c2['ciclovias'] = cfg['ciclovias']
    try:
        salvar_cfg(c2)
    except OSError:
        pass


def navegar(fonte, mapa, rota, cfg=None, gravar=False, destino=None):
    """destino: (nome, lat, lon) para ir sem rota pronta: a rota sai do .gra no primeiro fix.
    Com GPS de verdade e o .gra do mapa, sair da rota faz calcular de novo ate o fim dela."""
    global c, mfb
    cfg = cfg or ler_cfg()
    real = not isinstance(fonte, Simulacao)
    alvo = None
    if destino:
        alvo = (destino[1], destino[2])
    elif rota and real and cfg.get('recalcular', True):
        alvo = rota.fim
    grafo = [None]                                   # carregado so quando precisar
    t_calc = None
    import gps_online as O
    clima = O.clima_valido(cfg)
    bus = None
    if real:
        try:
            import bussola
            bus = bussola.abrir(cfg)
        except ImportError:
            pass
    c = canvas.Canvas()
    mfb = framebuf.FrameBuffer(bytearray(MW * MH * 2), MW, MH, framebuf.RGB565)
    est = {'x': fonte.x, 'y': fonte.y, 'rumo': fonte.rumo, 'zoom': max(0, min(len(ZOOM) - 1, int(cfg.get('zoom', 2)))),
           'norte': bool(cfg.get('norte')), 'fix': fonte.fix,
           'dist': 0.0, 'media': 0.0, 'max': 0.0, 'tempo': 0, 'mov': 0, 's': 0.0, 'fora': 0, 'rua': '', 'rec': False,
           'centro': cfg.get('_centro'), 'fora_t': 0, 'destino': destino[0] if destino else '',
           'clima': clima, 'vrel': O.vento_relativo}
    if clima and clima.get('chuva_min') is not None:
        est['aviso'] = ('chuva em ~%d min' % clima['chuva_min'], time.ticks_add(time.ticks_ms(), 6000))
    trilha = array('f')
    est['pontos'] = [(p.get('nome', ''), p['lat'], p['lon']) for p in ler_pontos() if 'lat' in p]
    est['proj'] = mapa.proj if mapa else getattr(fonte, 'proj', None)
    if cfg.get('ciclovias', True):
        espera.abrir('Rotas', 'Abrindo as ciclovias', atraso=250)
        est['cic'] = abrir_ciclovias()
    grav = Gravador() if gravar else None
    crono = orig = None
    best, best_total = [], None
    if grav and rota and real and cfg.get('rota'):                  # cronometro por trechos da rota
        import mapas as M
        orig = rota
        crono = M.Cronometro(rota.total)
        try:
            best, best_total = M.melhores(M.historico(storage.MOUNT + Gravador.PASTA, cfg['rota']), crono.n)
        except Exception:
            best, best_total = [None] * crono.n, None
        est['crono'] = crono
    ant = None
    t0 = time.ticks_ms()
    t_rua = 0
    try:
        while True:
            k = ui.getkey() if ui.key_available() else None
            if k == 'esc':
                return
            if k in ('+', '='):
                est['zoom'] = max(0, est['zoom'] - 1)
            elif k in ('-', '_'):
                est['zoom'] = min(len(ZOOM) - 1, est['zoom'] + 1)
            elif k in ('n', 'N'):
                est['norte'] = not est['norte']
            elif k in ('r', 'R'):
                est.update(dist=0.0, media=0.0, max=0.0, tempo=0, mov=0)
                trilha = array('f')
            elif k in ('c', 'C'):
                alternar_ciclovias(est, cfg)
                t0 = time.ticks_ms()
            elif k in ('d', 'D'):
                marcar(fonte, est, cfg)
                t0 = time.ticks_ms()                  # o tempo no campo de texto nao vira um salto da simulacao
            elif k in ('up', 'down', 'left', 'right'):        # passear pelo mapa
                passo = (MW / 4) / ZOOM[est['zoom']]          # um quarto da tela, em metros
                cx, cy = est['centro'] or (est['x'], est['y'])
                dx, dy = {'up': (0, 1), 'down': (0, -1), 'left': (-1, 0), 'right': (1, 0)}[k]
                est['centro'] = (cx + dx * passo, cy + dy * passo)
                est['t_pan'] = time.ticks_ms()
            elif k == 'enter':
                est['centro'] = None                          # volta a seguir a bike
            elif isinstance(fonte, Simulacao):
                if k == ' ':
                    fonte.pausa = not fonte.pausa
                    est['centro'] = None              # andou: o mapa volta a seguir a bike
                elif k in ('>', '.'):
                    fonte.mult = VEL_SIM[min(len(VEL_SIM) - 1, VEL_SIM.index(fonte.mult) + 1)]
                elif k in ('<', ','):
                    fonte.mult = VEL_SIM[max(0, VEL_SIM.index(fonte.mult) - 1)]
            if real and est['centro'] and est.get('t_pan') is not None and \
                    time.ticks_diff(time.ticks_ms(), est['t_pan']) > 20000:
                est['centro'] = None                          # andando: depois de 20 s o mapa volta para a bike
                est['t_pan'] = None

            t = time.ticks_ms()
            dt = time.ticks_diff(t, t0)
            t0 = t
            fonte.atualizar(dt)
            if est['proj'] is None:
                est['proj'] = getattr(fonte, 'proj', None)      # sem mapa: nasce no primeiro fix
            est['fix'] = fonte.fix
            if fonte.fix:
                est['x'], est['y'], est['rumo'] = fonte.x, fonte.y, fonte.rumo
            if bus:                                                  # bussola: rumo parado / devagar
                rb = bus.ler()
                if fonte.fix and fonte.novo and fonte.vel > 12:
                    bus.aprender(fonte.rumo)
                if rb is not None and (not fonte.fix or fonte.vel < 6):
                    est['rumo'] = rb
            novo_fix = fonte.fix and fonte.novo
            if novo_fix:
                fonte.novo = False
                if ant is not None:
                    d = math.sqrt((fonte.x - ant[0]) ** 2 + (fonte.y - ant[1]) ** 2)
                    if fonte.vel > 2 and d < 150:                  # ignora pulos e o tremor parado
                        est['dist'] += d
                ant = (fonte.x, fonte.y)
                est['max'] = max(est['max'], fonte.vel)
                if not rota or est.get('fora', 0) > 40 or not isinstance(fonte, Simulacao):
                    if len(trilha) < 4000:
                        trilha.append(fonte.x); trilha.append(fonte.y)
                if grav:
                    grav.ponto(fonte, est)
            mult = getattr(fonte, 'mult', 1)
            if fonte.fix and not getattr(fonte, 'pausa', False):
                est['tempo'] += dt * mult
                if fonte.vel > 2:
                    est['mov'] += dt * mult
            if est['mov'] > 0:
                est['media'] = est['dist'] / 1000 / (est['mov'] / 3_600_000)
            if rota and fonte.fix:
                if isinstance(fonte, Simulacao):
                    est['s'], est['fora'] = fonte.s, 0
                else:
                    s, fora = rota.localizar(fonte.x, fonte.y)
                    est['s'], est['fora'] = s, int(fora)
            if crono and novo_fix:
                if rota is orig:
                    sm, fm = est['s'], est['fora']
                else:                                                # recalculou: mede na rota original
                    sm, fm = orig.localizar(fonte.x, fonte.y)
                i = crono.passo(sm, est['tempo'] / 1000, fm, fonte.vel)
                if i is not None:
                    tt = crono.tempo(i)
                    msg = 'trecho %d: %s' % (i + 1, fmt_t(tt))
                    if i < len(best) and best[i]:
                        d = tt - best[i]
                        msg += ' %s%ds' % ('+' if d >= 0 else '-', abs(int(d)))
                    est['aviso'] = (msg, time.ticks_add(time.ticks_ms(), 4000))
            if alvo and mapa and real and fonte.fix:                 # rota ate o destino / recalculo
                longe = rota is None or est['fora'] > 40
                est['fora_t'] = est['fora_t'] + dt if longe else 0
                pronto = t_calc is None or time.ticks_diff(t, t_calc) > 15000
                if longe and pronto and (rota is None or est['fora_t'] > 6000):
                    t_calc = t
                    nova, msg = calcular(grafo, fonte, alvo, mapa, cfg)
                    if nova:
                        rota = nova
                        est['fora'], est['fora_t'], est['s'] = 0, 0, 0.0
                    est['aviso'] = (msg, time.ticks_add(time.ticks_ms(), 3500))
                    t0 = time.ticks_ms()
            if time.ticks_diff(t, t_rua) > 1500 and fonte.fix:      # nome da rua, 1 vez a cada 1,5 s
                t_rua = t
                est['rua'] = (rota.rua() if rota and est['fora'] < 30 else '') or \
                             (mapa.rua_perto(fonte.x, fonte.y) if mapa else '')
            desenhar(fonte, mapa, rota, trilha, est)
            if not isinstance(fonte, Simulacao):
                time.sleep_ms(60)
    finally:
        fonte.fechar()
        c = None
        mfb = None
        grafo[0] = None
        if real and ((fonte.fix and fonte.lat is not None) or (bus and bus.aprendeu > 30)):
            cfg2 = ler_cfg()
            if fonte.fix and fonte.lat is not None:                  # o A-GPS da proxima vez parte daqui
                cfg2['ult_pos'] = [round(fonte.lat, 5), round(fonte.lon, 5)]
            if bus and bus.aprendeu > 30:                            # angulo da bussola aprendido andando
                cfg2['bussola_off'] = round(bus.off, 1)
            try:
                salvar_cfg(cfg2)
            except OSError:
                pass
        ui.flush_keys()
        if grav:
            dp = None
            if crono:
                dp = crono.resultado(ruas_trechos(orig, crono.n, crono.L))
                est['desempenho'] = dp if dp.get('feitos') else None
            nome = grav.fechar(est, cfg)
            if nome and dp and dp.get('feitos'):
                resultado_rota(cfg.get('rota', ''), dp, best_total)
            elif nome:
                TL.aviso('Passeio gravado', [('%.2f km em %d min' % (est['dist'] / 1000, est['tempo'] // 60000),
                                              T_AMARELO),
                                             ('media %.1f km/h   max %.1f km/h' % (est['media'], est['max']),
                                              T_BRANCO), '',
                                             ('arquivo', T_CINZA), (nome[len(storage.MOUNT):] + '.csv', T_CLARO),
                                             '', 'Veja no app Web, aba GPS.'])
            elif grav.erro:
                TL.erro('GPS', 'Nao gravou o passeio', grav.erro)


def fmt_t(seg):
    seg = int(seg + 0.5)
    return '%d:%02d:%02d' % (seg // 3600, seg // 60 % 60, seg % 60) if seg >= 3600 else '%d:%02d' % (seg // 60, seg % 60)


def ruas_trechos(rota, n, L):
    """Nome da rua no meio de cada trecho."""
    import mapas as M
    out, k = [], 0
    for i in range(n):
        meio = (i + 0.5) * L
        while k < len(rota.s) - 1 and rota.s[k + 1] < meio:
            k += 1
        out.append(M.rua_perto(rota.ruas, k + 1))
    return out


def resultado_rota(nome, dp, best_total):
    """Tela do fim de um passeio cronometrado."""
    def tr(i):
        rua = dp['ruas'][i] if i < len(dp.get('ruas', [])) and dp['ruas'][i] else ''
        return 'trecho %d  %.1f km/h  %s' % (i + 1, dp['kmh'][i], rua)
    ls = []
    if dp.get('completo'):
        ls.append(('Tempo %s   media %.1f km/h' % (fmt_t(dp['tempo_s']), dp['media']), T_AMARELO))
        if best_total is None:
            ls.append(('Primeira volta completa nesta rota!', T_VERDE))
        elif dp['tempo_s'] < best_total:
            ls.append(('RECORDE! %d s melhor que %s' % (int(best_total - dp['tempo_s']), fmt_t(best_total)), T_VERDE))
        else:
            ls.append(('recorde %s  (+%d s)' % (fmt_t(best_total), int(dp['tempo_s'] - best_total)), T_LARANJA))
    else:
        ls.append(('Rota incompleta: %d de %d trechos' % (dp['feitos'], dp['n']), T_LARANJA))
    if 'rapido' in dp:
        ls += ['', ('Mais rapido', T_VERDE), (tr(dp['rapido']), T_BRANCO),
               ('Mais lento', T_LARANJA), (tr(dp['lento']), T_BRANCO)]
    ls += ['', ('Compare na aba GPS do app Web.', T_CINZA)]
    TL.aviso('Rota ' + nome[:20], ls)


def calcular(grafo, fonte, alvo, mapa, cfg):
    """Rota da posicao atual ate `alvo` (lat, lon). Devolve (Rota ou None, texto do aviso)."""
    import mapas as M
    import gc
    try:
        if grafo[0] is None:
            gc.collect()
            grafo[0] = M.Grafo(pasta() + '/' + NOME_MAPA + '.gra')
        d = grafo[0].rota([(fonte.lat, fonte.lon), alvo], cfg.get('perfil', 'bike'), NOME_MAPA)
        return Rota(d, mapa.proj), 'rota nova: %.1f km' % (d['metros'] / 1000)
    except OSError:
        return None, 'mapa sem .gra: baixe de novo'
    except ValueError as e:
        return None, str(e)[:30]
    except MemoryError:
        grafo[0] = None
        return None, 'sem memoria para a rota'


def marcar(fonte, est, cfg):
    """Tecla D: guarda a posicao atual com um nome em /sd/gps/pontos.json."""
    if not fonte.fix or fonte.lat is None:
        est['aviso'] = ('sem fix: nada marcado', time.ticks_add(time.ticks_ms(), 2500))
        return
    if not storage.mounted():
        est['aviso'] = ('sem cartao SD', time.ticks_add(time.ticks_ms(), 2500))
        return
    lat, lon = fonte.lat, fonte.lon                   # a posicao do aperto, nao a de depois do nome
    pts = ler_pontos()
    nome = ui.prompt('Marcar ponto %.5f, %.5f' % (lat, lon), 'Nome (Enter vazio = ponto %d):' % (len(pts) + 1), '')
    ui.flush_keys()
    if nome is None:
        est['aviso'] = ('ponto cancelado', time.ticks_add(time.ticks_ms(), 1500))
        return
    nome = (ui.sem_acento(nome).strip() or 'ponto %d' % (len(pts) + 1))[:24]
    try:
        t = time.localtime()
        pts.append({'nome': nome, 'lat': round(lat, 6), 'lon': round(lon, 6),
                    'quando': '%04d-%02d-%02d %02d:%02d' % t[:5], 'mapa': cfg.get('mapa', '')})
        salvar_pontos(pts)
        est['pontos'].append((nome, lat, lon))
        est['aviso'] = ('salvo: ' + nome, time.ticks_add(time.ticks_ms(), 2500))
    except OSError as e:
        est['aviso'] = ('nao salvou: ' + str(e)[:14], time.ticks_add(time.ticks_ms(), 3000))


def diagnostico(proj, cfg=None):
    """Mostra as frases NMEA que chegam: serve para conferir a ligacao do modulo."""
    try:
        g = GPS(proj, cfg)
    except Exception as e:
        TL.erro('GPS', 'Nao abri o GPS', e, ['Confira a comunicacao em "Configurar o GPS".'])
        return
    ui.screen('Diagnostico do modulo', 'Esc volta', right=g.desc)
    TL.separador(ui.Y0 + 3 + 2 * TL.LH + 1)
    try:
        while True:
            if ui.key_available() and ui.getkey() == 'esc':
                return
            g.atualizar()
            TL.linha(0, 'fix ' + ('sim' if g.fix else 'nao'), T_VERDE if g.fix else T_LARANJA)
            TL.linha(0, 'sat %-2d  hdop %.1f  bytes %d' % (g.sats, g.hdop, g.bytes), T_BRANCO, col=9)
            TL.linha(1, 'lat %s  lon %s' % ('%.5f' % g.lat if g.lat else '--', '%.5f' % g.lon if g.lon else '--'),
                     T_AMARELO if g.lat else T_CINZA)
            for i in range(13):
                s = g.ultimas[i] if i < len(g.ultimas) else ''
                TL.linha(3 + i, s, T_CINZA if i < len(g.ultimas) - 1 else T_CLARO)
            if not g.bytes:
                TL.linha(16, 'nada chegando: confira ' + ('SDA/SCL' if g.i2c else 'TX -> ' + g.desc.split()[1]),
                         T_VERMELHO)
            time.sleep_ms(300)
    finally:
        g.fechar()


# ---------------- preparo do modulo ----------------
def taxa(g, cfg):
    """Posicoes por segundo (cfg['hz']). Devolve o texto do que fez ou ''."""
    hz = int(cfg.get('hz', 1))
    if hz <= 1 and not cfg.get('_hz_mudou'):
        return ''
    if g.u and not g.tx_fio:
        return ''
    if g.u and g.baud < 38400 and hz > 1:
        return '%d Hz precisa de 38400 baud' % hz
    import gps_online as O
    if g.chip(cfg) == 'u6':
        hz = min(hz, 5)                                    # o NEO-6 vai ate 5 Hz
    ms = 1000 // max(1, hz)
    if g.chip(cfg) == 'u6':
        m = O._ubx(0x06, 0x08, struct.pack('<HHH', ms, 1, 1))                         # UBX-CFG-RATE
    else:
        m = O._ubx(0x06, 0x8A, struct.pack('<BBxxIH', 0, 1, 0x30210001, ms))           # CFG-VALSET RATE-MEAS (RAM)
    return '%d Hz' % hz if g.enviar([m]) else ''


def preparar(g, cfg, mapa):
    """Antes de navegar com o GPS: A-GPS (se ligado) e a taxa de posicoes. Esc pula."""
    import gps_online as O
    quer_vento = cfg.get('vento', True) and not O.clima_valido(cfg)
    if not cfg.get('agps', True) and int(cfg.get('hz', 1)) <= 1 and not quer_vento:
        return
    aviso = espera.abrir('Preparando o GPS', 'falando com o modulo', 'Esc pula a conexao').escreve

    g.atualizar()
    if cfg.get('agps', True) and not g.fix:
        try:
            aviso('A-GPS: ' + O.agps(g, cfg, mapa.proj if mapa else None, aviso), T_BRANCO)
        except Exception as e:
            aviso('A-GPS falhou: ' + str(e)[:24], T_VERMELHO)
    if cfg.get('vento', True) and not O.clima_valido(cfg):
        pos = cfg.get('ult_pos') or ((mapa.proj.lat0, mapa.proj.lon0) if mapa else None)
        try:
            O.atualizar_clima(cfg, pos, aviso)
        except Exception as e:
            aviso('vento: ' + str(e)[:28], T_VERMELHO)
    cl = O.clima_valido(cfg)
    if cl:
        aviso('vento %d km/h (rajada %d)' % (cl['v'], cl['raj']) +
              ('  chuva em %d min' % cl['chuva_min'] if cl.get('chuva_min') is not None else ''), T_AMARELO)
    t = taxa(g, cfg)
    if t:
        aviso('taxa: ' + t, T_BRANCO)
    time.sleep_ms(600)
    ui.flush_keys()


def detectar_baud(cfg):
    """Le a UART em cada baud ate achar frases NMEA validas; salva o que achou."""
    e = espera.abrir('Detectar o baud', '', 'Esc cancela')
    for i, b in enumerate(BAUDS):
        c2 = dict(cfg)
        c2.update(modo='uart', baud=b)
        e('ouvindo a %d baud' % b, i / len(BAUDS))
        try:
            g = GPS(None, c2)
        except Exception as ex:
            TL.erro('Detectar o baud', 'Nao abri a UART', ex)
            return
        try:
            t = time.ticks_ms()
            while time.ticks_diff(time.ticks_ms(), t) < 1800:
                g.atualizar()
                time.sleep_ms(40)
                if ui.key_available() and ui.getkey() == 'esc':
                    return
        finally:
            g.fechar()
        ok = len(g.ultimas)
        e.feito('%d baud: %s' % (b, ('%d frases validas' % ok) if ok else
                                 ('%d bytes, nada valido' % g.bytes) if g.bytes else 'nada'), ok >= 2)
        if ok >= 2:
            cfg['baud'] = b
            if cfg['modo'] == 'i2c':
                cfg['modo'] = 'auto'
            salvar_cfg(cfg)
            TL.aviso('Detectar o baud', [('Modulo na UART a %d baud.' % b, T_VERDE), '', 'Configuracao salva.'])
            return
    TL.aviso('Detectar o baud', [('Nada valido em nenhum baud.', T_VERMELHO), '', 'Confira:',
                                 ('TX do modulo no D6', T_BRANCO), ('GND comum e 5V no VCC', T_BRANCO)])


def testar_agps(cfg):
    """Faz o A-GPS e conta quanto tempo o modulo leva para o fix."""
    try:
        g = GPS(None, cfg)
    except Exception as e:
        TL.erro('Testar o A-GPS', 'Nao abri o GPS', e)
        return
    import gps_online as O
    aviso = espera.abrir('Testar o A-GPS', g.desc, 'Esc volta').escreve

    try:
        g.atualizar()
        if g.fix:
            aviso('O modulo ja tem fix: desligue-o por uns minutos para o teste valer.', T_AMARELO)
        try:
            aviso('resultado: ' + O.agps(g, cfg, None, aviso), T_BRANCO)
        except Exception as e:
            aviso('falhou: ' + str(e)[:28], T_VERMELHO)
        t0 = time.ticks_ms()
        feito = 0
        while True:
            if ui.key_available() and ui.getkey() == 'esc':
                return
            g.atualizar()
            seg = time.ticks_diff(time.ticks_ms(), t0) // 1000
            if g.fix:
                feito = feito or max(1, seg)
                aviso('FIX em %d s  (%d satelites)' % (feito, g.sats), T_VERDE)
            else:
                aviso('esperando o fix: %d s   sat %d' % (seg, g.sats), T_AMARELO)
            time.sleep_ms(200)
    finally:
        g.fechar()


# ---------------- menus ----------------
def ir_para(cfg, mapa):
    """Busca um destino e navega ate ele: a rota sai de onde a bike estiver, no primeiro fix."""
    if not mapa:
        TL.aviso('Ir para...', [('Precisa de um mapa carregado.', T_AMARELO), '',
                                'Use "Baixar mapa" ou "Mapa e rota".'])
        return
    import gps_online as O
    perto = tuple(cfg['ult_pos']) if cfg.get('ult_pos') else None
    d = O.buscar(cfg, pasta(), mapa, perto)
    salvar_cfg(cfg)                                    # guarda a ultima busca
    if not d:
        return
    x, y = mapa.proj.xy(d[1], d[2])
    if max(abs(x), abs(y)) > 1000 * (cfg.get('raio_km') or 2) + 4500:
        TL.aviso('Ir para...', [(d[0], T_BRANCO), ('fica fora do mapa ' + cfg['mapa'] + '.', T_AMARELO), '',
                                'Baixe um mapa dessa regiao.'])
        return
    k = TL.escolher('Ir para...', [('Navegar ate la', 'a rota sai de onde voce estiver (GPS)'),
                                   ('Marcar como ponto', 'para buscar depois'), 'Voltar'],
                    cab=[(d[0][:ui.COLS], T_LARANJA), ('%.5f, %.5f' % (d[1], d[2]), T_CINZA)])
    if k == 1:
        pts = ler_pontos()
        pts.append({'nome': d[0][:24], 'lat': round(d[1], 6), 'lon': round(d[2], 6), 'mapa': cfg.get('mapa', '')})
        try:
            salvar_pontos(pts)
            TL.aviso('Ir para...', [('Ponto salvo', T_VERDE), (d[0], T_BRANCO)])
        except OSError as e:
            TL.erro('Ir para...', 'Nao salvou', e)
        return
    if k != 0:
        return
    g = GPS(mapa.proj, cfg)
    preparar(g, cfg, mapa)
    navegar(g, mapa, None, cfg, gravar=cfg.get('gravar'), destino=d)


def escolher(cfg):
    """Escolhe o mapa e a rota (ou pedalar livre). Devolve True se mudou."""
    import mapas as M
    p = pasta()
    mps, rts = M.lista(p) if p else ([], [])
    if not mps:
        TL.aviso('Mapa e rota', [('Nenhum mapa em /sd/mapas.', T_AMARELO), '',
                                 'Use "Baixar mapa" ou a aba GPS do app Web.'])
        return False
    nomes = [m['nome'] for m in mps]
    sel = nomes.index(cfg['mapa']) if cfg.get('mapa') in nomes else 0
    i = TL.escolher('Escolha o mapa', [TL.par(m['nome'], '%d vias' % m['vias'] if m.get('vias') else '', T_CINZA)
                                       for m in mps], sel)
    if i is None:
        return False
    mapa = nomes[i]
    minhas = [r for r in rts if r['mapa'] == mapa]
    itens = [('Pedalar livre', 'sem rota')] + [TL.par(r['nome'], '%.1f km' % (r['metros'] / 1000)) for r in minhas]
    sel = 0
    for j, r in enumerate(minhas):
        if r['nome'] == cfg.get('rota'):
            sel = j + 1
    j = TL.escolher('Rota em ' + mapa, itens, sel,
                    cab=[('Rotas novas: aba GPS do app Web', T_CINZA)] if not minhas else None)
    if j is None:
        return False
    cfg['mapa'] = mapa
    cfg['rota'] = minhas[j - 1]['nome'] if j else ''
    salvar_cfg(cfg)
    return 'rota' if j else True


def ver_rota(rota, mapa, cfg):
    """Mostra a rota inteira no mapa, parada no inicio (Espaco anda, +/- zoom, Esc volta)."""
    rota.k = 0
    sim = Simulacao(rota, mapa.proj, cfg.get('rota', ''))
    sim.pausa = True
    x0, x1, y0, y1 = min(rota.x), max(rota.x), min(rota.y), max(rota.y)
    z = len(ZOOM) - 1
    for i, sz in enumerate(ZOOM):                     # o zoom mais perto em que a rota inteira cabe
        if (x1 - x0) * sz <= MW - 40 and (y1 - y0) * sz <= MH - 40:
            z = i
            break
    c2 = dict(cfg)
    c2['zoom'], c2['_centro'] = z, ((x0 + x1) / 2, (y0 + y1) / 2)
    navegar(sim, mapa, rota, c2)


def abrir_rota(rota, mapa, cfg):
    """Depois de escolher a rota: ja abre o mapa com ela do jeito que a pessoa quiser."""
    import mapas as M
    try:
        hist = M.historico(storage.MOUNT + Gravador.PASTA, cfg.get('rota', ''))
    except Exception:
        hist = []
    n, _ = M.trechos(rota.total)
    _, recorde = M.melhores(hist, n)
    cab = [('%.1f km  %d curvas  mapa %s' % (rota.total / 1000, len(rota.curvas), cfg.get('mapa', '')), T_AMARELO)]
    if recorde:
        cab.append(('recorde %s em %d volta%s' % (fmt_t(recorde), len(hist), '' if len(hist) == 1 else 's'), T_VERDE))
    nv = len(hist)
    k = TL.escolher('Rota ' + cfg.get('rota', ''),
                    [('Pedalar e cronometrar', 'grava o tempo de cada trecho') if cfg.get('gravar') else
                     ('Navegar com o GPS', 'segue a rota com a sua posicao'),
                     ('Simular a rota', 'anda sozinho pela rota, sem GPS'),
                     ('Ver a rota no mapa', 'inteira; Espaco anda, + - zoom'),
                     ('Minhas voltas', ('%d gravada%s' % (nv, '' if nv == 1 else 's')) if nv else 'nenhuma ainda'),
                     'Voltar'], cab=cab)
    rota.k = 0
    if k == 0:
        g = GPS(mapa.proj, cfg)
        preparar(g, cfg, mapa)
        navegar(g, mapa, rota, cfg, gravar=cfg.get('gravar'))
    elif k == 1:
        navegar(Simulacao(rota, mapa.proj, cfg['rota']), mapa, rota, cfg)
    elif k == 2:
        ver_rota(rota, mapa, cfg)
    elif k == 3:
        voltas(cfg.get('rota', ''), hist, n)


def voltas(nome, hist, n):
    """As vezes que a rota foi pedalada: tempo, media e diferenca para o recorde; Enter abre os trechos."""
    import mapas as M
    if not hist:
        TL.aviso('Rota ' + nome[:20], [('Nenhuma volta gravada nesta rota.', T_AMARELO), '',
                                       'Escolha "Pedalar e cronometrar" com o GPS ligado.'])
        return
    best, recorde = M.melhores(hist, n)
    sel = 0
    while True:
        itens = []
        for h in hist:
            dp = h['desempenho']
            data = h['inicio'][8:10] + '/' + h['inicio'][5:7] + ' ' + h['inicio'][11:16]
            seg = [(0, data, T_CLARO)]
            if dp.get('completo'):
                dif = dp['tempo_s'] - recorde if recorde else 0
                seg += [(13, fmt_t(dp['tempo_s']), T_BRANCO), (21, '%4.1f' % dp['media'], T_CLARO),
                        (28, 'REC', T_VERDE) if dif < 0.5 else (28, '+%ds' % dif, T_LARANJA)]
            else:
                seg.append((13, 'incompleta %d/%d' % (dp['feitos'], dp['n']), T_CINZA))
            itens.append([seg])
        i = TL.escolher('Voltas: ' + nome[:20], itens, sel,
                        cab=[('data         tempo   km/h   recorde', T_CINZA)])
        if i is None:
            return
        sel = i
        dp = hist[i]['desempenho']
        ls = []
        ruas = dp.get('ruas') or [''] * dp['n']
        for j in range(dp['n']):
            t = dp['t'][j]
            if t is None:
                ls.append([(0, '%2d' % (j + 1), T_CINZA), (4, '--', T_CINZA)])
                continue
            cor = T_VERDE if j == dp.get('rapido') else (T_LARANJA if j == dp.get('lento') else T_BRANCO)
            ln = [(0, '%2d' % (j + 1), T_CINZA), (4, fmt_t(t), cor), (12, '%4.1f' % dp['kmh'][j], T_CLARO)]
            if dp['n'] == n and best[j] and t > best[j] + 0.5:
                ln.append((18, '+%ds' % (t - best[j]), T_LARANJA))
            if ruas[j]:
                ln.append((24, ruas[j][:ui.COLS - 25], T_CINZA))
            ls.append(ln)
        h = hist[i]['inicio']
        TL.tabela('Volta ' + h[8:10] + '/' + h[5:7] + ' ' + h[11:16], ls,
                  cab=[('#   tempo   km/h  dif   rua', T_CINZA),
                       ('verde: mais rapido  laranja: mais lento', T_CINZA)])


def _numero(t, rot, ini=''):
    s = ui.prompt(t, rot, ini)
    if s is None:
        return None
    try:
        return [float(v) for v in s.replace(';', ',').split(',')]
    except ValueError:
        TL.aviso(t, [('Nao entendi: ' + s[:24], T_VERMELHO), '', 'Use o formato', ('-15.7942, -47.8822', T_AMARELO)])
        return None


def _posicao_gps(cfg):
    """Espera ate 2 min por um fix e devolve (lat, lon) ou None."""
    try:
        g = GPS(None, cfg)
    except Exception as e:
        TL.erro('GPS', 'Nao abri o GPS', e)
        return None
    e = espera.abrir('GPS: onde estou', g.desc, 'Esc cancela')
    t0 = time.ticks_ms()
    try:
        while time.ticks_diff(time.ticks_ms(), t0) < 120_000:
            if ui.key_available() and ui.getkey() == 'esc':
                return None
            g.atualizar()
            if g.fix and g.lat is not None:
                return g.lat, g.lon
            if g.bytes:
                e('satelites %d   (precisa de ceu aberto)' % g.sats, time.ticks_diff(time.ticks_ms(), t0) / 120_000)
            else:
                e('nada chega do modulo: ele esta ligado?', time.ticks_diff(time.ticks_ms(), t0) / 120_000, T_LARANJA)
            time.sleep_ms(250)
    finally:
        g.fechar()
    TL.aviso('GPS', [('Sem fix em 2 minutos.', T_AMARELO), '',
                     'Va para um lugar com ceu aberto ou digite as coordenadas.'])
    return None


def baixar_mapa(cfg, mapa):
    import mapas as M
    if not storage.mounted():
        TL.aviso('Baixar mapa', [('Precisa do cartao SD para guardar o mapa.', T_AMARELO)])
        return False
    itens = [('Onde estou', 'espera o GPS achar a posicao'), ('Digitar latitude, longitude', 'ex. -15.79, -47.88')]
    if mapa:
        itens.insert(1, ('Centro do mapa atual', cfg['mapa']))
    i = TL.escolher('Baixar mapa', itens, cab=[('Onde fica o centro do mapa?', T_BRANCO),
                                               ('precisa do Wi-Fi com internet', T_CINZA)])
    if i is None:
        return False
    op = itens[i][0]
    if op.startswith('Onde'):
        pos = _posicao_gps(cfg)
    elif op.startswith('Centro'):
        pos = (mapa.proj.lat0, mapa.proj.lon0)
    else:
        v = _numero('Baixar mapa', 'Centro (lat, lon), ex. -15.79, -47.88:')
        pos = tuple(v) if v and len(v) == 2 else None
    if not pos:
        return False
    raios = (1, 2, 3, 4)
    atual = int(cfg.get('raio_km', 2))
    r = TL.escolher('Tamanho do mapa', [TL.par('%d km para cada lado' % k, '%dx%d km' % (2 * k, 2 * k)) for k in raios],
                    raios.index(atual) if atual in raios else 1,
                    cab=[('Maior = mais tempo e memoria', T_CINZA)])
    if r is None:
        return False
    raio = raios[r]
    nome = ui.prompt('Baixar mapa', 'Nome do mapa (letras, numeros, - e _):', 'mapa%d' % (time.ticks_ms() % 1000))
    if not nome:
        return False
    if not M.nome_valido(nome):
        TL.aviso('Baixar mapa', [('Nome invalido: ' + nome[:20], T_VERMELHO), '',
                                 'Use letras sem acento, numeros, - e _.'])
        return False
    aviso = espera.abrir('Baixar mapa', '%s: %d km para cada lado' % (nome, raio), 'Esc cancela').escreve

    def parar():
        return ui.key_available() and ui.getkey() == 'esc'

    import gps_online as O
    erro = O.rede(cfg, aviso)
    if erro:
        TL.erro('Baixar mapa', 'Sem internet', erro,
                ['Configure o Wi-Fi no app Web ou o hotspot em "Configurar o GPS".'])
        return False
    try:
        import gc
        gc.collect()
        info = M.baixar(pasta(), nome, pos[0], pos[1], raio * 1000, aviso, parar)
    except MemoryError:
        TL.erro('Baixar mapa', 'Sem memoria para esse mapa', '', ['Tente um tamanho menor.'])
        return False
    except Exception as e:
        TL.erro('Baixar mapa', 'Nao baixou o mapa', e)
        return False
    cfg['mapa'], cfg['rota'], cfg['raio_km'] = nome, '', raio
    salvar_cfg(cfg)
    TL.aviso('Baixar mapa', [('Mapa ' + nome + ' pronto!', T_VERDE), '',
                             ('%d vias   %d KB' % (info['vias'], info['kb']), T_AMARELO),
                             ('%d cruzamentos para rotas' % info['vertices'], T_BRANCO), '',
                             'Para montar uma rota, abra o app Web: aba GPS > ' + nome + '.'])
    return True


def configurar(cfg):
    sel = 0
    while True:
        modo = dict(MODOS).get(cfg['modo'], cfg['modo'])

        def sn(v, sim='sim', nao='nao'):
            return (sim, T_VERDE) if v else (nao, T_CINZA)

        def acao(t):
            return [[(0, t, T_BRANCO), (ui.COLS - 2, '>', T_CINZA)]]

        vals = [('Comunicacao', (modo, T_AMARELO)),
                ('Baud da UART', ('%d' % cfg['baud'], T_AMARELO)),
                ('Pino RX da UART', (pino_nome(cfg['uart_rx']), T_AMARELO)),
                ('Endereco I2C', ('0x%02X' % cfg['i2c_end'], T_AMARELO)),
                ('Mapa abre com', ('norte p/ cima' if cfg['norte'] else 'rumo p/ cima', T_AMARELO)),
                ('Zoom inicial (0 perto)', ('%d' % cfg['zoom'], T_AMARELO)),
                ('Gravar passeios', sn(cfg['gravar'])),
                ('Recalcular fora da rota', sn(cfg.get('recalcular', True))),
                ('A-GPS ao navegar', sn(cfg.get('agps', True))),
                ('Chip', (dict(CHIPS).get(cfg.get('chip', 'auto'), '?'), T_AMARELO)),
                ('Fio pad 42 -> RX', sn(cfg.get('tx_fio'), 'ligado')),
                ('Posicoes por segundo', ('%d Hz' % cfg.get('hz', 1), T_AMARELO)),
                ('Bussola', sn(cfg.get('bussola', True), 'usar', 'nao usar'))]
        itens = [TL.par(r, v[0], v[1]) for r, v in vals]
        itens += [acao('Calibrar a bussola'), acao('Detectar o baud do modulo'),
                  TL.par('Token AssistNow', *sn(cfg.get('agps_token'), 'salvo', 'nenhum')),
                  TL.par('Hotspot do celular', *((cfg['hotspot_ssid'][:16], T_AMARELO) if cfg.get('hotspot_ssid')
                                                 else ('nenhum', T_CINZA))),
                  acao('Testar o modulo agora'), acao('Testar o A-GPS agora'), 'Voltar']
        i = TL.escolher('Configurar o GPS', itens, sel, cab=[('Enter muda o valor e ja salva', T_CINZA)])
        if i is None or i == len(itens) - 1:
            return
        sel = i
        if i == 0:
            ks = [k for k, _ in MODOS]
            cfg['modo'] = ks[(ks.index(cfg['modo']) + 1) % len(ks)] if cfg['modo'] in ks else 'auto'
        elif i == 1:
            cfg['baud'] = BAUDS[(BAUDS.index(cfg['baud']) + 1) % len(BAUDS)] if cfg['baud'] in BAUDS else 9600
        elif i == 2:
            ps = [g for g, _ in PINOS_RX]
            cfg['uart_rx'] = ps[(ps.index(cfg['uart_rx']) + 1) % len(ps)] if cfg['uart_rx'] in ps else 43
        elif i == 3:
            cfg['i2c_end'] = 0x42 if cfg['i2c_end'] != 0x42 else 0x43
        elif i == 4:
            cfg['norte'] = not cfg['norte']
        elif i == 5:
            cfg['zoom'] = (int(cfg['zoom']) + 1) % len(ZOOM)
        elif i == 6:
            cfg['gravar'] = not cfg['gravar']
        elif i == 7:
            cfg['recalcular'] = not cfg.get('recalcular', True)
        elif i == 8:
            cfg['agps'] = not cfg.get('agps', True)
        elif i == 9:
            ks = [k for k, _ in CHIPS]
            cfg['chip'] = ks[(ks.index(cfg.get('chip', 'auto')) + 1) % len(ks)] if cfg.get('chip') in ks else 'auto'
        elif i == 10:
            cfg['tx_fio'] = not cfg.get('tx_fio')
        elif i == 11:
            cfg['hz'] = HZ[(HZ.index(cfg.get('hz', 1)) + 1) % len(HZ)] if cfg.get('hz', 1) in HZ else 1
        elif i == 12:
            cfg['bussola'] = not cfg.get('bussola', True)
        elif i == 13:
            import bussola
            bussola.calibrar(cfg)
            continue
        elif i == 14:
            detectar_baud(cfg)
            continue
        elif i == 15:
            t = ui.prompt('A-GPS', 'Token AssistNow (vazio apaga):', cfg.get('agps_token', ''))
            if t is None:
                continue
            cfg['agps_token'] = t.strip()
        elif i == 16:
            n = ui.prompt('Hotspot do celular', 'Nome da rede (vazio apaga):', cfg.get('hotspot_ssid', ''))
            if n is None:
                continue
            cfg['hotspot_ssid'] = n.strip()
            if n.strip():
                sh = ui.prompt('Hotspot do celular', 'Senha da rede:', cfg.get('hotspot_senha', ''))
                if sh is None:
                    continue
                cfg['hotspot_senha'] = sh
            else:
                cfg['hotspot_senha'] = ''
        elif i == 17:
            diagnostico(None, cfg)
            continue
        elif i == 18:
            testar_agps(cfg)
            continue
        salvar_cfg(cfg)


def erro_gps(e):
    TL.erro('GPS', 'Erro no GPS', e, ['Confira a comunicacao em', '"Configurar o GPS".'])


def run():
    global NOME_MAPA
    cfg = ler_cfg()
    sel = 0
    recarregar = True
    mapa = rota = None
    while True:
        abrir = recarregar == 'rota'
        if recarregar:
            recarregar = False
            espera.abrir('Rotas', 'Abrindo o mapa ' + (cfg.get('mapa') or ''), atraso=250)
            try:
                import gc
                mapa = rota = None
                gc.collect()
                mapa, rota = carregar(cfg)
            except MemoryError:
                TL.erro('GPS', 'Sem memoria para o mapa ' + cfg.get('mapa', ''), '', ['Baixe um mapa menor.'])
                mapa = rota = None
            except Exception as e:
                TL.erro('GPS', 'Erro lendo o mapa', e)
                mapa = rota = None
            NOME_MAPA = cfg.get('mapa', '') if mapa else ''
            if cfg.get('rota') and mapa and not rota:
                TL.erro('GPS', 'Nao consegui abrir a rota ' + cfg['rota'], ERRO_ROTA,
                        ['Monte de novo na aba GPS do app Web.'])
            elif abrir and rota:
                try:
                    abrir_rota(rota, mapa, cfg)
                except OSError as e:
                    erro_gps(e)
        if mapa:
            cab = [('mapa %s  %d vias' % (cfg['mapa'], len(mapa.vias)), T_LARANJA)]
        else:
            cab = [('sem mapa: baixe um em "Baixar mapa"', T_AMARELO)]
        cab.append(('rota %s  %.1f km' % (cfg['rota'], rota.total / 1000), T_BRANCO) if rota else
                   ('sem rota: pedalar livre', T_CINZA))
        itens = [('Navegar com o GPS', 'seguindo a rota' if rota else 'livre, mostra o mapa em volta'),
                 ('Ir para...', 'buscar um destino e ir ate la'),
                 ('Ciclovias do DF', 'passear pelo mapa, sem GPS'),
                 ('Simular a rota', 'anda sozinho pela rota, sem GPS'),
                 ('Mapa e rota', 'escolher o mapa e a rota'),
                 ('Receber rota do celular', 'monte no celular, abre aqui'),
                 ('Baixar mapa', 'do OpenStreetMap, precisa de Wi-Fi'),
                 ('Configurar o GPS', 'modulo, A-GPS, bussola, gravacao'),
                 ('Diagnostico do modulo', 'o que o GPS esta mandando'),
                 'Voltar']
        i = TL.escolher('Rotas', itens, sel, cab=cab)
        if i is None or itens[i] == 'Voltar':
            return
        sel = i
        op = itens[i][0]
        try:
            if op.startswith('Navegar'):
                if rota:
                    rota.k = 0
                g = GPS(mapa.proj if mapa else None, cfg)
                preparar(g, cfg, mapa)
                navegar(g, mapa, rota, cfg, gravar=cfg.get('gravar'))
            elif op.startswith('Ir para'):
                ir_para(cfg, mapa)
            elif op.startswith('Ciclovias'):
                import ciclovias
                ciclovias.ver(mapa, cfg)
            elif op.startswith('Simular'):
                if not rota:
                    TL.aviso('Simular a rota', [('A simulacao precisa de uma rota.', T_AMARELO), '',
                                                'Escolha em "Mapa e rota" ou monte uma na aba GPS do app Web.'])
                    continue
                rota.k = 0
                navegar(Simulacao(rota, mapa.proj, cfg['rota']), mapa, rota, cfg)
            elif op.startswith('Mapa e'):
                recarregar = escolher(cfg)
            elif op.startswith('Receber'):
                import gps_online as O
                if O.receber(cfg):
                    cfg = ler_cfg()
                    recarregar = 'rota'
            elif op.startswith('Baixar'):
                recarregar = baixar_mapa(cfg, mapa)
            elif op.startswith('Configurar'):
                configurar(cfg)
            elif op.startswith('Diagnostico'):
                diagnostico(mapa.proj if mapa else None, cfg)
        except MemoryError:
            TL.erro('GPS', 'Sem memoria', '', ['Baixe um mapa menor.'])
        except OSError as e:
            erro_gps(e)
