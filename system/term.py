# term.py — driver ST7789 + terminal de texto + CardKB + redirecionamento do REPL
# Hardware: Seeed XIAO ESP32-S3, display GMT020-02-7P (ST7789V, 240x320, com CS),
#           M5Stack CardKB (I2C 0x5F).

import io, os, time, framebuf
from machine import Pin, SPI, SoftSPI, I2C, Timer
import tema

# ---------------- pinos (numeração GPIO do XIAO ESP32-S3) ----------------
LCD_SCK, LCD_MOSI = 7, 8            # D8, D9 (placa face simples)
LCD_RES, LCD_DC, LCD_CS = None, 3, 4  # D1 (None = RST ligado no 3V3; D1 fica livre p/ audio), D2, D3
LCD_BAUD = 20_000_000               # 40_000_000 costuma funcionar; se aparecer lixo, baixe para 10/4 MHz
LCD_SOFTSPI = False
KB_SDA, KB_SCL = 6, 5               # D5, D4 (Grove)
KB_ADDR = 0x5F

W, H = 320, 240                     # paisagem
SCALE = 1                           # 1 = fonte 8x8 (40x30 chars), 2 = 16x16 (20x15)
CW = CH = 8 * SCALE
COLS, ROWS = W // CW, H // CH

# ---------------- cores (RGB565) ----------------
FG, BG = tema.TXT, tema.FUNDO       # texto comum / fundo (as outras cores estao no tema.py)
ACCENT = tema.SEL                   # fundo das faixas
DIM = tema.DIM                      # rotulos e detalhes
WHITE, BLACK = 0xFFFF, 0x0000

_luts = {}

def lut(fg, bg, scale=1):
    """Tabela: 1 byte de bitmap mono (8 px) -> 8*scale pixels RGB565 big-endian."""
    key = (fg, bg, scale)
    t = _luts.get(key)
    if t is None:
        f = fg.to_bytes(2, 'big'); b = bg.to_bytes(2, 'big')
        t = []
        for v in range(256):
            row = bytearray()
            for bit in range(7, -1, -1):
                row += (f if (v >> bit) & 1 else b) * scale
            t.append(bytes(row))
        _luts[key] = t
    return t

TERM = None                         # instância do Terminal (preenchida por start)
KB = None                           # instância do CardKB
LCD = None                          # instância do ST7789


# ---------------- driver ST7789 ----------------
class ST7789:
    def __init__(self):
        if LCD_SOFTSPI:
            self.spi = SoftSPI(baudrate=LCD_BAUD, polarity=0, phase=0,
                               sck=Pin(LCD_SCK), mosi=Pin(LCD_MOSI), miso=Pin(44))
        else:
            self.spi = SPI(1, baudrate=LCD_BAUD, polarity=0, phase=0,
                           sck=Pin(LCD_SCK), mosi=Pin(LCD_MOSI))
        self.dc = Pin(LCD_DC, Pin.OUT)
        self.cs = Pin(LCD_CS, Pin.OUT, value=1)
        self.aviso = None          # texto do aviso de tarefa (faixa piscando no topo), ou None
        self._aviso_t = 0
        self._no_aviso = False
        self.usando = False        # True no meio de um desenho ou do cartao SD (mesmos fios)
        self.anima = None          # tela de espera aberta (espera.py), ou None
        if LCD_RES is not None:                  # reset por hardware, se o pino existir
            rst = Pin(LCD_RES, Pin.OUT)
            rst(1); time.sleep_ms(50)
            rst(0); time.sleep_ms(100); rst(1); time.sleep_ms(200)
        else:
            time.sleep_ms(120)
        self.cmd(0x01); time.sleep_ms(150)   # SWRESET
        self.cmd(0x11); time.sleep_ms(120)   # SLPOUT
        self.cmd(0x3A, b'\x55')              # 16 bpp
        self.cmd(0x36, b'\x60')              # MADCTL paisagem (0xA0 espelha; bit 0x08 = BGR)
        self.cmd(0x21)                       # INVON (IPS)
        self.cmd(0x13)                       # NORON
        self.cmd(0x29)                       # DISPON
        self._mono = bytearray(COLS * 8)     # bitmap de uma linha de texto (reutilizado)
        self._bufs = {}                      # buffers RGB por tamanho (reutilizados)
        self._glyphs = {}                    # cache: (char, fg, bg, scale) -> pixels prontos
        self.fill_rect(0, 0, W, H, BG)

    def cmd(self, c, data=None):
        self.cs(0)
        self.dc(0); self.spi.write(bytes([c]))
        if data:
            self.dc(1); self.spi.write(data)
        self.cs(1)

    def window(self, x, y, w, h):
        x1, y1 = x + w - 1, y + h - 1
        self.cmd(0x2A, bytes([x >> 8, x & 0xFF, x1 >> 8, x1 & 0xFF]))
        self.cmd(0x2B, bytes([y >> 8, y & 0xFF, y1 >> 8, y1 & 0xFF]))
        self.cmd(0x2C)

    def blit(self, x, y, w, h, buf):
        u = self.usando; self.usando = True
        self.window(x, y, w, h)
        self.cs(0); self.dc(1); self.spi.write(buf); self.cs(1)
        self._mostrar_aviso()
        self.usando = u

    def _mostrar_aviso(self):
        """Se ha um aviso de tarefa, redesenha a faixa no topo (piscando) depois de cada operacao
        de desenho, no maximo a cada 400 ms — assim ela fica visivel por cima de qualquer programa."""
        if self.aviso is None or self._no_aviso:
            return
        t = time.ticks_ms()
        if time.ticks_diff(t, self._aviso_t) < 400:
            return
        self._aviso_t = t
        self._no_aviso = True
        try:
            s = self.aviso[:30]
            x = W - len(s) * 8 - 8
            inv = (t // 400) % 2 == 0
            self.text(x, 3, s, BG if inv else tema.LARANJA, tema.LARANJA if inv else BG)
        finally:
            self._no_aviso = False

    def fill_rect(self, x, y, w, h, color):
        if w <= 0 or h <= 0:
            return
        u = self.usando; self.usando = True
        self.window(x, y, w, h)
        rows = max(1, 4096 // (w * 2))
        chunk = color.to_bytes(2, 'big') * (w * rows)
        self.cs(0); self.dc(1)
        left = h
        while left > 0:
            n = min(rows, left)
            self.spi.write(chunk if n == rows else chunk[:w * 2 * n])
            left -= n
        self.cs(1)
        self._mostrar_aviso()
        self.usando = u

    def bitmap(self, x, y, w, h, data, fg=FG, bg=BG):
        """Desenha um bitmap 1 bpp (MONO_HLSB, linhas de w/8 bytes) na posição em pixels."""
        t = lut(fg, bg, 1)
        bpr = w // 8
        rowlen = w * 2
        buf = bytearray(rowlen * 8)        # 8 linhas por vez
        mv = memoryview(buf)
        u = self.usando; self.usando = True
        self.window(x, y, w, h)
        self.cs(0); self.dc(1)
        for y0 in range(0, h, 8):
            n = min(8, h - y0)
            for r in range(n):
                off = (y0 + r) * bpr
                mv[r * rowlen:(r + 1) * rowlen] = b''.join([t[b] for b in data[off:off + bpr]])
            self.spi.write(mv[:n * rowlen])
        self.cs(1)
        self._mostrar_aviso()
        self.usando = u

    def text(self, x, y, s, fg=FG, bg=BG, scale=1):
        """Escreve s (ASCII) na posição em pixels, fonte 8x8 vezes scale."""
        n = len(s)
        if n == 0:
            return
        if n * 8 * scale > W - x:
            n = max(0, (W - x) // (8 * scale)); s = s[:n]
            if n == 0:
                return
        u = self.usando; self.usando = True        # os buffers abaixo sao reaproveitados
        mono = memoryview(self._mono)[:n * 8]
        fb = framebuf.FrameBuffer(mono, n * 8, 8, framebuf.MONO_HLSB)
        fb.fill(0); fb.text(s, 0, 0, 1)
        t = lut(fg, bg, scale)
        rowlen = n * 8 * scale * 2
        size = rowlen * 8 * scale
        buf = self._bufs.get(size)
        if buf is None:
            buf = self._bufs[size] = bytearray(size)
        mv = memoryview(buf)
        for r in range(8):
            rb = b''.join([t[b] for b in mono[r * n:(r + 1) * n]])
            for k in range(scale):
                off = (r * scale + k) * rowlen
                mv[off:off + rowlen] = rb
        self.blit(x, y, n * 8 * scale, 8 * scale, buf)
        self.usando = u

    def char(self, x, y, ch, fg=FG, bg=BG, scale=1):
        """Um caractere, com cache: ideal para animacoes que mudam poucas celulas."""
        key = (ch, fg, bg, scale)
        buf = self._glyphs.get(key)
        if buf is None:
            mono = bytearray(8)
            fb = framebuf.FrameBuffer(mono, 8, 8, framebuf.MONO_HLSB)
            fb.text(ch, 0, 0, 1)
            t = lut(fg, bg, scale)
            buf = b''.join([t[mono[r]] for r in range(8) for _ in range(scale)])
            if len(self._glyphs) > 600:      # nao deixa o cache crescer sem limite
                self._glyphs.clear()
            self._glyphs[key] = buf
        self.blit(x, y, 8 * scale, 8 * scale, buf)


# ---------------- terminal de texto (REPL) ----------------
class Terminal:
    def __init__(self, lcd):
        self.lcd = lcd
        self.lines = [bytearray(b' ' * COLS) for _ in range(ROWS)]
        self.row = self.col = 0
        self.esc = None
        self.clear()

    def draw(self, r):
        s = self.lines[r].decode()
        self.lcd.text(0, r * CH, s, FG, BG, SCALE)
        if r == self.row and self.col < COLS:          # cursor em vídeo reverso
            self.lcd.text(self.col * CW, r * CH, s[self.col], BG, tema.VERDE, SCALE)

    def set_line(self, r, s):
        b = s.encode()[:COLS]
        self.lines[r][:] = b + b' ' * (COLS - len(b))
        self.draw(r)

    def clear(self):
        for r in range(ROWS):
            self.lines[r][:] = b' ' * COLS
        self.row = self.col = 0
        self.esc = None
        self.lcd.fill_rect(0, 0, W, H, BG)
        self.draw(0)

    def scroll(self):
        self.lines.pop(0)
        self.lines.append(bytearray(b' ' * COLS))
        for r in range(ROWS):
            self.draw(r)

    def write(self, data):
        dirty = {self.row}
        for b in data:
            if self.esc is not None:
                self.esc.append(b)
                if 0x40 <= b <= 0x7E and b != 0x5B:
                    if b == 0x4B:                       # ESC[K
                        self.lines[self.row][self.col:] = b' ' * (COLS - self.col)
                    self.esc = None
                continue
            if b == 0x1B:
                self.esc = bytearray()
            elif b == 10:
                self.row += 1; self.col = 0
            elif b == 13:
                self.col = 0
            elif b == 8:
                self.col = max(0, self.col - 1)
            elif 32 <= b < 127:
                self.lines[self.row][self.col] = b
                self.col += 1
                if self.col >= COLS:
                    self.col = 0; self.row += 1
            if self.row >= ROWS:
                self.row = ROWS - 1
                self.scroll()
                dirty = set()
            dirty.add(self.row)
        for r in dirty:
            self.draw(r)
        return len(data)


# ---------------- CardKB ----------------
_ARROWS = {0xB5: b'\x1b[A', 0xB6: b'\x1b[B', 0xB7: b'\x1b[C', 0xB4: b'\x1b[D'}

PANIC_PRESSES = 3                   # Esc N vezes...
PANIC_WINDOW_MS = 1500              # ...dentro deste tempo = interrompe o programa

class I2CLock:
    """Enquanto travado, o timer do CardKB nao toca no barramento."""
    def __init__(self):
        self.busy = False
    def acquire(self):
        self.busy = True
    def release(self):
        self.busy = False

I2C_LOCK = I2CLock()

class CardKB:
    def __init__(self):
        self.i2c = I2C(0, sda=Pin(KB_SDA), scl=Pin(KB_SCL), freq=100_000)
        self.queue = bytearray()
        self.panic_enabled = False  # ligado por edit.run_file enquanto um programa roda
        self._esc_times = []
        self.timer = Timer(0)
        self.timer.init(period=30, mode=Timer.PERIODIC, callback=self.poll)

    def poll(self, t):
        if I2C_LOCK.busy:
            return
        try:
            k = self.i2c.readfrom(KB_ADDR, 1)[0]
        except OSError:
            return
        if k == 0:
            return
        if self.panic_enabled and k == 0x1B:
            now = time.ticks_ms()
            self._esc_times = [x for x in self._esc_times
                               if time.ticks_diff(now, x) < PANIC_WINDOW_MS] + [now]
            if len(self._esc_times) >= PANIC_PRESSES:
                self._esc_times = []
                self.queue += b'\x03'          # Ctrl+C -> KeyboardInterrupt no programa
                os.dupterm_notify(None)
                return
        self.queue += _ARROWS.get(k, bytes([k]))
        os.dupterm_notify(None)


# ---------------- stream do dupterm ----------------
class Console(io.IOBase):
    def __init__(self, term, kb):
        self.term, self.kb = term, kb

    def write(self, data):
        return self.term.write(data)

    def readinto(self, buf):
        q = self.kb.queue
        if not q:
            return None
        n = min(len(buf), len(q))
        for i in range(n):
            buf[i] = q[i]
        self.kb.queue = q[n:]
        return n

    def ioctl(self, req, arg):
        if req == 3:
            return 1 if self.kb.queue else 0
        return 0


def start(boot_delay_ms=800):
    global TERM, KB, LCD
    time.sleep_ms(boot_delay_ms)
    LCD = ST7789()
    TERM = Terminal(LCD)
    KB = CardKB()
    con = Console(TERM, KB)
    os.dupterm(con)
    return con


if __name__ == "__main__":
    start()
    print("MicroPython no XIAO ESP32-S3 + CardKB")