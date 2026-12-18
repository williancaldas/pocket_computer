# canvas.py — framebuffer de tela inteira para animacoes e jogos no Mirim
#
# Uso minimo:
#     import canvas
#     c = canvas.Canvas()                 # buffer 320x240 na PSRAM (150 KB)
#     c.fill(0); c.text('ola', 10, 10, c.rgb(0, 255, 0)); c.ellipse(100, 100, 20, 20, c.rgb(255, 0, 0), True)
#     c.show()                            # manda o quadro inteiro para o display numa transacao
#
# Metodos de desenho (todos em C, do framebuf): fill, pixel, hline, vline, line, rect, fill_rect,
# ellipse, poly, text (fonte 8x8), blit (outro FrameBuffer), scroll. Cores: use c.rgb(r, g, b).
# c.fps() devolve os quadros por segundo desde o ultimo show().

import framebuf, time
import term

W, H = term.W, term.H


def rgb(r, g, b):
    """RGB (0-255) -> cor RGB565 com os bytes trocados, pronta para o framebuf do Canvas
    (o framebuf grava little-endian e o display le big-endian)."""
    c = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
    return ((c & 0xFF) << 8) | (c >> 8)


class Canvas(framebuf.FrameBuffer):
    def __init__(self, w=W, h=H):
        self.w, self.h = w, h
        self.buf = bytearray(w * h * 2)
        super().__init__(self.buf, w, h, framebuf.RGB565)
        self._t = time.ticks_ms()
        self._fps = 0.0

    rgb = staticmethod(rgb)

    def show(self, x=0, y=0):
        """Envia o buffer inteiro para o display, com o canto superior esquerdo em (x, y)."""
        a = term.LCD.anima
        if a:
            a.fim()                          # acabou a tela de espera (espera.py)
        term.LCD.blit(x, y, self.w, self.h, self.buf)
        t = time.ticks_ms()
        dt = time.ticks_diff(t, self._t)
        self._t = t
        if dt > 0:
            self._fps = 0.9 * self._fps + 0.1 * (1000 / dt)

    def fps(self):
        return self._fps

    def text2(self, s, x, y, c, scale=2):
        """Texto ampliado (fonte 8x8 vezes scale), desenhado pixel a pixel: use com moderacao."""
        tmp = framebuf.FrameBuffer(bytearray(len(s) * 8), len(s) * 8, 8, framebuf.MONO_HLSB)
        tmp.text(s, 0, 0, 1)
        for yy in range(8):
            for xx in range(len(s) * 8):
                if tmp.pixel(xx, yy):
                    self.rect(x + xx * scale, y + yy * scale, scale, scale, c, True)