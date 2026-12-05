# player.py — tocador de musica do Mirim (arquivos WAV do cartao SD, saida I2S)
#
# Hardware: amplificador I2S MAX98357A (ou DAC PCM5102)
#   BCLK -> D1 (GPIO2)   LRC -> D6 (GPIO43)   DIN -> D7 (GPIO44)   VIN -> 5V   GND -> GND
#   (o RST do display passa a ficar ligado no 3V3; term.py ja esta com LCD_RES = None)
#
# Musicas: arquivos .wav em /sd ou /sd/musicas. PCM 16 bits, mono ou estereo, 8-48 kHz.
# Converter MP3 no PC (22050 Hz mono = leve para o cartao SD a 4 MHz e som bom na caixinha):
#   ffmpeg -i musica.mp3 -ar 22050 -ac 1 -sample_fmt s16 musica.wav
#   for f in *.mp3; do ffmpeg -i "$f" -ar 22050 -ac 1 -sample_fmt s16 "${f%.mp3}.wav"; done
#
# Teclas: Enter toca/pausa   <- -> anterior/proxima   ^ v volume   Esc volta ao menu

import os, time, struct
from machine import I2S, Pin
import ui, storage
import term as T
import micropython

PIN_BCLK, PIN_LRC, PIN_DIN = 2, 43, 44
PASTAS = [storage.MOUNT + '/musicas', storage.MOUNT]
CHUNK = 4096                       # bytes lidos do cartao por vez
VOLUMES = (0, 4, 3, 2, 1, 0)        # indice -> deslocamento de bits (0 = mudo tratado a parte)
NIVEIS = 5                         # volume de 1 (baixo) a 5 (maximo)


def listar():
    musicas = []
    for pasta in PASTAS:
        try:
            for n in sorted(os.listdir(pasta)):
                if n.lower().endswith('.wav'):
                    musicas.append(pasta + '/' + n)
        except OSError:
            pass
    return musicas


def cabecalho_wav(f):
    """Le o cabecalho RIFF e devolve (canais, taxa, bits, inicio_dados, tamanho_dados)."""
    riff = f.read(12)
    if riff[:4] != b'RIFF' or riff[8:12] != b'WAVE':
        raise ValueError('nao e WAV')
    canais = taxa = bits = None
    while True:
        h = f.read(8)
        if len(h) < 8:
            raise ValueError('WAV sem bloco data')
        tag, tam = h[:4], struct.unpack('<I', h[4:8])[0]
        if tag == b'fmt ':
            fmt = f.read(tam)
            canais, taxa = struct.unpack('<HI', fmt[2:8])
            bits = struct.unpack('<H', fmt[14:16])[0]
        elif tag == b'data':
            return canais, taxa, bits, f.tell(), tam
        else:
            f.seek(tam + (tam & 1), 1)


@micropython.viper
def atenuar(buf: ptr16, n: int, shift: int):
    # divide cada amostra de 16 bits por 2**shift (volume), direto no buffer
    for i in range(n):
        v = int(buf[i])
        if v >= 32768:
            v -= 65536
        buf[i] = (v >> shift) & 0xFFFF


class Player:
    def __init__(self):
        self.lista = listar()
        self.idx = 0
        self.vol = 3
        self.i2s = None
        self.f = None
        self.tocando = False
        self.pausado = False
        self.pos = self.tam = 0
        self.taxa = 0
        self.buf = bytearray(CHUNK)
        self.mv = memoryview(self.buf)

    # ---------- I2S ----------
    def abrir_i2s(self, canais, taxa, bits):
        self.fechar_i2s()
        self.i2s = I2S(0, sck=Pin(PIN_BCLK), ws=Pin(PIN_LRC), sd=Pin(PIN_DIN),
                       mode=I2S.TX, bits=bits, format=I2S.STEREO if canais == 2 else I2S.MONO,
                       rate=taxa, ibuf=CHUNK * 4)

    def fechar_i2s(self):
        if self.i2s:
            self.i2s.deinit()
            self.i2s = None

    # ---------- controle ----------
    def abrir(self, i):
        self.parar()
        if not self.lista:
            return False
        self.idx = i % len(self.lista)
        try:
            self.f = open(self.lista[self.idx], 'rb')
            canais, taxa, bits, inicio, tam = cabecalho_wav(self.f)
            if bits != 16:
                raise ValueError('so WAV de 16 bits')
            self.f.seek(inicio)
            self.pos, self.tam, self.taxa = 0, tam, taxa
            self.bytes_por_seg = taxa * canais * 2
            self.abrir_i2s(canais, taxa, bits)
            self.tocando, self.pausado = True, False
            self.erro = ''
            return True
        except Exception as e:
            self.erro = str(e)
            self.parar()
            return False

    def parar(self):
        self.tocando = self.pausado = False
        if self.f:
            self.f.close()
            self.f = None
        self.fechar_i2s()

    def passo(self):
        """Toca um pedaco; devolve False quando a musica acabou."""
        n = self.f.readinto(self.mv)
        if n <= 0 or self.pos >= self.tam:
            return False
        if self.pos + n > self.tam:
            n = self.tam - self.pos
        if self.vol < NIVEIS:
            atenuar(self.mv, n // 2, NIVEIS - self.vol)
        self.i2s.write(self.mv[:n])
        self.pos += n
        return True

    # ---------- tela ----------
    def nome(self, i):
        return self.lista[i].rsplit('/', 1)[-1][:-4]

    def desenhar_tudo(self):
        ui.screen('Musica', 'Enter toca/pausa  <> troca  ^v vol  Esc')
        if not self.lista:
            ui.text(0, 2, 'Nenhum .wav no cartao SD.')
            ui.text(0, 4, 'Coloque arquivos em /sd/musicas')
            ui.text(0, 5, '(16 bits; veja o topo de player.py')
            ui.text(0, 6, ' para converter MP3 com ffmpeg).')
            return
        self.desenhar_lista()
        self.desenhar_status()

    def desenhar_lista(self):
        top = max(0, min(self.idx - 4, len(self.lista) - 9))
        for r in range(9):
            i = top + r
            if i < len(self.lista):
                s = ('> ' if i == self.idx else '  ') + self.nome(i)
                ui.text(0, 1 + r, ui.pad(s, ui.COLS), ui.BG if i == self.idx else ui.FG,
                        ui.FG if i == self.idx else ui.BG)
            else:
                ui.text(0, 1 + r, ' ' * ui.COLS)

    def desenhar_status(self):
        r = 12
        ui.hline(r - 1)
        estado = 'Pausado' if self.pausado else ('Tocando' if self.tocando else 'Parado')
        ui.text(0, r, ui.pad(estado + ': ' + (self.nome(self.idx) if self.lista else ''), ui.COLS))
        # volume
        ui.text(0, r + 2, 'Volume ' + '#' * self.vol + '.' * (NIVEIS - self.vol))
        self.desenhar_progresso()

    def desenhar_progresso(self):
        r = 15
        d = T.LCD
        x, y, w = ui.X0, ui.Y0 + r * 8, (ui.COLS - 10) * 8
        d.fill_rect(x, y, w, 8, ui.DIM)
        if self.tam:
            d.fill_rect(x, y, w * self.pos // self.tam, 8, ui.FG)
            seg = self.pos // self.bytes_por_seg
            tot = self.tam // self.bytes_por_seg
            ui.text(ui.COLS - 9, r, '%d:%02d/%d:%02d' % (seg // 60, seg % 60, tot // 60, tot % 60))
        if getattr(self, 'erro', ''):
            ui.text(0, r + 2, ui.pad('Erro: ' + self.erro, ui.COLS))

    # ---------- laco ----------
    def run(self):
        self.desenhar_tudo()
        ultimo = time.ticks_ms()
        while True:
            if self.tocando and not self.pausado:
                if not self.passo():                     # acabou: proxima
                    self.abrir(self.idx + 1)
                    self.desenhar_lista(); self.desenhar_status()
                if time.ticks_diff(time.ticks_ms(), ultimo) > 1000:
                    self.desenhar_progresso(); ultimo = time.ticks_ms()
                if not ui.key_available():
                    continue
            k = ui.getkey()
            if k == 'esc':
                self.parar()
                return
            if not self.lista:
                continue
            if k == 'enter':
                if self.tocando:
                    self.pausado = not self.pausado
                else:
                    self.abrir(self.idx)
            elif k == 'right':
                self.abrir(self.idx + 1); self.desenhar_lista()
            elif k == 'left':
                self.abrir(self.idx - 1); self.desenhar_lista()
            elif k == 'down' and not self.tocando:
                self.idx = (self.idx + 1) % len(self.lista); self.desenhar_lista()
            elif k == 'up' and not self.tocando:
                self.idx = (self.idx - 1) % len(self.lista); self.desenhar_lista()
            elif k == 'up':
                self.vol = min(NIVEIS, self.vol + 1)
            elif k == 'down':
                self.vol = max(1, self.vol - 1)
            self.desenhar_status()


def run():
    if not storage.mounted():
        ui.message('Musica', ['Cartao SD nao montado.', '', 'Monte em Cartao SD e tente de novo.'])
        return
    Player().run()