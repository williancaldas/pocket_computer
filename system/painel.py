# painel.py — telas no estilo painel (fundo escuro, moldura fina, numeros grandes em blocos e barras)
#
#     import painel as P
#     P.moldura('SOS DF', 'ONLINE', rodape='setas  Enter  Esc')    # topo e rodape
#     P.quadro(8, 28, 194, 132); P.digitos('030', 8, 180, P.VERDE); P.barra(212, 60, 100, 0.4, P.LARANJA)
#     P.mostra()
#
# Um Canvas so (150 KB) serve para todas as telas do app; solte com P.soltar() antes de abrir outro app de
# tela cheia (o mapa do GPS). As cores sao do Canvas: no ui.text elas saem trocadas.

import canvas, ui

W, H = canvas.W, canvas.H
rgb = canvas.rgb
FUNDO = rgb(9, 17, 19)
FUNDO_Q = rgb(6, 13, 15)
GRADE = rgb(28, 44, 46)
LINHA = rgb(38, 58, 60)
TXT = rgb(196, 214, 212)
DIM = rgb(105, 128, 128)
CINZA = rgb(84, 106, 108)
VERDE = rgb(72, 214, 150)
VERDE_ESC = rgb(30, 104, 76)
SEL = rgb(16, 44, 36)
BRANCO = rgb(232, 248, 242)
LARANJA = rgb(240, 182, 92)
AMARELO = rgb(250, 220, 70)
VERMELHO = rgb(236, 96, 80)
AZUL = rgb(90, 176, 224)
GRAVIDADE = (VERDE, AMARELO, LARANJA, VERMELHO)
DX, DL = 212, 102                                      # painel da direita: onde comeca e a largura (12 letras)

DIG = {'0': '111101101101111', '1': '010110010010111', '2': '111001111100111', '3': '111001111001111',
       '4': '101101111001001', '5': '111100111001111', '6': '111100111101111', '7': '111001001001001',
       '8': '111101111101111', '9': '111101111001111', '-': '000000111000000', '+': '000010111010000',
       '%': '101001010100101', '.': '000000000000010'}

c = None


def abrir():
    global c
    if c is None:
        c = canvas.Canvas()
    return c


def soltar():
    """Devolve os 150 KB do Canvas."""
    global c
    c = None
    import gc
    gc.collect()


def mostra():
    c.show()


def hora():
    import tarefas
    t = tarefas.agora()
    return '%02d:%02d' % (t[3], t[4]) if t[0] >= 2024 else '--:--'


def texto(s, x, y, cor, n=40):
    c.text(ui.sem_acento(s or '')[:n], x, y, cor)


def direita(s, x, y, cor):
    """Texto que termina em x."""
    c.text(s, x - len(s) * 8, y, cor)


def espacado(s, x, y, cor):
    for i, ch in enumerate(s):
        c.text(ch, x + i * 12, y, cor)


def digitos(s, x, y, cor, b=4):
    """Numero em blocos de b x b pixels (cada algarismo tem 3 x 5 blocos). Devolve o x do fim."""
    for ch in s:
        m = DIG.get(ch)
        larg, col0 = (1, 1) if ch == '.' else (3, 0)
        if m:
            for i in range(15):
                if m[i] == '1':
                    c.rect(x + (i % 3 - col0) * b, y + (i // 3) * b, b, b, cor, True)
        x += (larg + 1) * b
    return x


def larg_digitos(s, b=4):
    return sum([2 * b if ch == '.' else 4 * b for ch in s]) - b


def barra(x, y, w, frac, cor, h=3):
    c.hline(x, y + h // 2, w, LINHA)
    c.rect(x, y, max(0, int(w * max(0.0, min(1.0, frac)))), h, cor, True)


def quadro(x, y, w, h, pontos=True):
    c.rect(x, y, w, h, FUNDO_Q, True)
    if pontos:
        for gx in range(x + 8, x + w - 2, 16):
            for gy in range(y + 8, y + h - 2, 16):
                c.pixel(gx, gy, GRADE)
    c.rect(x, y, w, h, LINHA)


def moldura(titulo, estado='', cor=VERDE, rodape='setas  Enter  Esc volta'):
    """Apaga tudo e desenha o topo e o rodape."""
    abrir().fill(FUNDO)
    c.text('MIRIM  /  ' + titulo, 6, 4, DIM)
    if estado:
        direita(estado, W - 6, 4, cor)
    c.hline(4, 14, W - 8, LINHA)
    c.hline(4, 224, W - 8, LINHA)
    c.text(rodape[:33], 6, 229, DIM)
    direita(hora(), W - 6, 229, DIM)


def quebrar(s, larg, linhas=99):
    """Quebra o texto em linhas de `larg` letras, sem cortar palavras (se der)."""
    out, ln = [], ''
    for p in ui.sem_acento(s or '').split():
        while len(p) > larg:
            if ln:
                out.append(ln)
                ln = ''
            out.append(p[:larg])
            p = p[larg:]
        if not ln:
            ln = p
        elif len(ln) + 1 + len(p) <= larg:
            ln += ' ' + p
        else:
            out.append(ln)
            ln = p
    if ln:
        out.append(ln)
    return out[:linhas]


def paragrafo(s, x, y, cor, larg, linhas=99, lh=10):
    for ln in quebrar(s, larg, linhas):
        c.text(ln, x, y, cor)
        y += lh
    return y


def aviso(titulo, linhas, cor=AMARELO, rodape='Enter continua'):
    """Mensagem: a primeira linha na cor, as outras em texto comum. '' deixa um espaco."""
    moldura(titulo, rodape=rodape)
    quadro(8, 28, W - 16, 186)
    y = 40
    for i, s in enumerate(linhas):
        y = paragrafo(s, 20, y, cor if i == 0 else TXT, 34, lh=12) if s else y + 8
        if i == 0:
            y += 6
    mostra()
    while ui.getkey() not in ('enter', 'esc'):
        pass


def lista(titulo, itens, sel=0, sub='', rodape='setas  Enter  Esc volta'):
    """Escolha numa lista de textos ou (texto, detalhe). Devolve o indice ou None."""
    if not itens:
        return None
    dois = any([isinstance(i, tuple) for i in itens])
    alt = 26 if dois else 14
    cabe = 182 // alt
    sel = max(0, min(sel, len(itens) - 1))
    top = 0
    while True:
        top = max(min(top, sel), sel - cabe + 1)
        moldura(titulo, '%02d/%02d' % (sel + 1, len(itens)), rodape=rodape)
        texto(sub, 8, 18, TXT, 38)
        quadro(8, 28, W - 16, 190, False)
        for j in range(top, min(len(itens), top + cabe)):
            it = itens[j]
            t, d = it if isinstance(it, tuple) else (it, '')
            y = 32 + (j - top) * alt
            if j == sel:
                c.rect(10, y, W - 20, alt - 1, SEL, True)
                c.rect(10, y, 3, alt - 1, VERDE, True)
            texto(t, 20, y + 3, VERDE if j == sel else TXT, 35)
            if d:
                texto(d, 20, y + 14, DIM, 35)
        if len(itens) > cabe:                                              # barra de rolagem
            c.vline(W - 12, 32, 182, LINHA)
            c.rect(W - 13, 32 + 182 * top // len(itens), 3, max(6, 182 * cabe // len(itens)), DIM, True)
        mostra()
        k = ui.getkey()
        if k == 'up':
            sel = (sel - 1) % len(itens)
        elif k == 'down':
            sel = (sel + 1) % len(itens)
        elif k == 'enter':
            return sel
        elif k == 'esc':
            return None


class Andamento:
    """Tela de espera: cada chamada escreve uma linha; `progresso` (0 a 1) enche a barra de baixo."""

    def __init__(self, titulo, sub, rodape='Esc cancela'):
        moldura(titulo, 'AGUARDE', LARANJA, rodape)
        texto(sub, 8, 18, TXT, 38)
        quadro(8, 28, W - 16, 170)
        self.ls = []
        mostra()

    def __call__(self, s, progresso=None, cor=TXT):
        self.ls += [(t, cor) for t in quebrar(s, 35)]
        self.ls = self.ls[-13:]
        quadro(8, 28, W - 16, 170)
        for i, (t, cr) in enumerate(self.ls):
            c.text(t, 16, 36 + i * 12, cr if i == len(self.ls) - 1 or cr != TXT else DIM)
        if progresso is not None:
            c.rect(8, 206, W - 16, 6, FUNDO, True)
            barra(8, 206, W - 16, progresso, VERDE, 5)
        mostra()
