# ui.py — componentes de interface para a tela de 2" (320x240)
# topo com o nome do app e a bateria, rodapé com as teclas, menu com seleção,
# mensagens, confirmação e campo de texto. Cores: tema.py; guia: docs/design-system.md

import sys, gc, os
import term as T
import tema

W, H = T.W, T.H
FG, BG, ACC, DIM = T.FG, T.BG, T.ACCENT, T.DIM
B = 2                       # margem da tela (moldura na tela inicial)
BAR = 12                    # altura das barras de título e rodapé
X0 = 6                      # margem esquerda do conteúdo
Y0 = B + BAR + 3            # topo do conteúdo
COLS = (W - 2 * X0) // 8    # 38 colunas
ROWS = (H - Y0 - BAR - B - 3) // 8   # 25 linhas de conteúdo
Y_FIM = H - BAR - B - 3     # fim do conteúdo
MARCA = 'MIRIM / '          # começo do topo de todas as telas

# ---------------- teclado ----------------
try:
    _in = sys.stdin.buffer
except AttributeError:
    _in = sys.stdin
try:
    import select
    _poll = select.poll()
    _poll.register(sys.stdin, select.POLLIN)
except Exception:
    _poll = None

_ARROW = {b'A': 'up', b'B': 'down', b'C': 'right', b'D': 'left', b'Z': 'alarme'}
menu_sel = 0                 # ultimo item selecionado em menu() quando uma tecla extra e apertada

def _rd():
    c = _in.read(1)
    return c if isinstance(c, bytes) else c.encode()

_tarefas = None

def _alarme_pendente():
    global _tarefas
    if _tarefas is None:
        try:
            import tarefas
            _tarefas = tarefas
        except Exception:
            _tarefas = False
    return bool(_tarefas and _tarefas.alarme_pendente)

def getkey():
    """Sempre devolve str: 1 caractere para teclas normais (inclui '\\t', '\\x08'),
    ou um nome para as especiais: 'up' 'down' 'left' 'right' 'enter' 'esc' 'alarme'.
    'alarme' chega quando uma tarefa esta na hora: a janela do alarme ja foi mostrada e fechada;
    a tela de quem chamou deve ser redesenhada."""
    k = _getkey()
    if k == 'alarme' or _alarme_pendente():
        a = T.LCD.anima
        if a:
            a.ocupada = True                   # a espera nao anda por cima da janela
        try:
            _tarefas.mostrar_alarme()
        except Exception as e:
            print('alarme:', e)
        if a:
            a.ocupada = False
            a.desenha()
        return 'alarme'
    return k

def _getkey():
    c = _rd()
    if c == b'\x1b':
        if _poll is None or _poll.poll(120):
            c2 = _rd()
            if c2 == b'[':
                return _ARROW.get(_rd(), 'esc')
        return 'esc'
    if c in (b'\r', b'\n'):
        return 'enter'
    try:
        return c.decode()
    except Exception:
        return chr(c[0])

def getkey_timeout(ms):
    """Como getkey(), mas devolve None se nenhuma tecla chegar em `ms` milissegundos."""
    if _poll is None or _poll.poll(ms):
        return getkey()
    return None

def key_available():
    """True se ha tecla esperando, sem bloquear (para animacoes)."""
    if _poll is None:
        return False
    return bool(_poll.poll(0))

def flush_keys():
    """Descarta teclas pendentes (ex.: ao sair de um programa)."""
    while key_available():
        _rd()

def is_char(k):
    return len(k) == 1 and 32 <= ord(k) < 127

_ACENTOS = {'á': 'a', 'à': 'a', 'ã': 'a', 'â': 'a', 'ä': 'a', 'é': 'e', 'è': 'e', 'ê': 'e', 'ë': 'e',
            'í': 'i', 'ì': 'i', 'î': 'i', 'ï': 'i', 'ó': 'o', 'ò': 'o', 'õ': 'o', 'ô': 'o', 'ö': 'o',
            'ú': 'u', 'ù': 'u', 'û': 'u', 'ü': 'u', 'ç': 'c', 'ñ': 'n',
            'Á': 'A', 'À': 'A', 'Ã': 'A', 'Â': 'A', 'Ä': 'A', 'É': 'E', 'È': 'E', 'Ê': 'E', 'Ë': 'E',
            'Í': 'I', 'Ì': 'I', 'Î': 'I', 'Ï': 'I', 'Ó': 'O', 'Ò': 'O', 'Õ': 'O', 'Ô': 'O', 'Ö': 'O',
            'Ú': 'U', 'Ù': 'U', 'Û': 'U', 'Ü': 'U', 'Ç': 'C', 'Ñ': 'N', 'º': 'o', 'ª': 'a', '°': ' '}

def sem_acento(s):
    """Troca letras acentuadas pelas equivalentes ASCII (a fonte 8x8 do display so tem ASCII)."""
    for ch in s:
        if ord(ch) > 127:
            return ''.join(_ACENTOS.get(c, '?' if ord(c) > 127 else c) for c in s)
    return s

def pad(s, n):
    return s + ' ' * (n - len(s)) if len(s) < n else s[:n]

def ram():
    gc.collect()
    return '%dK' % (gc.mem_free() // 1024)

def bateria_pct():
    try:
        import bateria
        return bateria.pct()
    except Exception:
        return None

def _cor_bateria(pct):
    return tema.VERDE if pct > 20 else tema.VERMELHO

def _bateria_icone(x, y, pct, bg=BG):
    """Pilha de 22x8 px com nivel preenchido, desenhada no topo."""
    d = lcd()
    w, h = 20, 8
    cor = _cor_bateria(pct)
    d.fill_rect(x, y, w, h, cor)                   # contorno
    d.fill_rect(x + w, y + 2, 2, h - 4, cor)       # polo
    d.fill_rect(x + 1, y + 1, w - 2, h - 2, bg)    # interior
    n = (w - 4) * pct // 100
    if n > 0:
        d.fill_rect(x + 2, y + 2, n, h - 4, cor)

def status():
    """Lado direito da barra de titulo: nivel da bateria (texto + icone). Vazio se nao ha leitura."""
    p = bateria_pct()
    if p is None:
        return ''
    return '%d%%   ' % p                            # 3 espacos = lugar do icone

# ---------------- friso amazônico (losangos em escada), tile 32x12, 1 bpp ----------------
FRISO_W, FRISO_H = 32, 12
FRISO = bytes((160,1,128,5,80,2,64,10,40,5,160,20,20,11,208,40,10,23,232,80,5,47,244,160,5,47,244,160,10,23,232,80,20,11,208,40,40,5,160,20,80,2,64,10,160,1,128,5))

def friso(x, y, w, fg=None, bg=None):
    """Preenche a faixa (x, y, w, 12 px) repetindo o friso. w é arredondado para multiplo de 8."""
    fg = tema.VERDE_ESC if fg is None else fg
    bg = ACC if bg is None else bg
    w = (w // 8) * 8
    if w <= 0:
        return
    bpr = FRISO_W // 8
    # monta um bitmap da largura pedida repetindo o tile, e desenha de uma vez
    cols = w // 8
    buf = bytearray(cols * FRISO_H)
    for r in range(FRISO_H):
        row = FRISO[r * bpr:(r + 1) * bpr]
        for c in range(cols):
            buf[r * cols + c] = row[c % bpr]
    lcd().bitmap(x, y, w, FRISO_H, buf, fg, bg)


# ---------------- desenho ----------------
def lcd():
    return T.LCD

def text(col, row, s, fg=FG, bg=BG):
    """Texto na grade do conteúdo (col, row)."""
    lcd().text(X0 + col * 8, Y0 + row * 8, sem_acento(s)[:COLS - col], fg, bg)

def linha(y, s, fg=FG, bg=BG):
    """Texto na altura `y` (em pixels), apagando o resto da linha."""
    lcd().text(X0, y, pad(sem_acento(s), COLS), fg, bg)

def clear_content():
    lcd().fill_rect(B, Y0 - 1, W - 2 * B, H - Y0 - BAR - B, BG)

def _faixa(y, left, right=''):
    """Faixa de 12 px da tela inicial: texto à esquerda, indicador à direita, friso no espaço livre."""
    d = lcd()
    d.fill_rect(B, y, W - 2 * B, BAR, ACC)
    left = left[:COLS - len(right) - 1]
    if left:
        d.text(X0, y + 2, left, tema.VERDE, ACC)
    rx = W - X0 - len(right) * 8 if right else W - X0
    if right:
        d.text(rx, y + 2, right, tema.VERDE, ACC)
    fx = X0 + len(left) * 8 + (12 if left else 0)
    fw = rx - fx - (12 if right else 0)
    friso(fx, y, fw)

def title(s, right='', cor=tema.VERDE):
    """Topo: MIRIM / TITULO à esquerda, indicador à direita e uma linha fina embaixo."""
    d = lcd()
    s = sem_acento(s)
    if '.' not in s:                           # nome de arquivo fica como e
        s = s.upper()
    livre = COLS - (len(right) + 1 if right else 0)
    marca = MARCA if len(MARCA) + len(s) <= livre else ''
    s = s[:livre - len(marca)]
    d.fill_rect(W - 10, 4, 10, 8, BG)          # ponta da bateria, se a tela anterior tinha
    d.text(X0, 4, marca, DIM, BG)
    d.text(X0 + len(marca) * 8, 4, pad(s, COLS - len(marca) - len(right)), tema.BRANCO, BG)
    if right:
        d.text(W - X0 - len(right) * 8, 4, right, cor, BG)
    d.fill_rect(4, 14, W - 8, 1, tema.LINHA)

def _fim_espera():
    """A tela nova encerra a animacao de espera (espera.py) que estiver aberta."""
    a = T.LCD.anima
    if a and not a.tela:
        a.fim()

def footer(s):
    """Rodapé: uma linha fina e as teclas da tela."""
    _fim_espera()
    d = lcd()
    d.fill_rect(4, 224, W - 8, 1, tema.LINHA)
    d.text(X0, 229, pad(sem_acento(s), COLS), DIM, BG)

def screen(t, foot='Setas  Enter  Esc', right=None):
    """Limpa tudo e desenha o topo e o rodapé."""
    _fim_espera()
    lcd().fill_rect(0, 0, W, H, BG)
    if right is None:
        p = bateria_pct()
        title(t, '' if p is None else '%d%%   ' % p, tema.VERDE if p is None else _cor_bateria(p))
        if p is not None:
            _bateria_icone(W - X0 - 22, 4, p)
    else:
        title(t, right)
    footer(foot)

def _screen_inicio(t, foot, right=None):
    """Tela inicial: moldura e faixas com o friso amazônico."""
    _fim_espera()
    d = lcd()
    d.fill_rect(0, 0, W, H, BG)
    contorno(0, 0, W, H, tema.VERDE_ESC, B)
    if right is None:
        right = status()
        _faixa(B, t, right)
        p = bateria_pct()
        if p is not None:
            _bateria_icone(W - X0 - 22, B + 2, p, ACC)
    else:
        _faixa(B, t, right)
    _faixa(H - B - BAR, foot)

def contorno(x, y, w, h, cor=tema.LINHA, e=1):
    """Retangulo vazado com `e` pixels de espessura."""
    d = lcd()
    d.fill_rect(x, y, w, e, cor); d.fill_rect(x, y + h - e, w, e, cor)
    d.fill_rect(x, y, e, h, cor); d.fill_rect(x + w - e, y, e, h, cor)

def quadro(x, y, w, h, cor=tema.LINHA):
    """Painel: fundo mais escuro com contorno fino."""
    lcd().fill_rect(x, y, w, h, tema.PAINEL)
    contorno(x, y, w, h, cor)

def barra(x, y, w, frac, cor=tema.VERDE, h=6):
    """Barra de progresso ou de nivel (frac de 0 a 1)."""
    n = int(w * max(0.0, min(1.0, frac)))
    lcd().fill_rect(x, y, n, h, cor)
    lcd().fill_rect(x + n, y, w - n, h, tema.GRADE)

def hline(row):
    # linha fina logo abaixo da linha de texto `row`
    lcd().fill_rect(X0, Y0 + (row + 1) * 8 + 1, W - 2 * X0, 1, tema.LINHA)

def quebrar(s, larg):
    """Quebra o texto em linhas de `larg` letras, sem cortar palavras (se der) e mantendo os espaços."""
    out = []
    while len(s) > larg:
        i = s.rfind(' ', 0, larg + 1)
        if i <= 0:
            i = larg
        out.append(s[:i])
        s = s[i:].lstrip()
    out.append(s)
    return out

# ---------------- componentes ----------------
def menu(t, items, foot='Setas  Enter  Esc volta', right=None, sel=0, header=None, spacing=1, teclas_extra=''):
    """Lista com seleção. spacing=2 deixa os itens mais afastados.
    Devolve o índice escolhido ou None (Esc)."""
    global menu_sel
    alt = 12 if spacing == 1 else 18                       # altura de cada item
    y0 = Y0 + (16 if header else 2)
    rows = (Y_FIM - y0) // alt
    d = lcd()
    n_it = len(items)
    top = 0
    shown = {}

    def base():
        screen(t, foot, right)
        if header:
            d.text(X0, Y0 + 1, sem_acento(header)[:COLS], DIM, BG)
            d.fill_rect(4, Y0 + 12, W - 8, 1, tema.LINHA)
        shown.clear()
    base()
    while True:
        rolou = top
        if sel < top:
            top = sel
        if sel >= top + rows:
            top = sel - rows + 1
        for i in range(rows):
            n = top + i
            s = pad(sem_acento(items[n]), COLS - 2) if n < n_it else ''
            key = (s, n == sel)
            if shown.get(i, ('', False)) == key:
                continue
            y = y0 + i * alt
            bg = tema.SEL if n == sel else BG
            if n == sel or shown.get(i, ('', False))[1] or not s:          # muda o fundo da linha
                d.fill_rect(4, y, W - 14, alt - 1, bg)
                if n == sel:
                    d.fill_rect(4, y, 3, alt - 1, tema.VERDE)
                    d.text(11, y + (alt - 8) // 2, '>', tema.VERDE, bg)
            if s:
                d.text(X0 + 16, y + (alt - 8) // 2, s[:36], tema.VERDE if n == sel else FG, bg)
            shown[i] = key
        if n_it > rows and (rolou != top or 'barra' not in shown):         # barra de rolagem
            h = rows * alt - 1
            hb = max(8, h * rows // n_it)
            d.fill_rect(W - 7, y0, 3, h, tema.GRADE)
            d.fill_rect(W - 7, y0 + (h - hb) * top // (n_it - rows), 3, hb, DIM)
            shown['barra'] = True
        if len(foot) <= COLS - 8:
            pos = '%d/%d' % (sel + 1, n_it)
            d.text(W - X0 - 56, 229, ' ' * (7 - len(pos)) + pos, DIM, BG)
        k = getkey()
        if k == 'up':
            sel = (sel - 1) % n_it
        elif k == 'down':
            sel = (sel + 1) % n_it
        elif k == 'enter':
            return sel
        elif k == 'esc':
            return None
        elif k == 'alarme':
            base()
        elif teclas_extra and k in teclas_extra:
            menu_sel = sel
            return k

def icon_menu(t, items, sel=0, foot='Setas movem   Enter abre', right=None, cols=4, idle_ms=None, on_idle=None, inicio=False):
    """Menu em grade: items = [(rotulo, bitmap24x24), ...]. Devolve o indice escolhido ou None (Esc).
    inicio=True: moldura com o friso (so a tela inicial)."""
    import icons
    base = _screen_inicio if inicio else screen
    base(t, foot, right)
    d = lcd()
    gap = 6
    n = len(items)
    rows = (n + cols - 1) // cols
    tw = 72
    th = min(76, (ROWS * 8 - (rows - 1) * gap) // rows)     # encolhe se houver 3+ linhas
    gx = X0 + (W - 2 * X0 - (cols * tw + (cols - 1) * gap)) // 2
    gy = Y0 + (ROWS * 8 - (rows * th + (rows - 1) * gap)) // 2
    shown = {}

    def draw(i, selected):
        r, c = divmod(i, cols)
        x = gx + c * (tw + gap)
        y = gy + r * (th + gap)
        label, bmp = items[i]
        if inicio:
            bg, fi, ft = (tema.VERDE, BG, BG) if selected else (BG, tema.VERDE, FG)
        else:
            bg, fi, ft = (tema.SEL, tema.VERDE, tema.VERDE) if selected else (tema.PAINEL, DIM, FG)
        d.fill_rect(x, y, tw, th, bg)
        if not (selected and inicio):
            contorno(x, y, tw, th, tema.VERDE if selected else tema.LINHA)
        d.bitmap(x + (tw - icons.W) // 2, y + (th - 24 - 14) // 2, icons.W, icons.H, bmp, fi, bg)
        label = label[:tw // 8]
        d.text(x + (tw - 8 * len(label)) // 2, y + th - 12, label, ft, bg)

    while True:
        for i in range(n):
            st = (i == sel)
            if shown.get(i) != st:
                draw(i, st)
                shown[i] = st
        if idle_ms and on_idle:
            k = getkey_timeout(idle_ms)
            if k is None:                      # sem teclas por idle_ms: protetor de tela
                on_idle()
                flush_keys()
                base(t, foot, right)
                shown = {}
                continue
        else:
            k = getkey()
        if k == 'right':
            sel = (sel + 1) % n
        elif k == 'left':
            sel = (sel - 1) % n
        elif k == 'down':
            sel = (sel + cols) % n if sel + cols < n else sel % cols
        elif k == 'up':
            sel = sel - cols if sel - cols >= 0 else min(n - 1, (rows - 1) * cols + sel % cols)
        elif k == 'enter':
            return sel
        elif k == 'esc':
            return None
        elif k == 'alarme':
            base(t, foot, right)
            shown = {}

def message(t, lines, foot='Enter continua'):
    """Aviso num quadro: a primeira linha em destaque (vermelha se o título for Erro)."""
    while True:
        screen(t, foot)
        quadro(2, Y0 + 1, W - 4, Y_FIM - Y0 - 2)
        y = Y0 + 9
        for i, ln in enumerate(lines):
            if not ln:
                y += 6
                continue
            cor = FG if i else (tema.VERMELHO if t == 'Erro' else tema.BRANCO)
            for p in quebrar(sem_acento(str(ln)), COLS):
                if y < Y_FIM - 9:
                    lcd().text(8, y, p, cor, tema.PAINEL)
                y += 12
        while True:
            k = getkey()
            if k in ('enter', 'esc'):
                return
            if k == 'alarme':
                break

def _tecla(x, y, tecla, oque, cor):
    """Tecla num quadradinho e o que ela faz. Devolve o x seguinte."""
    w = len(tecla) * 8 + 8
    contorno(x, y, w, 14, cor)
    lcd().text(x + 4, y + 3, tecla, cor, tema.PAINEL)
    lcd().text(x + w + 6, y + 3, oque, FG, tema.PAINEL)
    return x + w + 6 + len(oque) * 8 + 20

def confirm(t, question):
    ls = quebrar(sem_acento(question), 34)[:4]
    h = 58 + 12 * len(ls)
    y = Y0 + (Y_FIM - Y0 - h) // 2
    while True:
        screen(t, 'Enter sim   Esc nao')
        quadro(12, y, W - 24, h, tema.LARANJA)
        for i, ln in enumerate(ls):
            lcd().text(24, y + 14 + i * 12, ln, tema.BRANCO, tema.PAINEL)
        x = _tecla(24, y + h - 28, 'ENTER', 'sim', tema.VERDE)
        _tecla(x, y + h - 28, 'ESC', 'nao', DIM)
        while True:
            k = getkey()
            if k == 'enter':
                return True
            if k == 'esc':
                return False
            if k == 'alarme':
                break

def prompt(t, label, initial=''):
    """Campo de texto de uma linha. Devolve a string ou None (Esc)."""
    y = Y0 + 26
    buf = initial
    n = COLS - 1
    d = lcd()

    def base():
        screen(t, 'Enter confirma   Esc cancela')
        d.text(X0, Y0 + 10, sem_acento(label)[:COLS], DIM, BG)
        quadro(4, y, W - 8, 22, tema.VERDE_ESC)
    base()
    while True:
        d.text(12, y + 7, pad(buf, n), tema.BRANCO, tema.PAINEL)
        d.text(12 + min(len(buf), n - 1) * 8, y + 7, ' ', BG, tema.VERDE)         # cursor
        k = getkey()
        if k == 'enter':
            return buf
        if k == 'esc':
            return None
        if k in ('\x08', '\x7f'):
            buf = buf[:-1]
        elif k == 'alarme':
            base()
        elif is_char(k) and len(buf) < n:
            buf += k

def wait_key(msg='[Enter] volta ao menu'):
    print(msg)
    while True:
        k = getkey()
        if k in ('enter', 'esc'):
            return