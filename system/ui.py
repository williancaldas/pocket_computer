# ui.py — componentes de interface para a tela de 2" (320x240)
# tela com moldura, barra de título com indicador, rodapé com teclas,
# menu com seleção, mensagens, confirmação e campo de texto.

import sys, gc, os
import term as T

W, H = T.W, T.H
FG, BG, ACC, DIM = T.FG, T.BG, T.ACCENT, T.DIM
B = 2                       # espessura da moldura
BAR = 12                    # altura das barras de título e rodapé
X0 = 6                      # margem esquerda do conteúdo
Y0 = B + BAR + 3            # topo do conteúdo
COLS = (W - 2 * X0) // 8    # 38 colunas
ROWS = (H - Y0 - BAR - B - 3) // 8   # 26 linhas de conteúdo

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
        try:
            _tarefas.mostrar_alarme()
        except Exception as e:
            print('alarme:', e)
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

def _bateria_icone(x, y, pct):
    """Pilha de 22x8 px com nivel preenchido, desenhada na barra de titulo."""
    d = lcd()
    w, h = 20, 8
    d.fill_rect(x, y, w, h, FG)                    # contorno
    d.fill_rect(x + w, y + 2, 2, h - 4, FG)        # polo
    d.fill_rect(x + 1, y + 1, w - 2, h - 2, ACC)   # interior
    n = (w - 4) * pct // 100
    if n > 0:
        d.fill_rect(x + 2, y + 2, n, h - 4, FG)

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
    fg = FG if fg is None else fg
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

def clear_content():
    lcd().fill_rect(B, Y0 - 1, W - 2 * B, H - Y0 - BAR - B, BG)

def _bar(y, left, right=''):
    """Barra de 12 px: texto à esquerda, indicador à direita, friso no espaço livre."""
    d = lcd()
    d.fill_rect(B, y, W - 2 * B, BAR, ACC)
    left = left[:COLS - len(right) - 1]
    if left:
        d.text(X0, y + 2, left, FG, ACC)
    rx = W - X0 - len(right) * 8 if right else W - X0
    if right:
        d.text(rx, y + 2, right, FG, ACC)
    fx = X0 + len(left) * 8 + (12 if left else 0)
    fw = rx - fx - (12 if right else 0)
    friso(fx, y, fw)

def title(s, right=''):
    _bar(B, s, right)

def footer(s):
    _bar(H - B - BAR, s)

def screen(t, foot='Setas  Enter  Esc', right=None):
    """Limpa tudo e desenha moldura + título + rodapé."""
    d = lcd()
    d.fill_rect(0, 0, W, H, BG)
    d.fill_rect(0, 0, W, B, DIM); d.fill_rect(0, H - B, W, B, DIM)
    d.fill_rect(0, 0, B, H, DIM); d.fill_rect(W - B, 0, B, H, DIM)
    if right is None:
        right = status()
        title(t, right)
        p = bateria_pct()
        if p is not None:
            _bateria_icone(W - X0 - 22, B + 2, p)
    else:
        title(t, right)
    footer(foot)

def hline(row):
    # linha fina logo abaixo da linha de texto `row`
    lcd().fill_rect(X0, Y0 + (row + 1) * 8 + 1, W - 2 * X0, 1, DIM)

# ---------------- componentes ----------------
def menu(t, items, foot='Setas  Enter  Esc volta', right=None, sel=0, header=None, spacing=1, teclas_extra=''):
    """Lista com seleção. spacing=2 deixa uma linha em branco entre itens.
    Devolve o índice escolhido ou None (Esc)."""
    screen(t, foot, right)
    top = 0
    first = 0
    if header:
        text(0, 0, header, DIM, BG)
        hline(0)
        first = 2
    rows = (ROWS - first) // spacing
    shown = {}
    while True:
        if sel < top:
            top = sel
        if sel >= top + rows:
            top = sel - rows + 1
        for i in range(rows):
            n = top + i
            if n < len(items):
                s = ('> ' if n == sel else '  ') + items[n]
                key = (s, n == sel)
            else:
                s = ''; key = ('', False)
            if shown.get(i) != key:
                r = first + i * spacing
                if n == sel:
                    text(0, r, pad(s, COLS), BG, FG)
                else:
                    text(0, r, pad(s, COLS), FG, BG)
                shown[i] = key
        k = getkey()
        if k == 'up':
            sel = (sel - 1) % len(items)
        elif k == 'down':
            sel = (sel + 1) % len(items)
        elif k == 'enter':
            return sel
        elif k == 'esc':
            return None
        elif k == 'alarme':
            screen(t, foot, right)
            if header:
                text(0, 0, header, DIM, BG); hline(0)
            shown = {}
        elif teclas_extra and k in teclas_extra:
            global menu_sel
            menu_sel = sel
            return k

def icon_menu(t, items, sel=0, foot='Setas movem   Enter abre', right=None, cols=4, idle_ms=None, on_idle=None):
    """Menu em grade: items = [(rotulo, bitmap24x24), ...]. Devolve o indice escolhido ou None (Esc)."""
    import icons
    screen(t, foot, right)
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
        bg = FG if selected else BG
        fg = BG if selected else FG
        d.fill_rect(x, y, tw, th, bg)
        if not selected:                   # contorno fino nos nao selecionados
            d.fill_rect(x, y, tw, 1, DIM); d.fill_rect(x, y + th - 1, tw, 1, DIM)
            d.fill_rect(x, y, 1, th, DIM); d.fill_rect(x + tw - 1, y, 1, th, DIM)
        d.bitmap(x + (tw - icons.W) // 2, y + (th - 24 - 14) // 2, icons.W, icons.H, bmp, fg, bg)
        label = label[:tw // 8]
        d.text(x + (tw - 8 * len(label)) // 2, y + th - 12, label, fg, bg)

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
                screen(t, foot, right)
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
            screen(t, foot, right)
            shown = {}

def message(t, lines, foot='Enter continua'):
    screen(t, foot)
    r = 0
    for ln in lines:
        while ln and r < ROWS:
            text(0, r, ln[:COLS]); ln = ln[COLS:]; r += 1
        if not ln:
            r += 1 if r < ROWS else 0
    while True:
        k = getkey()
        if k in ('enter', 'esc'):
            return

def confirm(t, question):
    screen(t, 'Enter sim   Esc nao')
    text(0, 1, question[:COLS])
    while True:
        k = getkey()
        if k == 'enter':
            return True
        if k == 'esc':
            return False

def prompt(t, label, initial=''):
    """Campo de texto de uma linha. Devolve a string ou None (Esc)."""
    screen(t, 'Enter confirma   Esc cancela')
    text(0, 1, label[:COLS])
    buf = initial
    while True:
        s = pad(buf, COLS - 1)
        text(0, 3, s, FG, BG)
        text(min(len(buf), COLS - 1), 3, ' ', BG, FG)         # cursor
        k = getkey()
        if k == 'enter':
            return buf
        if k == 'esc':
            return None
        if k in ('\x08', '\x7f'):
            buf = buf[:-1]
        elif is_char(k) and len(buf) < COLS - 1:
            buf += k

def wait_key(msg='[Enter] volta ao menu'):
    print(msg)
    while True:
        k = getkey()
        if k in ('enter', 'esc'):
            return