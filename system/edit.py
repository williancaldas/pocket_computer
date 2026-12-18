# edit.py — editor de texto estilo nano para o Mirim
#
#   Esc+S salvar      Esc+X sair        Esc+R salvar e rodar
#   Esc+W buscar      Esc+G ir p/ linha Esc+C posicao do cursor
#   Esc+K cortar linha   Esc+U colar linha   Esc+Esc cancela
#   Setas movem, Enter quebra (mantendo a indentacao), Tab = 4 espacos ou AUTOCOMPLETAR
#   (Tab depois de uma palavra: sugere palavras-chave, nomes do arquivo e membros de modulos, ex. ui.)
#   Pelo USB tambem funcionam Ctrl+S, Ctrl+X, Ctrl+W, Ctrl+G, Ctrl+K, Ctrl+U.

import sys, os
import tema, ui
import term as T

COLS = ui.COLS
ROWS = ui.ROWS - 3            # 3 linhas reservadas embaixo: status + 2 de atalhos
STATUS_ROW = ui.ROWS - 3
HELP_ROW = ui.ROWS - 2
TAB = '    '
PALAVRAS = ('False', 'None', 'True', 'and', 'as', 'assert', 'async', 'await', 'break', 'class', 'continue',
            'def', 'del', 'elif', 'else', 'except', 'finally', 'for', 'from', 'global', 'if', 'import', 'in',
            'is', 'lambda', 'nonlocal', 'not', 'or', 'pass', 'raise', 'return', 'try', 'while', 'with', 'yield',
            'self', 'print', 'range', 'len')

ATALHOS = [('S', 'Salvar'), ('X', 'Sair'), ('R', 'Rodar'), ('W', 'Buscar'),
           ('G', 'Linha'), ('K', 'Cortar'), ('U', 'Colar'), ('C', 'Posic.')]
POR_LINHA = 4
CTRL = {'\x13': 'S', '\x18': 'X', '\x12': 'R', '\x17': 'W', '\x07': 'G',
        '\x0b': 'K', '\x15': 'U', '\x03': 'C'}


# ---------- cores do realce de sintaxe (tema.py) ----------
C_KW = tema.LARANJA              # palavras-chave
C_STR = tema.AMARELO             # strings
C_COM = tema.CINZA               # comentarios
C_NUM = tema.ROXO                # numeros
C_FUN = tema.AZUL                # funcoes e metodos
C_CLS = tema.VERDE               # classes
C_DEC = tema.ROXO                # decoradores
C_OP = tema.DIM                  # operadores e pontuacao
C_TXT = tema.TXT                 # texto comum
C_CMD = tema.SEL                 # fundo das teclas dos atalhos (^S ^X ...)
C_CMDTXT = tema.DIM              # nome dos atalhos (Salvar, Sair...)
_BUILTINS = set(dir(__import__('builtins')))
_KW = set(PALAVRAS) - {'self', 'print', 'range', 'len'}


def _idc(ch):
    """Caractere de identificador (o MicroPython nao tem str.isalnum)."""
    return ch.isalpha() or ch.isdigit() or ch == '_'


def tokenizar(ln):
    """Divide a linha em trechos (texto, cor). Simples e rapido, linha a linha."""
    out = []
    i, n = 0, len(ln)
    while i < n:
        ch = ln[i]
        if ch == '#':
            out.append((ln[i:], C_COM)); break
        if ch in '"\'':
            q = ln[i:i + 3] if ln[i:i + 3] in ('"""', "\'\'\'") else ch
            j = ln.find(q, i + len(q))
            j = n if j < 0 else j + len(q)
            out.append((ln[i:j], C_STR)); i = j; continue
        if ch == '@' and (i == 0 or ln[:i].strip() == ''):
            j = i + 1
            while j < n and (_idc(ln[j]) or ln[j] == '.'):
                j += 1
            out.append((ln[i:j], C_DEC)); i = j; continue
        if ch.isdigit():
            j = i
            while j < n and (_idc(ln[j]) or ln[j] == '.'):
                j += 1
            out.append((ln[i:j], C_NUM)); i = j; continue
        if ch.isalpha() or ch == '_':
            j = i
            while j < n and _idc(ln[j]):
                j += 1
            w = ln[i:j]
            k = j
            while k < n and ln[k] == ' ':
                k += 1
            antes = ln[:i].rstrip()
            if w in _KW:
                cor = C_KW
            elif antes.endswith('class') or (w[0].isupper() and w not in _BUILTINS and not w.isupper()):
                cor = C_CLS
            elif antes.endswith('def') or (k < n and ln[k] == '(') or w in _BUILTINS:
                cor = C_FUN
            elif w in ('self', 'True', 'False', 'None'):
                cor = C_KW
            else:
                cor = C_TXT
            out.append((w, cor)); i = j; continue
        if ch == ' ':
            j = i
            while j < n and ln[j] == ' ':
                j += 1
            out.append((ln[i:j], C_TXT)); i = j; continue
        out.append((ch, C_OP)); i += 1
    return out


class Editor:
    def __init__(self, fname):
        self.fname = fname
        try:
            with open(fname) as f:
                self.lines = f.read().replace('\r', '').split('\n')
        except OSError:
            self.lines = ['']
        if not self.lines:
            self.lines = ['']
        self.cy = self.cx = 0
        self.top = self.left = 0
        self.modified = False
        self.shown = {}
        self.status = ''
        self.clip = None
        self.last_search = ''

    # ---------- desenho ----------
    def draw_title(self):
        tag = '[Mod]' if self.modified else ''
        ui.title('edit: ' + self.fname, tag)

    def draw_help(self):
        # duas linhas de atalhos com a tecla em video reverso, como no nano (^ = Esc)
        larg = COLS // POR_LINHA           # 9 colunas por atalho em 38
        for i, (k, nome) in enumerate(ATALHOS):
            r = HELP_ROW + i // POR_LINHA
            c = (i % POR_LINHA) * larg
            ui.text(c, r, '^' + k, tema.VERDE, C_CMD)
            ui.text(c + 2, r, ui.pad(' ' + nome, larg - 2), C_CMDTXT, ui.BG)
        ui.footer('^ = Esc   Tab completa')

    def draw_status(self):
        s = self.status
        if s:
            s = '[ ' + s + ' ]'
        pad = (COLS - len(s)) // 2
        ui.text(0, STATUS_ROW, ui.pad(' ' * pad + s, COLS), tema.LARANJA, ui.BG)

    def clamp(self):
        self.cy = max(0, min(self.cy, len(self.lines) - 1))
        self.cx = max(0, min(self.cx, len(self.lines[self.cy])))
        if self.cy < self.top:
            self.top = self.cy
        if self.cy >= self.top + ROWS:
            self.top = self.cy - ROWS + 1
        if self.cx < self.left:
            self.left = self.cx
        if self.cx >= self.left + COLS - 1:
            self.left = self.cx - COLS + 2

    def redraw(self, full=False):
        if full:
            ui.screen('', '^ = Esc   Tab completa')
            self.shown = {}
            self.draw_help()
        self.draw_title()
        self.draw_status()
        crow = self.cy - self.top
        ccol = self.cx - self.left
        for i in range(ROWS):
            n = self.top + i
            s = self.lines[n][self.left:self.left + COLS] if n < len(self.lines) else ''
            key = (s, ccol if i == crow else -1)
            if self.shown.get(i) != key:
                self.draw_line(i, n if n < len(self.lines) else None, s)
                if i == crow:
                    ch = s[ccol] if ccol < len(s) else ' '
                    ui.text(ccol, i, ch, ui.BG, tema.VERDE)
                self.shown[i] = key

    def draw_line(self, row, n, visivel):
        """Desenha a linha `n` com realce de sintaxe (so o trecho visivel, a partir de self.left)."""
        if n is None or not self.fname.endswith('.py'):
            ui.text(0, row, ui.pad(visivel, COLS), C_TXT, ui.BG)
            return
        col = 0
        pos = 0                                   # posicao no texto completo da linha
        for txt, cor in tokenizar(self.lines[n]):
            ini, fim = pos, pos + len(txt)
            pos = fim
            if fim <= self.left:
                continue
            seg = txt[max(0, self.left - ini):]
            seg = seg[:COLS - col]
            if not seg:
                break
            ui.text(col, row, seg, cor, ui.BG)
            col += len(seg)
            if col >= COLS:
                break
        if col < COLS:
            ui.text(col, row, ' ' * (COLS - col), C_TXT, ui.BG)

    # ---------- pergunta na linha de status (como o nano) ----------
    def ask(self, label, initial=''):
        buf = initial
        while True:
            s = label + buf
            ui.text(0, STATUS_ROW, ui.pad(s, COLS), tema.BRANCO, tema.SEL)
            k = ui.getkey()
            if k == 'enter':
                return buf
            if k == 'esc':
                return None
            if k in ('\x08', '\x7f'):
                buf = buf[:-1]
            elif ui.is_char(k) and len(s) < COLS - 1:
                buf += k

    # ---------- edição ----------
    def insert(self, s):
        ln = self.lines[self.cy]
        self.lines[self.cy] = ln[:self.cx] + s + ln[self.cx:]
        self.cx += len(s)
        self.modified = True

    def newline(self):
        ln = self.lines[self.cy]
        indent = len(ln) - len(ln.lstrip(' '))
        if ln[:self.cx].rstrip().endswith(':'):
            indent += 4
        self.lines[self.cy] = ln[:self.cx]
        self.lines.insert(self.cy + 1, ' ' * indent + ln[self.cx:].lstrip(' '))
        self.cy += 1
        self.cx = indent
        self.modified = True

    def backspace(self):
        if self.cx > 0:
            ln = self.lines[self.cy]
            n = 4 if ln[:self.cx].endswith(TAB) and self.cx % 4 == 0 else 1
            self.lines[self.cy] = ln[:self.cx - n] + ln[self.cx:]
            self.cx -= n
            self.modified = True
        elif self.cy > 0:
            prev = self.lines[self.cy - 1]
            self.cx = len(prev)
            self.lines[self.cy - 1] = prev + self.lines.pop(self.cy)
            self.cy -= 1
            self.modified = True

    def cut_line(self):
        self.clip = self.lines[self.cy]
        if len(self.lines) > 1:
            self.lines.pop(self.cy)
        else:
            self.lines[0] = ''
        self.cx = 0
        self.modified = True
        self.status = 'Linha cortada'

    def paste_line(self):
        if self.clip is None:
            self.status = 'Nada para colar'
            return
        self.lines.insert(self.cy, self.clip)
        self.cy += 1
        self.modified = True

    def search(self):
        q = self.ask('Buscar: ', self.last_search)
        if not q:
            return
        self.last_search = q
        n = len(self.lines)
        for i in range(1, n + 1):
            y = (self.cy + i) % n
            start = self.cx + 1 if y == self.cy and i == n else 0
            pos = self.lines[y].find(q, start if y == self.cy else 0)
            if pos >= 0:
                self.cy, self.cx = y, pos
                self.status = 'Encontrado na linha %d' % (y + 1)
                return
        self.status = '"%s" nao encontrado' % q

    def goto(self):
        q = self.ask('Ir para linha: ')
        if q and q.isdigit():
            self.cy = int(q) - 1
            self.cx = 0

    def save(self):
        try:
            with open(self.fname, 'w') as f:
                f.write('\n'.join(self.lines))
            self.modified = False
            self.status = 'Salvo: %d linhas em %s' % (len(self.lines), self.fname)
            return True
        except OSError as e:
            self.status = 'Erro ao salvar: ' + str(e)
            return False

    # ---------- autocompletar ----------
    def _palavra_antes(self):
        """Texto identificador (com pontos) imediatamente antes do cursor."""
        ln = self.lines[self.cy][:self.cx]
        i = len(ln)
        while i > 0 and (ln[i - 1].isalpha() or ln[i - 1].isdigit() or ln[i - 1] in '_.'):
            i -= 1
        return ln[i:]

    def _candidatos(self, palavra):
        if '.' in palavra:
            obj, _, pref = palavra.rpartition('.')
            nomes = []
            try:
                mod = sys.modules.get(obj)
                if mod is None:
                    mod = __import__(obj)
                    for parte in obj.split('.')[1:]:
                        mod = getattr(mod, parte)
                nomes = dir(mod)
            except Exception:
                nomes = []
            if not nomes:                                   # objeto desconhecido: tenta um tipo basico
                nomes = sorted(set(dir(str) + dir(list) + dir(dict)))
            return sorted(n for n in nomes if n.startswith(pref) and not n.startswith('__')), pref
        pref = palavra
        nomes = set(PALAVRAS)
        nomes.update(n for n in dir(__import__('builtins')) if not n.startswith('_'))
        nomes.update(sys.modules.keys())
        for ln in self.lines:                                # identificadores do proprio arquivo
            tok = ''
            for ch in ln + ' ':
                if ch.isalpha() or ch.isdigit() or ch == '_':
                    tok += ch
                else:
                    if len(tok) > 2 and not tok[0].isdigit():
                        nomes.add(tok)
                    tok = ''
        try:
            nomes.update(n[:-3] for n in os.listdir('/') if n.endswith('.py'))
        except OSError:
            pass
        nomes.discard(pref)
        return sorted(n for n in nomes if n.startswith(pref)), pref

    def _modulos(self):
        nomes = set(n for n in sys.modules.keys() if '.' not in n and not n.startswith('_'))
        nomes.update(('time', 'os', 'sys', 'math', 'random', 'json', 'machine', 'network', 'gc', 'framebuf', 'ui', 'canvas',
                      'term', 'storage', 'bateria', 'tarefas', 'web', 'tempo', 'amiibo', 'pn532', 'requests', 'asyncio'))
        try:
            nomes.update(n[:-3] for n in os.listdir('/') if n.endswith('.py') and n not in ('main.py', 'boot.py'))
        except OSError:
            pass
        return sorted(nomes)

    def completar(self):
        """Tab depois de uma palavra: completa o prefixo comum e, se sobrar duvida, mostra a lista."""
        palavra = self._palavra_antes()
        antes = self.lines[self.cy][:self.cx]
        if not palavra and antes.rstrip().split(' ')[-1] in ('import', 'from') and antes.endswith(' '):
            cands, pref = self._modulos(), ''                     # 'import ' + Tab: lista os modulos
        elif not palavra or palavra.endswith('..'):
            self.insert(TAB)
            return
        else:
            cands, pref = self._candidatos(palavra)
        if not cands:
            self.status = 'sem sugestao para "%s"' % palavra[-20:]
            return
        comum = cands[0]
        for c in cands[1:]:
            while not c.startswith(comum):
                comum = comum[:-1]
        if len(comum) > len(pref):
            self.insert(comum[len(pref):])
            pref = comum
        if len(cands) == 1:
            if palavra.rpartition('.')[0] in sys.modules and callable(getattr(sys.modules[palavra.rpartition('.')[0]], cands[0], None)):
                self.insert('(')
            return
        self.clamp(); self.redraw()
        escolha = self._popup(cands, pref)
        if escolha:
            self.insert(escolha[len(pref):])

    def _popup(self, cands, pref):
        """Lista de ate 6 sugestoes perto do cursor. Setas/Tab mudam, Enter escolhe, Esc cancela."""
        n = min(6, len(cands))
        larg = min(COLS - 2, max(len(c) for c in cands[:40]) + 2)
        larg = max(larg, 12)
        linha = self.cy - self.top + 1
        if linha + n > ROWS:
            linha = max(0, self.cy - self.top - n)
        col = max(0, min(self.cx - self.left - len(pref), COLS - larg))
        sel, topo = 0, 0
        while True:
            for i in range(n):
                k = topo + i
                item = (' ' + cands[k])[:larg] if k < len(cands) else ''
                if k == sel:
                    ui.text(col, linha + i, ui.pad(item, larg), ui.BG, tema.VERDE)
                else:
                    ui.text(col, linha + i, ui.pad(item, larg), ui.FG, ui.ACC)
            ui.text(0, STATUS_ROW, ui.pad(' %d opcoes  Enter escolhe  Esc sai' % len(cands), COLS), tema.BRANCO, tema.SEL)
            k = ui.getkey()
            if k in ('down', '\t'):
                sel = (sel + 1) % len(cands)
            elif k == 'up':
                sel = (sel - 1) % len(cands)
            elif k == 'enter':
                self.shown = {}
                return cands[sel]
            elif k == 'esc' or ui.is_char(k) or k in ('\x08', '\x7f', 'left', 'right'):
                self.shown = {}
                if ui.is_char(k):
                    self.insert(k)
                return None
            if sel < topo:
                topo = sel
            if sel >= topo + n:
                topo = sel - n + 1

    # ---------- comandos Esc+letra ----------
    def command(self, c):
        c = c.upper()
        if c == 'S':
            self.save()
        elif c == 'X':
            if self.modified:
                r = self.ask('Salvar antes de sair? (S/N/Esc) ')
                if r is None:
                    self.status = 'Cancelado'
                    return None
                if r.strip().upper().startswith('S'):
                    if not self.save():
                        return None
            return 'quit'
        elif c == 'R':
            if self.save():
                return 'run'
        elif c == 'W':
            self.search()
        elif c == 'G':
            self.goto()
        elif c == 'K':
            self.cut_line()
        elif c == 'U':
            self.paste_line()
        elif c == 'C':
            self.status = 'Linha %d/%d, coluna %d' % (self.cy + 1, len(self.lines), self.cx + 1)
        else:
            self.status = 'Esc+%s: comando desconhecido' % c
        return None

    # ---------- laço ----------
    def run(self):
        self.redraw(True)
        while True:
            k = ui.getkey()
            self.status = ''
            if k == 'alarme':
                self.redraw(True)
                continue
            if k == 'up':
                self.cy -= 1
            elif k == 'down':
                self.cy += 1
            elif k == 'left':
                if self.cx > 0:
                    self.cx -= 1
                elif self.cy > 0:
                    self.cy -= 1; self.cx = len(self.lines[self.cy])
            elif k == 'right':
                if self.cx < len(self.lines[self.cy]):
                    self.cx += 1
                elif self.cy < len(self.lines) - 1:
                    self.cy += 1; self.cx = 0
            elif k == 'enter':
                self.newline()
            elif k == 'esc':
                self.status = 'Esc+ ?'
                self.draw_status()
                k2 = ui.getkey()
                self.status = ''
                if k2 == 'esc' or len(k2) != 1:
                    self.status = 'Cancelado'
                else:
                    r = self.command(k2)
                    if r:
                        return r
            elif k in CTRL:                         # Ctrl+letra pelo USB
                r = self.command(CTRL[k])
                if r:
                    return r
            elif k in ('\x08', '\x7f'):
                self.backspace()
            elif k == '\t':
                self.completar()
            elif ui.is_char(k):
                self.insert(k)
            self.clamp()
            self.redraw()


def run_file(fname):
    """Executa um arquivo mostrando a saida no terminal; volta ao apertar Enter.
    Esc 3x rapido interrompe o programa (tecla de panico)."""
    T.TERM.clear()
    print('--- %s ---  (Esc 3x interrompe)' % fname)
    T.KB.panic_enabled = True
    try:
        exec(open(fname).read(), {'__name__': '__main__'})
    except KeyboardInterrupt:
        print('\n*** Interrompido pelo usuario ***')
    except Exception as e:
        if hasattr(sys, 'print_exception'):
            sys.print_exception(e)
        else:
            print(repr(e))
    finally:
        T.KB.panic_enabled = False
    print('--- fim ---')
    ui.flush_keys()
    ui.wait_key()


def run(fname):
    """Abre o editor. Devolve 'run' se o usuario pediu para executar."""
    if T.TERM is None:
        print("terminal nao iniciado: chame term.start() antes")
        return
    result = Editor(fname).run()
    if result == 'run':
        run_file(fname)
    return result