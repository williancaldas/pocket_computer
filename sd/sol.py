# desenho.py — cena desenhada na tela do Mirim: montanhas, sol, casa e estrelas
# Mostra como usar LCD.fill_rect() e LCD.text() para compor uma imagem.
# Esc ou Enter volta ao menu.

import term, ui, random

d = term.LCD
W, H = term.W, term.H

# cores RGB565 (5 bits R, 6 bits G, 5 bits B)
def rgb(r, g, b):
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)

CEU_NOITE = rgb(10, 10, 40)
CEU_HORIZ = rgb(90, 40, 80)
SOL = rgb(255, 170, 40)
MONTE_LONGE = rgb(40, 50, 90)
MONTE_PERTO = rgb(25, 35, 60)
CHAO = rgb(20, 70, 30)
CASA = rgb(150, 90, 50)
TELHADO = rgb(120, 30, 30)
JANELA = rgb(255, 230, 120)
BRANCO = 0xFFFF


def ceu():
    # degradê vertical simples: 8 faixas da noite ao horizonte
    faixas = 8
    for i in range(faixas):
        t = i / (faixas - 1)
        r = int(10 + (90 - 10) * t)
        g = int(10 + (40 - 10) * t)
        b = int(40 + (80 - 40) * t)
        d.fill_rect(0, i * H // faixas, W, H // faixas + 1, rgb(r, g, b))


def circulo(cx, cy, raio, cor):
    # círculo preenchido por linhas horizontais
    for dy in range(-raio, raio + 1):
        dx = int((raio * raio - dy * dy) ** 0.5)
        d.fill_rect(cx - dx, cy + dy, 2 * dx + 1, 1, cor)


def montanha(cx, base, altura, largura, cor):
    # triângulo preenchido, linha a linha
    for y in range(1, altura + 1):
        w = max(1, largura * y // altura)
        d.fill_rect(cx - w // 2, base - altura + y, w, 1, cor)


def estrelas(n):
    for _ in range(n):
        x = random.randint(2, W - 3)
        y = random.randint(2, H // 2)
        d.fill_rect(x, y, 1, 1, BRANCO)
    # algumas maiores
    for _ in range(6):
        x = random.randint(4, W - 5)
        y = random.randint(4, H // 3)
        d.fill_rect(x - 1, y, 3, 1, BRANCO)
        d.fill_rect(x, y - 1, 1, 3, BRANCO)


def casa(x, y):
    d.fill_rect(x, y, 40, 28, CASA)                 # paredes
    for i in range(14):                             # telhado (triângulo)
        d.fill_rect(x - 4 + i * 2, y - 14 + i, 48 - i * 4, 1, TELHADO)
    d.fill_rect(x + 6, y + 8, 8, 8, JANELA)         # janelas
    d.fill_rect(x + 26, y + 8, 8, 8, JANELA)
    d.fill_rect(x + 16, y + 14, 8, 14, rgb(60, 30, 10))   # porta
    # fumaça
    for i in range(4):
        d.fill_rect(x + 32 + i * 2, y - 20 - i * 5, 3, 3, rgb(160, 160, 160))


def arvore(x, y):
    d.fill_rect(x + 3, y - 8, 4, 10, rgb(80, 50, 20))
    for i in range(3):
        montanha(x + 5, y - 6 - i * 6, 10, 16 - i * 3, rgb(20, 90 + i * 20, 30))


def desenhar():
    ceu()
    estrelas(60)
    circulo(250, 70, 22, SOL)
    circulo(250, 70, 18, rgb(255, 210, 90))
    montanha(60, 190, 110, 200, MONTE_LONGE)
    montanha(200, 190, 130, 240, MONTE_LONGE)
    montanha(300, 190, 90, 180, MONTE_LONGE)
    montanha(120, 200, 80, 180, MONTE_PERTO)
    montanha(260, 200, 70, 160, MONTE_PERTO)
    d.fill_rect(0, 195, W, H - 195, CHAO)
    casa(60, 180)
    arvore(140, 205)
    arvore(230, 210)
    arvore(290, 200)
    d.text(8, H - 12, 'Mirim pocket computer', rgb(200, 255, 200), CHAO)


desenhar()
while ui.getkey() not in ('enter', 'esc'):
    pass