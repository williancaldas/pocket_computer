# matrix.py — chuva de caracteres estilo Matrix, com framebuffer de tela inteira (canvas.py)
# Qualquer tecla sai.

import ui, random, canvas

c = canvas.Canvas()
W, H = c.w, c.h
COLS, ROWS = W // 8, H // 8           # fonte 8x8: 40 colunas x 30 linhas

CABECA = c.rgb(200, 255, 200)
VERDES = [c.rgb(0, 255, 70), c.rgb(0, 200, 55), c.rgb(0, 150, 45), c.rgb(0, 110, 35),
          c.rgb(0, 80, 28), c.rgb(0, 60, 22), c.rgb(0, 40, 16), c.rgb(0, 25, 10)]
NV = len(VERDES)
CHARS = '0123456789ABCDEFabcdef<>[]{}/\\|=+-*%$#@!?'
NC = len(CHARS)

# cada coluna: [linha da cabeca, comprimento do rastro, velocidade, caracteres do rastro]
gotas = []
for i in range(COLS):
    comp = random.randint(4, 14)
    gotas.append([random.randint(-ROWS, 0), comp, random.randint(1, 3),
                  [CHARS[random.randint(0, NC - 1)] for _ in range(comp)]])


def quadro(n):
    c.fill(0)
    for col in range(COLS):
        g = gotas[col]
        y, comp, vel, chars = g
        if n % vel == 0:
            g[0] = y = y + 1
            chars.insert(0, CHARS[random.randint(0, NC - 1)])   # caractere novo na cabeca
            chars.pop()
            if y - comp > ROWS:                                  # saiu da tela: nova gota
                g[0] = random.randint(-10, 0)
                g[1] = random.randint(4, 14)
                g[2] = random.randint(1, 3)
                g[3] = [CHARS[random.randint(0, NC - 1)] for _ in range(g[1])]
                continue
        x = col * 8
        for i in range(comp):
            r = y - i
            if r < 0:
                break
            if r < ROWS:
                cor = CABECA if i == 0 else VERDES[min((i - 1) * NV // max(1, comp - 1), NV - 1)]
                c.text(chars[i], x, r * 8, cor)


n = 0
while not ui.key_available():
    quadro(n)
    c.show()
    n += 1

ui.flush_keys()
print('%.1f fps' % c.fps())