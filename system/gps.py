# gps.py — app "GPS": navegacao de bicicleta com mapa offline no Mirim
#
# GPS u-blox (frases NMEA, 1 posicao por segundo), por um destes dois caminhos, escolhido sozinho:
#   I2C (DDC, endereco 0x42): modulos com SDA/SCL nos pinos (NEO-M8/M9/M10, SAM-M10Q, Qwiic...)
#     VCC -> 3V3   GND -> GND   SDA -> D5   SCL -> D4  (mesmo barramento do CardKB, PN532 e RTC)
#   UART: GY-GPS6MU2 (NEO-6M, 9600 baud), que so tem TX/RX nos pinos
#     VCC -> 3V3   GND -> GND   TX -> D6 (GPIO43), com resistor de 1 kOhm em serie   RX -> nao liga
# Ao abrir, o app procura 0x42 no I2C; se nao achar, le a UART.
# A antena ceramica precisa ver o ceu; o primeiro fix leva de 30 s a alguns minutos (LED do modulo pisca).
#
# Mapa e rota sao gerados no PC:  python3 descktop/mapa_osm.py  e ficam em /sd/mapas/:
#   brasilia.map         ruas em metros a partir do centro (binario, ~100 KB)
#   brasilia_rota.json   rota de bicicleta com as curvas
#
# Telas: mapa a esquerda (a direcao da bike fica para cima), velocidade, distancia e media embaixo,
# proxima curva e dados do GPS a direita.
# Teclas: Esc sai   + - zoom   N norte para cima/rumo para cima   R zera a viagem
#         Simulacao: Espaco pausa   setas cima/baixo mudam a velocidade (1x a 8x)

import math, time, struct, json, framebuf
from array import array
import ui, storage, canvas
import term as T

GPS_RX = 43         # D6 do XIAO: recebe o TX do modulo
GPS_TX = 42         # pad sem uso atras do XIAO (o RX do modulo fica solto; so declarado para a UART nao pegar o GPIO9)
GPS_BAUD = 9600
UART_ID = 1
GPS_I2C = 0x42      # endereco DDC padrao dos modulos u-blox
I2C_LOTE = 64       # bytes lidos por transacao I2C (curto, para nao segurar o teclado)
MAPA = 'brasilia'
FUSO_H = -3         # hora de Brasilia

W, H = canvas.W, canvas.H
rgb = canvas.rgb
FUNDO = rgb(9, 17, 19)
FUNDO_MAPA = rgb(6, 13, 15)
GRADE = rgb(20, 34, 36)
LINHA = rgb(38, 58, 60)
TXT = rgb(196, 214, 212)
DIM = rgb(105, 128, 128)
CINZA = rgb(80, 104, 104)
VERDE = rgb(72, 214, 150)
VERDE_ESC = rgb(30, 104, 76)
BRANCO = rgb(232, 248, 242)
LARANJA = rgb(240, 182, 92)
VERMELHO = rgb(236, 96, 80)
# cor de cada tipo de via (0 grande, 1 media, 2 rua, 3 ciclovia)
COR_VIA = (rgb(92, 118, 116), rgb(70, 94, 94), rgb(44, 64, 66), rgb(44, 96, 118))
ORDEM = {2: 0, 3: 1, 1: 2, 0: 3}         # desenha as ruas pequenas primeiro e as grandes por cima

MX, MY, MW, MH = 7, 29, 194, 134         # area do mapa na tela
ZOOM = (2.0, 1.2, 0.7, 0.4, 0.22, 0.12, 0.06)   # pixels por metro
ESCALA = (25, 50, 100, 200, 400, 500, 1000)     # barra de escala em metros para cada zoom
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

    def proxima(self, s):
        """(metros ate a proxima manobra, direcao, rua). No fim: 'chegada'."""
        for sc, dr, rua in self.curvas:
            if sc > s + 2:
                return sc - s, dr, rua
        return self.total - s, 'chegada', ''

    def rua(self):
        return self.ruas[min(self.k + 1, len(self.ruas) - 1)] if self.ruas else ''


# ---------------- GPS real (NMEA) ----------------
def _i2c_gps():
    """Barramento I2C do teclado, se houver um u-blox em 0x42 nele; senao None."""
    i2c = T.KB.i2c if getattr(T, 'KB', None) else None
    if i2c is None:
        return None
    T.I2C_LOCK.acquire()
    try:
        return i2c if GPS_I2C in i2c.scan() else None
    except OSError:
        return None
    finally:
        T.I2C_LOCK.release()


class GPS:
    def __init__(self, proj):
        self.i2c = _i2c_gps()
        self.u = None
        if self.i2c:
            self.modo, self.nome, self.desc = 'i2c', 'GPS u-blox', 'I2C 0x42'
        else:
            from machine import UART, Pin
            self.u = UART(UART_ID, baudrate=GPS_BAUD, tx=Pin(GPS_TX), rx=Pin(GPS_RX), rxbuf=2048)
            self.modo, self.nome, self.desc = 'uart', 'GY-GPS6MU2', 'UART D6 9600'
        self.proj = proj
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
                n = self.i2c.readfrom_mem(GPS_I2C, 0xFD, 2)
                n = (n[0] << 8) | n[1]
                if n == 0 or n == 0xFFFF:
                    break
                dados += self.i2c.readfrom_mem(GPS_I2C, 0xFF, min(n, I2C_LOTE))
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
                self.fix = f[2] == 'A'
                if self.fix:
                    self.lat = _graus(f[3], f[4])
                    self.lon = _graus(f[5], f[6])
                    self.vel = float(f[7] or 0) * 1.852
                    if f[8] and self.vel > 3:                # parado, o rumo do GPS e ruido
                        self.rumo = float(f[8])
                    self.x, self.y = self.proj.xy(self.lat, self.lon)
                    self.novo = True
            elif tipo == 'GGA' and len(f) > 9:
                self.sats = int(f[7] or 0)
                self.hdop = float(f[8] or 99)
                self.alt = float(f[9] or 0)
        except ValueError:
            pass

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

    def __init__(self, rota, proj):
        self.rota, self.proj = rota, proj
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
    px, py = est['x'], est['y']
    giro = 0.0 if est['norte'] else est['rumo']
    a = math.radians(giro)
    k1, k2 = math.cos(a) * s, math.sin(a) * s
    cx = MW // 2
    cy = MH // 2 if est['norte'] else MH * 2 // 3
    r = (MW + MH) / s                                                   # raio visivel em metros (folgado)
    x0, x1, y0, y1 = px - r, px + r, py - r, py + r

    def tela(x, y):
        dx, dy = x - px, y - py
        return int(cx + dx * k1 - dy * k2), int(cy - dx * k2 - dy * k1)

    if mapa:
        for t, a0, b0, a1, b1, nome, p in mapa.vias:
            if a1 < x0 or a0 > x1 or b1 < y0 or b0 > y1:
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
    if len(trilha) > 3:                                                 # caminho feito de verdade
        ax, ay = tela(trilha[0], trilha[1])
        for i in range(2, len(trilha), 2):
            bx, by = tela(trilha[i], trilha[i + 1])
            fb.line(ax, ay, bx, by, BRANCO if not rota else VERDE_ESC)
            ax, ay = bx, by
    if est['fix']:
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


def fmt_dist(m):
    if m >= 1000:
        return '%.1f km' % (m / 1000)
    return '%d m' % (int(m) // 10 * 10 if m > 50 else int(m))


def desenhar(fonte, mapa, rota, trilha, est):
    c.fill(FUNDO)
    # topo
    c.text('MIRIM  /  GPS BIKE', 6, 4, DIM)
    if isinstance(fonte, Simulacao):
        dir_ = 'PAUSA' if fonte.pausa else 'SIMULACAO  %dx' % fonte.mult
        corr = LARANJA if fonte.pausa else VERDE
    elif fonte.fix:
        dir_, corr = 'GPS . %d SAT' % fonte.sats, VERDE
    else:
        dir_, corr = 'BUSCANDO SAT', LARANJA
    c.text(dir_, W - 6 - len(dir_) * 8, 4, corr)
    c.hline(4, 14, W - 8, LINHA)

    # mapa
    espacado('MAPA', 8, 18, TXT)
    c.text(MAPA.upper()[:10], 118, 18, DIM)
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
    if rota:
        frac = est.get('s', 0) / (rota.total or 1)
        barra(8, 208, 150, frac, VERDE)
        c.text('%d%%' % int(frac * 100), 166, 206, DIM)
    else:
        c.text('sem rota', 8, 206, DIM)

    # painel da direita
    px = 212
    c.text(fonte.nome, px, 18, VERDE)
    c.text(fonte.desc if not isinstance(fonte, Simulacao) else 'Brasilia . DF', px, 27, DIM)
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
            c.text('> ' + dr.upper()[:11], px, 88, cor)
            c.text((rua_c or ' ')[:12], px, 98, DIM)
    else:
        c.text('sem rota' if fonte.fix else '--', px, 60, DIM)

    y = 114
    c.text('RUMO', px, y, TXT)
    pontos = ('N', 'NE', 'L', 'SE', 'S', 'SO', 'O', 'NO')
    c.text('%s %03d' % (pontos[int((fonte.rumo + 22.5) // 45) % 8], int(fonte.rumo)), px + 48, y, VERDE)
    y += 14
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
              ('HDOP', '%.1f' % fonte.hdop))
    for rot, val in linhas:
        c.text(rot, px, y, DIM)
        c.text(val, W - 6 - len(val) * 8, y, TXT)
        y += 10
    bat = ui.bateria_pct()
    c.text('Bateria', px, y + 4, DIM)
    c.text('%s' % ('%d%%' % bat if bat is not None else '--'), W - 6 - 32, y + 4, LARANJA)

    # rodape
    c.hline(4, 224, W - 8, LINHA)
    rod = 'ESC sai  +/- zoom  N mapa' + ('  ESP pausa' if isinstance(fonte, Simulacao) else '')
    c.text(rod, 6, 229, DIM)
    tm = time.localtime()
    c.text('%02d:%02d' % (tm[3], tm[4]), W - 46, 229, DIM)
    c.show()


# ---------------- arquivos ----------------
def pasta():
    for p in ((storage.MOUNT + '/mapas') if storage.mounted() else None, '/mapas'):
        if p:
            try:
                import os
                os.stat(p + '/' + MAPA + '.map')
                return p
            except OSError:
                pass
    return None


def carregar():
    p = pasta()
    if not p:
        return None, None
    mapa = Mapa(p + '/' + MAPA + '.map')
    rota = None
    try:
        with open(p + '/' + MAPA + '_rota.json') as f:
            rota = Rota(json.load(f), mapa.proj)
    except (OSError, ValueError, KeyError):
        pass
    return mapa, rota


# ---------------- laco principal ----------------
def navegar(fonte, mapa, rota):
    global c, mfb
    c = canvas.Canvas()
    mfb = framebuf.FrameBuffer(bytearray(MW * MH * 2), MW, MH, framebuf.RGB565)
    est = {'x': fonte.x, 'y': fonte.y, 'rumo': fonte.rumo, 'zoom': 2, 'norte': False, 'fix': fonte.fix,
           'dist': 0.0, 'media': 0.0, 'max': 0.0, 'tempo': 0, 'mov': 0, 's': 0.0, 'fora': 0, 'rua': ''}
    trilha = array('f')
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
            elif isinstance(fonte, Simulacao):
                if k == ' ':
                    fonte.pausa = not fonte.pausa
                elif k in ('up', 'right'):
                    fonte.mult = VEL_SIM[min(len(VEL_SIM) - 1, VEL_SIM.index(fonte.mult) + 1)]
                elif k in ('down', 'left'):
                    fonte.mult = VEL_SIM[max(0, VEL_SIM.index(fonte.mult) - 1)]

            t = time.ticks_ms()
            dt = time.ticks_diff(t, t0)
            t0 = t
            fonte.atualizar(dt)
            est['fix'] = fonte.fix
            if fonte.fix:
                est['x'], est['y'], est['rumo'] = fonte.x, fonte.y, fonte.rumo
            if fonte.fix and fonte.novo:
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
        ui.flush_keys()


def diagnostico(proj):
    """Mostra as frases NMEA que chegam: serve para conferir a ligacao do modulo."""
    try:
        g = GPS(proj)
    except Exception as e:
        ui.message('GPS', ['Nao abri a UART:', str(e)])
        return
    ui.screen('GPS: diagnostico', 'Esc volta', right=g.desc)
    try:
        while True:
            if ui.key_available() and ui.getkey() == 'esc':
                return
            g.atualizar()
            ui.text(0, 0, ui.pad('bytes %d  fix %s  sat %d  hdop %.1f' % (g.bytes, 'sim' if g.fix else 'nao',
                                                                          g.sats, g.hdop), ui.COLS))
            ui.text(0, 1, ui.pad('lat %s  lon %s' % ('%.5f' % g.lat if g.lat else '--',
                                                     '%.5f' % g.lon if g.lon else '--'), ui.COLS))
            ui.hline(1)
            for i in range(12):
                s = g.ultimas[i] if i < len(g.ultimas) else ''
                ui.text(0, 3 + i * 2, ui.pad(s, ui.COLS), ui.DIM if i < len(g.ultimas) - 1 else ui.FG)
            if not g.bytes:
                ui.text(0, 24, ui.pad('nada chegando: confira ' + ('SDA/SCL' if g.i2c else 'TX -> D6'), ui.COLS))
            time.sleep_ms(300)
    finally:
        g.fechar()


def run():
    ui.screen('GPS', 'aguarde')
    ui.text(0, 1, 'Carregando mapa de ' + MAPA + '...')
    try:
        mapa, rota = carregar()
    except Exception as e:
        ui.message('GPS', ['Erro lendo o mapa:', str(e)])
        return
    if not mapa:
        ui.message('GPS', ['Nao achei /sd/mapas/' + MAPA + '.map', '',
                           'No computador, rode:', 'python3 descktop/mapa_osm.py', '',
                           'e copie a pasta mapas/ para', 'o cartao SD.'])
        return
    sel = 0
    while True:
        itens = ['Simular passeio (' + MAPA + ')', 'Navegar com o GPS', 'Diagnostico do modulo', 'Voltar']
        i = ui.menu('GPS Bike', itens, sel=sel, spacing=2,
                    header='%d vias%s' % (len(mapa.vias), ', rota %.1f km' % (rota.total / 1000) if rota else ''))
        if i is None or i == 3:
            return
        sel = i
        try:
            if i == 0:
                if not rota:
                    ui.message('GPS', ['A simulacao precisa da rota:', MAPA + '_rota.json'])
                    continue
                rota.k = 0
                navegar(Simulacao(rota, mapa.proj), mapa, rota)
            elif i == 1:
                if rota:
                    rota.k = 0
                navegar(GPS(mapa.proj), mapa, rota)
            elif i == 2:
                diagnostico(mapa.proj)
        except MemoryError:
            ui.message('GPS', ['Sem memoria para o mapa.', 'Gere um mapa menor (--bbox).'])
