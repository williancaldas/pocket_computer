# circuitos.py — app "Circuitos" (categoria Estudo): calculadoras de eletronica, cores do resistor, pinos do
# XIAO (com o que este Mirim usa em cada um) e perguntas
#
# Nos campos das calculadoras valem os prefixos m, k e M: 20m, 4k7, 4.7k, 1M. A virgula vale como ponto.
# As perguntas fixas ficam em /sd/perguntas/circuitos.txt (formato no quiz.py); as outras sao sorteadas.

import ui, storage, quiz
import painel as P

PERGUNTAS = storage.MOUNT + '/perguntas/circuitos.txt'
E12 = (10, 12, 15, 18, 22, 27, 33, 39, 47, 56, 68, 82)
# as cores de verdade das faixas (por isso nao vem do tema.py)
CORES = (('preto', (24, 24, 24)), ('marrom', (130, 72, 30)), ('vermelho', (216, 36, 30)), ('laranja', (250, 130, 20)),
         ('amarelo', (250, 220, 40)), ('verde', (30, 160, 70)), ('azul', (40, 90, 220)), ('violeta', (150, 70, 200)),
         ('cinza', (130, 130, 130)), ('branco', (240, 240, 240)), ('ouro', (206, 160, 50)), ('prata', (190, 196, 204)))
OURO, PRATA = 10, 11
MULT = (PRATA, OURO, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9)       # multiplicador: x0.01, x0.1, x1, x10...
TOL = ((1, 1), (2, 2), (OURO, 5), (PRATA, 10))            # (cor, % de tolerancia)


# ---------------- numeros ----------------
def num(s):
    """'4k7' -> 4700.0; None se vazio ou invalido."""
    s = s.strip().replace(',', '.').replace('K', 'k').replace('R', 'r').replace('ohm', '')
    for ch, f in (('k', 1e3), ('M', 1e6), ('m', 1e-3), ('u', 1e-6), ('r', 1.0)):
        if ch in s:
            a, _, b = s.partition(ch)
            s = a + ('.' + b if b else '')
            break
    else:
        f = 1.0
    try:
        v = float(s) * f
        return v if v >= 0 else None
    except ValueError:
        return None


def mostra(v, un=''):
    """4700, 'ohm' -> '4.7 kohm'."""
    if v == 0:
        return '0 ' + un
    ps = (('u', 1e-6), ('m', 1e-3), ('', 1.0), ('k', 1e3), ('M', 1e6))
    i = 0
    while i < len(ps) - 1 and v >= 999.5 * ps[i][1]:
        i += 1
    x = v / ps[i][1]
    s = '%.2f' % x if x < 9.995 else '%.1f' % x if x < 99.95 else '%d' % int(x + 0.5)
    if '.' in s:
        s = s.rstrip('0').rstrip('.')
    return ('%s %s%s' % (s, ps[i][0], un)).rstrip()


def zeros(n):
    return 'nenhum zero' if n == 0 else '1 zero' if n == 1 else '%d zeros' % n


def comercial(r):
    """O menor valor da serie E12 que nao e menor que r."""
    e = -1
    while e < 9:
        for b in E12:
            v = b * 10 ** e
            if v >= r * 0.9999:
                return v
        e += 1
    return r


# ---------------- resistor ----------------
def valor(f):
    """Faixas (d1, d2, multiplicador, tolerancia) -> ohms."""
    e = {OURO: -1, PRATA: -2}.get(f[2], f[2])
    return (10 * f[0] + f[1]) * 10 ** e


def faixas(v, tol=OURO):
    """Ohms -> faixas, com dois algarismos."""
    e = -2
    while e < 9 and v / 10 ** e >= 99.5:
        e += 1
    d = int(v / 10 ** e + 0.5)
    if d < 10:
        return None
    return [d // 10, d % 10, {-1: OURO, -2: PRATA}.get(e, e), tol]


def nomes(f):
    return ', '.join([CORES[i][0] for i in f])


def resistor(f, y, sel=-1):
    """Desenha o resistor; devolve o y de baixo."""
    c = P.c
    c.rect(40, y + 23, 240, 5, P.CINZA, True)
    c.rect(76, y + 4, 168, 43, P.rgb(214, 186, 140), True)
    c.rect(70, y, 30, 51, P.rgb(214, 186, 140), True)
    c.rect(220, y, 30, 51, P.rgb(214, 186, 140), True)
    for n, (x, a) in enumerate(((78, 0), (116, 4), (150, 4), (228, 0))):
        c.rect(x, y + a, 14, 51 - 2 * a, P.rgb(*CORES[f[n]][1]), True)
        if n == sel:
            c.rect(x - 3, y - 6, 20, 63, P.VERDE)
    return y + 58


def cores():
    f, s, erro = [4, 7, 2, OURO], 0, ''
    while True:
        P.moldura('CORES DO RESISTOR', rodape='Setas mudam  Enter valor  Esc')
        P.quadro(8, 24, P.W - 16, 88)
        resistor(f, 42, s)
        P.grande(mostra(valor(f), 'ohm'), 122, P.VERDE, 3)
        t = dict(TOL)[f[3]]
        P.centro('tolerancia de %d%%: de %s a %s' % (t, mostra(valor(f) * (1 - t / 100)), mostra(valor(f) * (1 + t / 100))), 154, P.DIM)
        for n, nome in enumerate(('1o numero', '2o numero', 'zeros', 'margem')):
            x = 8 + n * 78
            P.texto(nome, x, 174, P.DIM, 10)
            P.texto(CORES[f[n]][0], x, 188, P.VERDE if n == s else P.TXT)
        P.texto(erro, 8, 208, P.LARANJA)
        erro = ''
        P.mostra()
        k = ui.getkey()
        if k == 'esc':
            return
        if k in ('left', 'right'):
            s = (s + (1 if k == 'right' else -1)) % 4
        elif k in ('up', 'down'):
            op = MULT if s == 2 else [c for c, _ in TOL] if s == 3 else list(range(1 if s == 0 else 0, 10))
            f[s] = op[(op.index(f[s]) + (1 if k == 'up' else -1)) % len(op)]
        elif k == 'enter':
            t = ui.prompt('Cores do resistor', 'Valor em ohms (330, 4k7, 1M):')
            if t:
                v = num(t)
                novo = faixas(v, f[3]) if v and v < 99e9 else None
                if novo:
                    f = novo
                else:
                    erro = 'Nao entendi o valor ' + t


# ---------------- calculadoras ----------------
def formulario(titulo, dica, campos, calc):
    """campos = [[rotulo, texto], ...]; calc(valores) devolve [(texto, cor), ...] a cada tecla."""
    sel = 0
    while True:
        P.moldura(titulo, rodape='Setas mudam de campo  Esc volta')
        P.texto(dica, 8, 22, P.DIM, 38)
        for i, (rot, txt) in enumerate(campos):
            y = 38 + i * 22
            P.texto(rot, 8, y + 6, P.VERDE if i == sel else P.TXT, 20)
            P.quadro(176, y, 136, 19, False)
            if i == sel:
                P.c.rect(176, y, 136, 19, P.VERDE_ESC)
                P.c.rect(184 + len(txt) * 8, y + 5, 7, 10, P.VERDE, True)
            P.c.text(txt, 184, y + 6, P.BRANCO)
        y = 38 + len(campos) * 22 + 8
        vals = [num(t) for _, t in campos]
        ruim = [r for (r, t), v in zip(campos, vals) if t and v is None]
        for t, cor in ([('Nao entendi: ' + ruim[0], P.LARANJA)] if ruim else calc(vals)):
            y = P.paragrafo(t, 8, y, cor, 38, 3, 12) + 2
        P.mostra()
        k = ui.getkey()
        if k == 'esc':
            return
        if k in ('up', 'down', 'enter', '\t'):
            sel = (sel + (-1 if k == 'up' else 1)) % len(campos)
        elif k in ('\x08', '\x7f'):
            campos[sel][1] = campos[sel][1][:-1]
        elif ui.is_char(k) and k != ' ' and len(campos[sel][1]) < 14:
            campos[sel][1] += k


def calc_ohm(v):
    u, i, r = v
    if [u, i, r].count(None) != 1:
        return [('Preencha dois campos e deixe um vazio.', P.AMARELO)]
    if i == 0 and u is not None or r == 0 and u is not None:
        return [('Esse campo nao pode ser zero.', P.LARANJA)]
    if u is None:
        u = i * r
        res = 'Tensao = ' + mostra(u, 'V')
        conta = 'V = I x R'
    elif i is None:
        i = u / r
        res = 'Corrente = ' + mostra(i, 'A')
        conta = 'I = V : R'
    else:
        r = u / i
        res = 'Resistencia = ' + mostra(r, 'ohm')
        conta = 'R = V : I'
    return [(res, P.VERDE), (conta, P.DIM), ('Potencia = %s  (P = V x I)' % mostra(u * i, 'W'), P.TXT), potencia(u * i)]


def potencia(p):
    """Que resistor aguenta: o dobro da potencia calculada."""
    for lim, nome in ((0.125, '1/4 W'), (0.25, '1/2 W'), (0.5, '1 W'), (1, '2 W'), (2.5, '5 W')):
        if p <= lim:
            return 'Um resistor de %s aguenta com folga.' % nome, P.DIM
    return 'Esquenta muito: use um resistor de potencia.', P.LARANJA


def calc_led(v):
    if None in v:
        return [('Preencha os tres campos.', P.AMARELO)]
    vf, vl, i = v
    if vf <= vl:
        return [('A fonte precisa ter mais tensao que o LED.', P.LARANJA)]
    if not i:
        return [('A corrente nao pode ser zero.', P.LARANJA)]
    r = (vf - vl) / i
    rc = comercial(r)
    ir = (vf - vl) / rc
    f = faixas(rc)
    s = [('Resistor = ' + mostra(r, 'ohm'), P.VERDE), ('R = (fonte - LED) : corrente', P.DIM),
         ('Valor comum: %s  (%s)' % (mostra(rc, 'ohm'), mostra(ir, 'A')), P.TXT)]
    if f:
        s.append(('Cores: ' + nomes(f), P.TXT))
    s.append(potencia((vf - vl) * ir))
    if ir > 0.02:
        s.append(('Mais de 20 mA: nao ligue direto num pino do XIAO.', P.LARANJA))
    return s


def calc_divisor(v):
    vi, r1, r2, vo = v
    if v.count(None) != 1:
        return [('Preencha tres campos e deixe um vazio.', P.AMARELO)]
    try:
        if vo is None:
            vo = vi * r2 / (r1 + r2)
            res = 'Saida = ' + mostra(vo, 'V')
        elif vi is None:
            vi = vo * (r1 + r2) / r2
            res = 'Entrada = ' + mostra(vi, 'V')
        elif vo >= vi:
            return [('A saida e sempre menor que a entrada.', P.LARANJA)]
        elif r1 is None:
            r1 = r2 * (vi - vo) / vo
            res = 'R1 = ' + mostra(r1, 'ohm')
        else:
            r2 = r1 * vo / (vi - vo)
            res = 'R2 = ' + mostra(r2, 'ohm')
        i = vi / (r1 + r2)
    except ZeroDivisionError:
        return [('Esse campo nao pode ser zero.', P.LARANJA)]
    s = [(res, P.VERDE), ('Saida = entrada x R2 : (R1 + R2)', P.DIM), ('Gasta %s o tempo todo' % mostra(i, 'A'), P.TXT)]
    s.append(('Passa de 3.3 V: nao ligue num pino do XIAO.', P.LARANJA) if vo > 3.3 else
             ('Ate 3.3 V: pode ir num pino do XIAO.', P.DIM))
    return s


# ---------------- pinos do XIAO ----------------
ESQ = (('D0', 1), ('D1', 2), ('D2', 3), ('D3', 4), ('D4', 5), ('D5', 6), ('D6', 43))
DIR = (('5V', None), ('GND', None), ('3V3', None), ('D10', 9), ('D9', 8), ('D8', 7), ('D7', 44))
ALIM = {'5V': 'So tem 5 V com o USB ligado.', 'GND': 'O terra (0 V) de todas as pecas.',
        '3V3': 'Saida de 3.3 V para o display, o teclado e os modulos.'}


def usos():
    """{gpio: uso}, lido das constantes deste Mirim (vale para a placa e para a protoboard)."""
    import term as T
    import bateria
    d = {}
    for mod, nome, t in ((T, 'LCD_SCK', 'SCK: relogio do display e do cartao SD'),
                         (T, 'LCD_MOSI', 'MOSI: dados para display e cartao SD'),
                         (storage, 'SD_MISO', 'MISO: dados que vem do cartao SD'),
                         (storage, 'SD_CS', 'CS: escolhe o cartao SD'), (T, 'LCD_DC', 'DC do display: comando ou dado'),
                         (T, 'LCD_CS', 'CS: escolhe o display'), (T, 'KB_SDA', 'SDA: dados do I2C (teclado e NFC)'),
                         (T, 'KB_SCL', 'SCL: relogio do I2C (teclado e NFC)'),
                         (bateria, 'PIN_BAT', 'Tensao da bateria, por um divisor'),
                         (bateria, 'PIN_NTC', 'Temperatura da bateria (NTC)')):
        g = getattr(mod, nome, None)
        if g is not None:
            d[g] = t
    return d


def pinos():
    uso = usos()
    lado, n = 0, 0
    while True:
        P.moldura('PINOS DO XIAO', 'USB PARA CIMA', P.DIM, rodape='Setas escolhem  Esc volta')
        P.c.rect(112, 26, 96, 126, P.FUNDO_Q, True)
        P.c.rect(112, 26, 96, 126, P.LINHA)
        P.c.rect(142, 20, 36, 14, P.CINZA, True)
        P.centro('XIAO', 80, P.DIM)
        P.centro('ESP32-S3', 94, P.DIM)
        for l, col in enumerate((ESQ, DIR)):
            for i, (nome, g) in enumerate(col):
                y = 38 + i * 16
                aqui = (l, i) == (lado, n)
                cor = P.VERDE if aqui else P.TXT if g in uso or g is None else P.DIM
                x = 106 if l == 0 else 206
                P.c.rect(x, y, 8, 8, cor, True)
                if l == 0:
                    P.direita(nome, 100, y, cor)
                    P.texto('GPIO%d' % g, 16, y, cor if aqui else P.CINZA)
                else:
                    P.texto(nome, 220, y, cor)
                    P.texto('GPIO%d' % g if g else 'energia', 256, y, cor if aqui else P.CINZA)
        nome, g = (ESQ, DIR)[lado][n]
        P.c.hline(8, 160, P.W - 16, P.LINHA)
        P.texto(nome + (' = GPIO%d' % g if g else ''), 8, 168, P.VERDE)
        if g is None:
            P.paragrafo(ALIM[nome], 8, 182, P.TXT, 38, 2, 12)
        else:
            P.texto(uso.get(g, 'Livre' + (' (o GPS opcional usa este)' if g == 43 else '')), 8, 182, P.TXT, 38)
            P.texto('Faz: digital, PWM, ' + ('analogico e toque' if g < 10 else 'serial TX' if g == 43 else 'serial RX'), 8, 196, P.DIM, 38)
            P.texto('Aguenta no maximo 3.3 V', 8, 210, P.DIM)
        P.mostra()
        k = ui.getkey()
        if k == 'esc':
            return
        if k in ('left', 'right'):
            lado = 0 if k == 'left' else 1
        elif k in ('up', 'down'):
            n = (n + (1 if k == 'down' else -1)) % 7


# ---------------- perguntas sorteadas ----------------
def um(l):
    return l[quiz.sorteio(0, len(l) - 1)]


def opcoes(certa, outras, n=4):
    """A certa e ate n - 1 erradas, sem repetir."""
    l = [certa]
    for o in quiz.embaralha(list(outras)):
        if o not in l and len(l) < n:
            l.append(o)
    return l


def q_resistor():
    r = um(E12) * 10 ** quiz.sorteio(0, 4)
    f = faixas(r)
    troca = (10 * f[1] + f[0]) * 10 ** f[2]
    ops = opcoes(mostra(r, 'ohm'), [mostra(x, 'ohm') for x in (r * 10, r / 10, r * 100, troca) if x >= 1])
    return ('Cores do resistor', 'Qual e o valor deste resistor?', ops,
            '%s: %d, %d e %s.' % (nomes(f[:3]), f[0], f[1], zeros(f[2])), lambda y: resistor(f, y + 4))


def q_cores():
    r = um(E12) * 10 ** quiz.sorteio(0, 4)
    f = faixas(r)
    n = lambda a, b, m: nomes((a, b, m))
    ops = opcoes(n(*f[:3]), [n(f[0], f[1], f[2] + 1), n(f[1], f[0], f[2]), n(f[0], f[1], (f[2] + 2) % 8), n(f[0], (f[1] + 3) % 10, f[2])])
    return ('Cores do resistor', 'Quais sao as tres primeiras faixas de um resistor de %s?' % mostra(r, 'ohm'), ops,
            '%d = %s, %d = %s, e %s para %s.' % (f[0], CORES[f[0]][0], f[1], CORES[f[1]][0], CORES[f[2]][0], zeros(f[2])), None)


def q_ohm():
    r, i = um((100, 220, 330, 470, 1000, 2200)), um((2, 5, 10, 20)) / 1000
    u = r * i
    q = quiz.sorteio(0, 2)
    if q == 0:
        t, c, un, e = 'Passam %s por um resistor de %s. Qual e a tensao nele?' % (mostra(i, 'A'), mostra(r, 'ohm')), u, 'V', 'V = I x R'
    elif q == 1:
        t, c, un, e = 'Um resistor de %s recebe %s. Qual e a corrente?' % (mostra(r, 'ohm'), mostra(u, 'V')), i, 'A', 'I = V : R'
    else:
        t, c, un, e = 'Com %s passam %s. Qual e a resistencia?' % (mostra(u, 'V'), mostra(i, 'A')), r, 'ohm', 'R = V : I'
    return ('Lei de Ohm', t, opcoes(mostra(c, un), [mostra(c * x, un) for x in (10, 0.1, 2, 0.5)]),
            '%s. Aqui, %s = %s x %s.' % (e, mostra(u, 'V'), mostra(i, 'A'), mostra(r, 'ohm')), None)


def q_divisor():
    vi = um((6, 9, 12))
    a, b = um(((1, 1), (2, 1), (1, 2)))
    vo = vi * b / (a + b)
    return ('Divisor de tensao', 'Entrada de %d V, R1 = %dk e R2 = %dk (ligado ao terra). Qual e a saida em R2?' % (vi, 10 * a, 10 * b),
            opcoes(mostra(vo, 'V'), [mostra(x, 'V') for x in (vi * a / (a + b), vi / 4, vi * 3 / 4, vi, vi / 2)]),
            'Saida = entrada x R2 : (R1 + R2).', None)


def q_pino():
    todos = [p for p in ESQ + DIR if p[1]]
    nome, g = um(todos)
    if quiz.sorteio(0, 1):
        return ('Pinos do XIAO', 'No codigo, qual e o GPIO do pino %s?' % nome,
                opcoes('GPIO%d' % g, ['GPIO%d' % x[1] for x in todos]), '%s = GPIO%d.' % (nome, g), None)
    uso = usos()
    l = [(n, uso[x]) for n, x in todos if x in uso]
    nome, t = um(l)
    return ('Pinos do XIAO', 'Neste Mirim, qual pino do XIAO faz isto? ' + t, opcoes(nome, [n for n, _ in l]),
            '%s: %s.' % (nome, t), None)


def monta_rodada():
    """Dez perguntas: cinco sorteadas e cinco do arquivo (ou so sorteadas, sem o arquivo)."""
    try:
        fixas = quiz.embaralha(quiz.carrega(PERGUNTAS))[:5]
    except OSError:
        fixas = []
    fs = [q_resistor, q_cores, q_ohm, q_divisor, q_pino]
    qs = [f() for f in (fs if fixas else fs + fs)]
    return quiz.embaralha(qs + fixas)


def perguntas():
    while True:
        c, n = quiz.rodada('CIRCUITOS', monta_rodada())
        if n < 10:
            return
        antes, _ = quiz.guarda('circuitos', 'perguntas', c)
        if not quiz.placar('CIRCUITOS', c, n, 'Novo recorde!' if c > (antes or 0) else 'Recorde: %d' % antes if antes else ''):
            return


def run():
    if not storage.mounted():
        storage.mount()
    sel = 0
    ohm = [['Tensao (V)', '5'], ['Corrente (A)', ''], ['Resistencia (ohm)', '1k']]
    led = [['Fonte (V)', '3.3'], ['Tensao do LED (V)', '2'], ['Corrente (A)', '10m']]
    div = [['Entrada (V)', '4.2'], ['R1, em cima (ohm)', '100k'], ['R2, no terra (ohm)', '100k'], ['Saida (V)', '']]
    try:
        while True:
            rec = quiz.recordes('circuitos').get('perguntas')
            sel = P.lista('CIRCUITOS', [('Perguntas', '10 por rodada' + ('   recorde %d' % rec if rec else '')),
                                        ('Lei de Ohm', 'tensao, corrente e resistencia'),
                                        ('Resistor para LED', 'valor, cores e corrente'),
                                        ('Divisor de tensao', 'quatro campos: deixe um vazio'),
                                        ('Cores do resistor', 'das cores ao valor, e ao contrario'),
                                        ('Pinos do XIAO', 'o que este Mirim usa em cada um')], sel)
            if sel is None:
                return
            if sel == 0:
                perguntas()
            elif sel == 1:
                formulario('LEI DE OHM', 'Prefixos: 20m  4k7  1M', ohm, calc_ohm)
            elif sel == 2:
                formulario('RESISTOR PARA LED', 'Vermelho 2 V, azul e branco 3 V', led, calc_led)
            elif sel == 3:
                formulario('DIVISOR DE TENSAO', 'Entrada - R1 - saida - R2 - terra', div, calc_divisor)
            elif sel == 4:
                cores()
            else:
                pinos()
    finally:
        P.soltar()
