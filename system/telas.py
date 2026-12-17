# telas.py — listas, avisos e textos coloridos para as telas dos apps (GPS e Onibus)
#
# O verde do terminal fica so nos destaques; o texto comum e branco/cinza, os numeros importantes
# em amarelo ou laranja e os erros em vermelho. Linhas com 11 px de altura (o ui usa 8) para ler melhor.

import framebuf
import ui

W, H = ui.W, ui.H


def _c565(r, g, b):
    """Cor RGB565 normal, como o ui.text usa (o canvas.rgb e outra coisa: troca os bytes)."""
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


T_BRANCO = _c565(236, 244, 240)
T_CLARO = _c565(186, 204, 200)
T_CINZA = _c565(104, 122, 122)
T_LARANJA = _c565(250, 178, 84)
T_AMARELO = _c565(255, 222, 60)
T_VERDE = _c565(72, 214, 150)
T_VERMELHO = _c565(240, 100, 84)
T_FUNDO_PROX = _c565(70, 58, 0)
T_SEL = _c565(16, 50, 38)                              # fundo do item escolhido
T_MARCA = T_VERDE                                      # barrinha verde a esquerda do item escolhido

LH = 11                                                # altura da linha de texto
Y_FIM = H - ui.BAR - ui.B - 3                          # fim da area de conteudo
LINHAS = (Y_FIM - ui.Y0 - 1) // LH                     # linhas de texto que cabem na tela


def txt(s):
    return ui.sem_acento(s or '')


def escreve(col, y, s, cor, fundo=None):
    ui.lcd().text(ui.X0 + col * 8, y, txt(s)[:ui.COLS - col], cor, ui.BG if fundo is None else fundo)


def linha(n, s, cor=T_CLARO, col=0):
    """Escreve na linha `n` da tela (0 = a primeira abaixo do titulo), apagando o resto da linha."""
    escreve(col, ui.Y0 + 3 + n * LH, ui.pad(txt(s), ui.COLS - col), cor)


def separador(y):
    ui.lcd().fill_rect(ui.X0, y, W - 2 * ui.X0, 1, _c565(40, 64, 60))


def grande(col, y, s, cor):
    """Texto com letras do dobro do tamanho (16 px de altura)."""
    tmp = framebuf.FrameBuffer(bytearray(len(s) * 8), len(s) * 8, 8, framebuf.MONO_HLSB)
    tmp.text(s, 0, 0, 1)
    d = ui.lcd()
    x0 = ui.X0 + col * 8
    n = len(s) * 8
    for yy in range(8):
        xx = 0
        while xx < n:                                  # junta os pixels acesos seguidos num retangulo so
            if tmp.pixel(xx, yy):
                ini = xx
                while xx < n and tmp.pixel(xx, yy):
                    xx += 1
                d.fill_rect(x0 + ini * 2, y + yy * 2, (xx - ini) * 2, 2, cor)
            else:
                xx += 1


def quebrar(s, larg, linhas):
    """Quebra o texto em ate `linhas` linhas de `larg` letras, sem cortar palavras (se der)."""
    out, ln = [], ''
    for p in s.split():
        if not ln:
            ln = p[:larg]
        elif len(ln) + 1 + len(p) <= larg:
            ln += ' ' + p
        else:
            out.append(ln)
            ln = p[:larg]
        if len(out) == linhas:
            break
    if ln and len(out) < linhas:
        out.append(ln)
    return out


def par(rotulo, valor, cor=T_AMARELO, cor_rot=T_BRANCO):
    """Item de uma linha so: o rotulo a esquerda e o valor colorido encostado a direita."""
    valor = txt(valor)[:ui.COLS - 2]
    rotulo = txt(rotulo)[:max(1, ui.COLS - len(valor) - 3)]
    return [[(0, rotulo, cor_rot), (ui.COLS - 1 - len(valor), valor, cor)]]


def _linhas_item(item):
    """Item da lista -> linhas [(coluna, texto, cor)]. str: uma linha branca; (titulo, detalhe): titulo branco e
    detalhe cinza embaixo; lista: as linhas ja prontas."""
    if isinstance(item, str):
        return [[(0, item, T_BRANCO)]]
    if isinstance(item, tuple):
        return [[(0, item[0], T_BRANCO)]] + ([[(0, item[1], T_CINZA)]] if item[1] else [])
    return item


def cabecalho(cab, y):
    """Linhas de cabecalho [(texto, cor)] e um separador. Devolve o y seguinte."""
    for t, cor in cab:
        escreve(0, y, t, cor)
        y += LH
    separador(y + 2)
    return y + 7


def escolher(titulo, itens, sel=0, cab=None, rodape='setas  Enter  Esc volta', teclas=''):
    """Lista colorida. Devolve o indice, a tecla de `teclas` ou None (Esc)."""
    if not itens:
        return None
    ls = [_linhas_item(i) for i in itens]
    alt = [len(x) * LH + 5 for x in ls]
    sel = max(0, min(sel, len(ls) - 1))
    top = 0
    while True:
        ui.screen(titulo, rodape)
        y0 = cabecalho(cab, ui.Y0 + 1) if cab else ui.Y0 + 1
        if sel < top:
            top = sel
        while True:                                     # rola ate o escolhido caber na tela
            h = sum(alt[top:sel + 1])
            if y0 + h <= Y_FIM or top == sel:
                break
            top += 1
        y = y0
        n = top
        while n < len(ls) and y + alt[n] <= Y_FIM + 2:
            if n == sel:
                ui.lcd().fill_rect(ui.B + 1, y - 2, W - 2 * ui.B - 2, alt[n] - 1, T_SEL)
                ui.lcd().fill_rect(ui.B + 1, y - 2, 3, alt[n] - 1, T_MARCA)
            for j, segs in enumerate(ls[n]):
                for col, t, cor in segs:
                    escreve(col, y + j * LH, t, cor, T_SEL if n == sel else None)
            y += alt[n]
            n += 1
        if top > 0:
            escreve(ui.COLS - 1, y0, '^', T_CINZA)
        if n < len(ls):
            escreve(ui.COLS - 1, Y_FIM - 9, 'v', T_CINZA)
        k = ui.getkey()
        if k == 'up':
            sel = (sel - 1) % len(ls)
        elif k == 'down':
            sel = (sel + 1) % len(ls)
        elif k == 'enter':
            return sel
        elif k == 'esc':
            return None
        elif teclas and k in teclas:
            return k


def aviso(titulo, linhas, rodape='Enter continua'):
    """Mensagem colorida: cada linha e texto (cinza-claro) ou (texto, cor); '' deixa meia linha em branco.
    Textos compridos quebram sem cortar palavras."""
    ui.screen(titulo, rodape)
    y = ui.Y0 + 3
    for ln in linhas:
        t, cor = (ln, T_CLARO) if isinstance(ln, str) else ln
        if not t:
            y += LH // 2
            continue
        for parte in quebrar(txt(t), ui.COLS, 4):
            if y > Y_FIM - 8:
                break
            escreve(0, y, parte, cor)
            y += LH
    while True:
        if ui.getkey() in ('enter', 'esc'):
            return


def erro(titulo, oque, detalhe='', dica=None):
    """Aviso de erro: o que deu errado em vermelho, o detalhe em cinza e a dica (lista de textos) embaixo."""
    ls = [(oque, T_VERMELHO)]
    if detalhe:
        ls.append((str(detalhe), T_CINZA))
    if dica:
        ls.append('')
        ls += dica
    aviso(titulo, ls)


class Painel:
    """Tela de andamento: cada `escreve` vai para a linha seguinte; quando enche, volta ao topo (depois de
    `fixas` linhas que ficam paradas)."""

    def __init__(self, titulo, rodape, right=None, fixas=0, ate=LINHAS):
        ui.screen(titulo, rodape, right=right)
        self.fixas = fixas
        self.ate = ate
        self.n = fixas

    def escreve(self, s, cor=T_CLARO):
        for parte in quebrar(txt(s), ui.COLS, 3) or ['']:
            linha(self.n, parte, cor)
            self.n += 1
            if self.n >= self.ate:
                self.n = self.fixas
        if self.n < self.ate:
            linha(self.n, '', cor)                         # apaga a linha seguinte: mostra onde parou


def tabela(titulo, linhas, cab=None, rodape='setas rolam  Enter volta'):
    """Tabela so de leitura: cada linha e uma lista de (coluna, texto, cor); as setas rolam se nao couber."""
    top = 0
    while True:
        ui.screen(titulo, rodape)
        y0 = cabecalho(cab, ui.Y0 + 1) if cab else ui.Y0 + 1
        cabe = max(1, (Y_FIM - y0) // LH)
        top = max(0, min(top, len(linhas) - cabe))
        for j in range(top, min(len(linhas), top + cabe)):
            for col, t, cor in linhas[j]:
                escreve(col, y0 + (j - top) * LH, t, cor)
        if top > 0:
            escreve(ui.COLS - 1, y0, '^', T_CINZA)
        if top + cabe < len(linhas):
            escreve(ui.COLS - 1, Y_FIM - 9, 'v', T_CINZA)
        k = ui.getkey()
        if k in ('enter', 'esc'):
            return
        if k == 'up':
            top -= 1
        elif k == 'down':
            top += 1
