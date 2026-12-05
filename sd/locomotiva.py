# trem.py — o trenzinho do terminal, versao Mirim
# Uma locomotiva a vapor em ASCII atravessa a tela da direita para a esquerda,
# com rodas girando, fumaca subindo e dois vagoes. Como no sl do Linux,
# nao da para interromper: espere o trem passar. (Ok, qualquer tecla interrompe.)

import term, ui, time

d = term.LCD
W, H = term.W, term.H
COLS, ROWS = W // 8, H // 8

def rgb(r, g, b):
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)

PRETO = 0x0000
CORPO = rgb(0, 255, 100)
RODAS = rgb(255, 200, 60)
FUMACA = rgb(160, 160, 160)
TRILHO = rgb(0, 120, 60)

# dois quadros da locomotiva + vagoes: a diferenca esta nas rodas (O / o)
TREM = [
[
r"      ====        ________                ___________ ",
r"  _D _|  |_______/        \__I_I_____===__|_________| ",
r"   |(_)---  |   H\________/ |   |        =|___ ___|   ",
r"   /     |  |   H  |  |     |   |         ||_| |_||   ",
r"  |      |  |   H  |__--------------------| [___] |   ",
r"  | ________|___H__/__|_____/[][]~\_______|       |   ",
r"  |/ |   |-----------I_____I [][] []  D   |=======|__ ",
r"__/ =| o |=-~~\  /~~\  /~~\  /~~\ ____Y___________|__ ",
r" |/-=|___|=    ||    ||    ||    |_____/~\___/        ",
r"  \_/      \O=====O=====O=====O_/      \_/            ",
],
[
r"      ====        ________                ___________ ",
r"  _D _|  |_______/        \__I_I_____===__|_________| ",
r"   |(_)---  |   H\________/ |   |        =|___ ___|   ",
r"   /     |  |   H  |  |     |   |         ||_| |_||   ",
r"  |      |  |   H  |__--------------------| [___] |   ",
r"  | ________|___H__/__|_____/[][]~\_______|       |   ",
r"  |/ |   |-----------I_____I [][] []  D   |=======|__ ",
r"__/ =| o |=-~O=\  /O=\  /O=\  /O=\ ____Y___________|__",
r" |/-=|___|=    ||    ||    ||    |_____/~\___/        ",
r"  \_/      \_====_====_====_===_/      \_/            ",
],
]
VAGAO = [
r"  _______________________ ",
r" |  ___ ___ ___ ___ ___  |",
r" |  |_| |_| |_| |_| |_|  |",
r" |_______________________|",
r"   (O)   (O)     (O)   (O)",
]
VAGAO2 = [
r"  _______________________ ",
r" |  ___ ___ ___ ___ ___  |",
r" |  |_| |_| |_| |_| |_|  |",
r" |_______________________|",
r"   (o)   (o)     (o)   (o)",
]
FUMACAS = ['(  )', '( )', '()', 'o', '.']

ALT = len(TREM[0])
LARG = len(TREM[0][0])
LV = len(VAGAO[0])
TOTAL = LARG + 2 * LV + 2          # comprimento do comboio inteiro
LINHA_TOPO = ROWS - ALT - 4        # linha de texto onde comeca a locomotiva
TRILHO_Y = (LINHA_TOPO + ALT) * 8  # pixel do trilho


def linha_comboio(quadro, r):
    """Linha r do comboio inteiro (locomotiva + 2 vagoes), com o mesmo comprimento sempre."""
    s = TREM[quadro][r]
    vr = r - (ALT - len(VAGAO))
    v = (VAGAO if quadro == 0 else VAGAO2)[vr] if 0 <= vr < len(VAGAO) else ' ' * LV
    return s + ' ' + v + ' ' + v


def desenhar(x, quadro, n):
    """x = coluna onde comeca o comboio (pode ser negativa ou maior que COLS)."""
    for r in range(ALT):
        s = linha_comboio(quadro, r)
        # recorte visivel desta linha
        inicio = max(0, -x)
        fim = min(len(s), COLS - x)
        vis = s[inicio:fim] if inicio < fim else ''
        col0 = max(0, x)
        # preenche com espacos a esquerda e a direita para apagar o rastro
        linha = ' ' * col0 + vis
        linha = linha + ' ' * (COLS - len(linha))
        cor = RODAS if r >= ALT - 1 else CORPO
        d.text(0, (LINHA_TOPO + r) * 8, linha[:COLS], cor, PRETO)
    # fumaca: sobe e deriva para a direita a partir da chamine (coluna x+7)
    for i in range(4):
        linha = LINHA_TOPO - 1 - i
        if linha < 0:
            continue
        puff = FUMACAS[min(i + (n // 2) % 2, len(FUMACAS) - 1)]
        cx = x + 7 + i * 2 + (n % 3)
        texto = ' ' * COLS
        if 0 <= cx < COLS - len(puff):
            texto = ' ' * cx + puff + ' ' * (COLS - cx - len(puff))
        d.text(0, linha * 8, texto, FUMACA, PRETO)


def trilho():
    d.fill_rect(0, TRILHO_Y + 2, W, 2, TRILHO)
    for x in range(0, W, 12):
        d.fill_rect(x, TRILHO_Y + 4, 6, 2, TRILHO)


d.fill_rect(0, 0, W, H, PRETO)
trilho()
d.text(8, 8, 'Mirim Express', CORPO, PRETO)

x = COLS                       # comeca fora da tela, a direita
n = 0
while x > -TOTAL:
    desenhar(x, n % 2, n)
    x -= 1
    n += 1
    time.sleep_ms(40)
    if ui.key_available():     # Esc (ou qualquer tecla) interrompe
        ui.flush_keys()
        break

d.fill_rect(0, 0, W, H, PRETO)
d.text(8, H // 2 - 4, 'O trem passou. Enter volta.', CORPO, PRETO)
while ui.getkey() not in ('enter', 'esc'):
    pass