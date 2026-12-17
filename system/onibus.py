# onibus.py — app "Onibus": linhas de onibus do DF no Mirim (dados abertos da Semob-DF)
#
# Baixa todas as linhas uma vez (Wi-Fi) e depois funciona sem internet:
#   Buscar linha     pelo numero (0.111) ou parte do nome (papuda, gama)
#   Buscar bairro    regioes do DF (Taguatinga, Asa Norte...): as linhas que passam ali
#   Perto de mim     com o GPS: as paradas e as linhas mais perto
#   Favoritas        as linhas marcadas com F
# Numa linha: proximos horarios, todos os horarios, paradas, mapa do trajeto, onibus ao vivo (com internet)
# e "Acompanhar a viagem": escolha a parada onde vai descer e o GPS mostra onde voce esta no trajeto,
# quantas paradas faltam e avisa a hora de descer.
# Teclas no mapa: setas movem  + - zoom  S troca o sentido  A onibus ao vivo  Enter volta ao centro  Esc sai

import math, time, json, framebuf
from array import array
import ui, storage, canvas
import onibus_dados as D

W, H = canvas.W, canvas.H
rgb = canvas.rgb
FUNDO = rgb(9, 17, 19)
FUNDO_MAPA = rgb(6, 13, 15)
LINHA = rgb(38, 58, 60)
TXT = rgb(196, 214, 212)
DIM = rgb(105, 128, 128)
VERDE = rgb(72, 214, 150)
VERDE_ESC = rgb(30, 104, 76)
BRANCO = rgb(232, 248, 242)
LARANJA = rgb(240, 182, 92)
AMARELO = rgb(250, 220, 70)
AZUL = rgb(90, 176, 224)
VERMELHO = rgb(236, 96, 80)
COR_VIA = (rgb(70, 92, 92), rgb(56, 76, 78), rgb(36, 54, 56), rgb(36, 54, 56))
ZOOM = (1.2, 0.6, 0.3, 0.15, 0.08, 0.04, 0.02, 0.01, 0.006, 0.0035)   # pixels por metro
ESCALA = (50, 100, 200, 500, 1000, 2000, 5000, 10000, 10000, 20000)
FAV = '/onibus/favoritas.json'
VEL_ONIBUS = 20.0                                          # km/h medio para estimar o tempo (sem GPS)
VIVO_S = 30                   # ao vivo no mapa: pergunta a Semob a cada 30 s (os onibus mandam posicao ~1 vez por minuto)

c = None
mfb = None
_base = [None]
_ruas = [None, None]                                       # (nome do mapa do GPS, (vias, dx, dy))


def base():
    if _base[0] is None:
        _base[0] = D.Base()
    return _base[0]


def txt(s):
    return D.mapas.sem_acento(s or '')


def nome_parada(end, n=36, sem_acento=True):
    """Endereco da Semob -> nome curto: tira CEP, cidade e estado (sem acento para a tela do Mirim)."""
    partes = []
    for p in (end or '').split(','):
        p = p.strip()
        if not p or p.startswith('CEP') or p in ('Brasília', 'Brasilia', 'Distrito Federal', 'DF', 'Goiás'):
            continue
        partes.append(p)
    r = ', '.join(partes[:2]) or 'parada'
    r = (txt(r) if sem_acento else r)
    if len(r) > n:                                     # corta numa palavra inteira, sem ',' ou '/' sobrando no fim
        meio = r[n] not in ' ,/-'
        r = r[:n]
        if meio and ' ' in r[n // 2:]:
            r = r[:r.rindex(' ')]
    return r.rstrip(' ,/-')


def ler_fav():
    try:
        with open(storage.MOUNT + FAV) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def salvar_fav(v):
    try:
        with open(storage.MOUNT + FAV, 'w') as f:
            json.dump(v, f)
    except OSError:
        pass


def rotulo(l, larg=None):
    s = '%-6s %s' % (l[0], txt(l[1]))
    return s[:larg or ui.COLS - 2]


# ---------------- geometria ----------------
def acumulado(pts):
    acc = [0.0]
    for i in range(1, len(pts)):
        acc.append(acc[-1] + math.sqrt((pts[i][0] - pts[i - 1][0]) ** 2 + (pts[i][1] - pts[i - 1][1]) ** 2))
    return acc


def localizar(pts, acc, x, y, k=0, janela=40):
    """(metros ao longo do trajeto, metros fora dele, segmento) — procura perto do ultimo segmento e,
    perdido, no trajeto todo."""
    def busca(a, b):
        m = (1e18, 0, 0.0)
        for i in range(a, b):
            ax, ay = pts[i]
            dx, dy = pts[i + 1][0] - ax, pts[i + 1][1] - ay
            L = dx * dx + dy * dy
            f = 0.0 if L == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / L))
            d = (ax + dx * f - x) ** 2 + (ay + dy * f - y) ** 2
            if d < m[0]:
                m = (d, i, f)
        return m
    n = len(pts) - 1
    d, i, f = busca(max(0, k - 3), min(n, k + janela))
    if d > 80 * 80:
        d, i, f = busca(0, n)
    return acc[i] + (acc[i + 1] - acc[i]) * f, math.sqrt(d), i


# ---------------- mapa ----------------
def ruas_gps():
    """Ruas do mapa do app GPS (se houver), para o fundo: (vias, dx, dy) no sistema do DF."""
    try:
        import gps
        cfg = gps.ler_cfg()
        nome = cfg.get('mapa') or ''
        if not nome:
            return None
        if _ruas[0] != nome:
            m = gps.Mapa(gps.pasta() + '/' + nome + '.map')
            dx, dy = D.xy(m.proj.lat0, m.proj.lon0)
            _ruas[0], _ruas[1] = nome, (m.vias, dx, dy)
        return _ruas[1]
    except Exception:
        return None


def desenhar_mapa(fb, mw, mh, est):
    """est: x, y (centro), zoom, pts, feito (metros), paradas [(x, y, cor)], eu (x, y, rumo) ou None,
    onibus [(x, y)], destino (x, y) ou None."""
    fb.fill(FUNDO_MAPA)
    s = ZOOM[est['zoom']]
    px, py = est['x'], est['y']
    cx, cy = mw // 2, mh // 2
    r = (mw + mh) / s
    x0, x1, y0, y1 = px - r, px + r, py - r, py + r

    def tela(x, y):
        return int(cx + (x - px) * s), int(cy - (y - py) * s)

    rg = est.get('ruas')
    if rg and s >= 0.08:
        vias, ox, oy = rg
        for t, a0, b0, a1, b1, nome, p in vias:
            if a1 + ox < x0 or a0 + ox > x1 or b1 + oy < y0 or b0 + oy > y1:
                continue
            cor = COR_VIA[t] if t < 4 else COR_VIA[3]
            ax, ay = tela(p[0] + ox, p[1] + oy)
            for i in range(2, len(p), 2):
                bx, by = tela(p[i] + ox, p[i + 1] + oy)
                fb.line(ax, ay, bx, by, cor)
                ax, ay = bx, by
    pts = est['pts']
    acc = est.get('acc')
    feito = est.get('feito', -1)
    if pts:
        ax, ay = tela(*pts[0])
        for i in range(1, len(pts)):
            bx, by = tela(*pts[i])
            if not ((ax < -30 and bx < -30) or (ax > mw + 30 and bx > mw + 30) or
                    (ay < -30 and by < -30) or (ay > mh + 30 and by > mh + 30)):
                cor = VERDE_ESC if acc and acc[i] <= feito else VERDE
                fb.line(ax, ay, bx, by, cor)
                fb.line(ax + 1, ay, bx + 1, by, cor)
                fb.line(ax, ay + 1, bx, by + 1, cor)
            ax, ay = bx, by
        sx, sy = tela(*pts[0])
        fb.rect(sx - 3, sy - 3, 7, 7, BRANCO, True)
    grande = s >= 0.06                                         # longe: parada vira um ponto pequeno
    for x, y, cor in est.get('paradas', ()):
        qx, qy = tela(x, y)
        if -5 < qx < mw + 5 and -5 < qy < mh + 5:
            if grande:
                fb.ellipse(qx, qy, 3, 3, FUNDO_MAPA, True)
                fb.ellipse(qx, qy, 2, 2, cor, True)
            else:
                fb.rect(qx, qy, 2, 2, cor, True)
    d = est.get('destino')
    if d:
        qx, qy = tela(*d)
        fb.ellipse(qx, qy, 6, 6, LARANJA, True)
        fb.ellipse(qx, qy, 2, 2, FUNDO_MAPA, True)
    for b in est.get('onibus', ()):
        qx, qy = tela(b[0], b[1])
        if -6 < qx < mw + 6 and -6 < qy < mh + 6:
            fb.rect(qx - 4, qy - 3, 9, 7, AMARELO, True)
            fb.rect(qx - 4, qy - 3, 9, 7, FUNDO_MAPA, False)
            fb.hline(qx - 2, qy - 1, 5, FUNDO_MAPA)
    eu = est.get('eu')
    if eu:
        import gps
        gps.marcador(fb, *tela(eu[0], eu[1]), eu[2], BRANCO)
    m = ESCALA[est['zoom']]
    lw = int(m * s)
    fb.hline(mw - 6 - lw, mh - 6, lw, DIM)
    fb.vline(mw - 6 - lw, mh - 9, 4, DIM)
    fb.vline(mw - 7, mh - 9, 4, DIM)
    rot = '%dm' % m if m < 1000 else '%dkm' % (m // 1000)
    fb.text(rot, mw - 6 - len(rot) * 8, mh - 18, DIM)
    fb.text('N', mw - 12, 4, LARANJA)


def zoom_para(pts, mw, mh):
    """Zoom que mostra o trajeto inteiro."""
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    lx, ly = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
    for z in range(len(ZOOM)):
        if lx * ZOOM[z] < mw - 16 and ly * ZOOM[z] < mh - 16:
            return z, (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    return len(ZOOM) - 1, (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2


def mover(est, k, mw):
    passo = (mw / 4) / ZOOM[est['zoom']]
    if k == 'up':
        est['y'] += passo
    elif k == 'down':
        est['y'] -= passo
    elif k == 'left':
        est['x'] -= passo
    elif k == 'right':
        est['x'] += passo
    elif k in ('+', '='):
        est['zoom'] = max(0, est['zoom'] - 1)
    elif k in ('-', '_'):
        est['zoom'] = min(len(ZOOM) - 1, est['zoom'] + 1)
    else:
        return False
    return True


def hora_local():
    lt = D.agora()
    return '%02d:%02d' % (lt[3], lt[4]) if lt[0] >= 2025 else ''


# ---------------- rede ----------------
def conectar():
    """Liga o Wi-Fi (rede salva ou o hotspot do celular). Devolve '' ou o motivo."""
    import gps, gps_online as O
    if O.conectado():
        return ''
    ui.screen('Onibus: conectando', 'Esc cancela')
    escreve(0, ui.Y0 + 3, 'Ligando o Wi-Fi...', T_BRANCO)
    y = [ui.Y0 + 3 + LH + 4]

    def mostra(s):
        if y[0] > Y_FIM - 8:
            return
        escreve(0, y[0], ui.pad(s[:ui.COLS], ui.COLS), T_CINZA)
        y[0] += LH
    return O.rede(gps.ler_cfg(), mostra)


def ao_vivo(cd):
    """Onibus da linha agora: (lista, hora de referencia) ou levanta OSError."""
    e = conectar()
    if e:
        raise OSError(e)
    return D.ao_vivo(cd)


# ---------------- telas ----------------
def baixar():
    ui.screen('Onibus: baixar as linhas do DF', 'Esc cancela antes de comecar')
    if not storage.mounted():
        aviso('Onibus', [('Sem cartao SD.', T_AMARELO), '', 'As linhas ficam em /sd/onibus.'])
        return False
    e = conectar()
    if e:
        aviso('Onibus', [('Sem internet', T_AMARELO), (e, T_CINZA), '',
                         'Salve uma rede no app Web (Config) ou ligue o hotspot do celular no GPS.'])
        return False
    ui.screen('Onibus: baixando da Semob-DF', 'leva uns 25 minutos')
    y = ui.Y0 + 3
    escreve(0, y, 'Linhas, paradas e horarios do DF', T_BRANCO)
    escreve(0, y + LH, 'dados abertos da Semob-DF', T_CINZA)
    yb = y + 4 * LH
    larg = W - 2 * ui.X0
    t0 = time.ticks_ms()

    def progresso(t, f=None):
        escreve(0, yb, ui.pad(t[:ui.COLS], ui.COLS), T_CLARO)
        if f is not None:
            n = int(larg * min(1.0, f))
            d = ui.lcd()
            d.fill_rect(ui.X0, yb + LH + 4, larg, 8, _c565(30, 44, 44))
            d.fill_rect(ui.X0, yb + LH + 4, n, 8, T_MARCA)
            escreve(0, yb + 2 * LH + 8, ui.pad('%d%%' % int(100 * min(1.0, f)), 6), T_AMARELO)
        seg = time.ticks_diff(time.ticks_ms(), t0) // 1000
        escreve(ui.COLS - 12, yb + 2 * LH + 8, '%12s' % ('%d min %02d s' % (seg // 60, seg % 60)), T_CINZA)
    try:
        inf = D.baixar(progresso)
    except Exception as e:
        aviso('Onibus', [('Nao baixou', T_AMARELO), (str(e), T_CINZA), '', 'Os dados antigos (se houver) ficaram.'])
        return False
    finally:
        try:
            import gps_online
            gps_online.desligar()
        except Exception:
            pass
    _base[0] = None
    aviso('Onibus', [('Pronto!', T_MARCA), '', ('%d linhas  %d itinerarios' % (inf['linhas'], inf['itinerarios']), T_BRANCO),
                     ('%d paradas  %d horarios' % (inf['paradas'], inf['horarios']), T_BRANCO),
                     ('em %d min' % (inf['segundos'] // 60), T_CINZA), '', 'Funciona sem internet daqui em diante.'])
    return True


def lista_linhas(titulo, ls, extra=None):
    """Lista de linhas; Enter abre. extra: texto a mais por linha (ex.: distancia)."""
    if not ls:
        aviso(titulo, [('Nenhuma linha encontrada.', T_AMARELO)])
        return
    sel = 0
    itens = [item_linha(l, extra[i].strip() if extra else '') for i, l in enumerate(ls)]
    while True:
        i = escolher(titulo[:30], itens, sel, cab=[('%d linhas' % len(ls), T_CINZA)], rodape='setas  Enter abre  Esc volta')
        if i is None:
            return
        sel = i
        abrir_linha(ls[i])


def escolher_sentido(l, titulo='Sentido'):
    its = l[4]
    if len(its) == 1:
        return its[0]
    i = escolher('%s %s' % (titulo, l[0]),
                 [[[(0, D.NOME_SENTIDO.get(it[0], it[0]).upper(), T_LARANJA), (10, '%.1f km' % it[3], T_CINZA)]] for it in its],
                 cab=[(t, T_BRANCO) for t in quebrar(txt(l[1]), ui.COLS, 2)])
    return None if i is None else its[i]


# cores do texto nas telas de lista (RGB565 normal, como o ui.text usa): o verde do terminal fica so nos destaques
def _c565(r, g, b):
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


T_BRANCO = _c565(236, 244, 240)
T_CLARO = _c565(186, 204, 200)
T_CINZA = _c565(104, 122, 122)
T_LARANJA = _c565(250, 178, 84)
T_AMARELO = _c565(255, 222, 60)
T_FUNDO_PROX = _c565(70, 58, 0)


LH = 11                                                # altura da linha nas telas de horarios (o ui usa 8)
Y_FIM = H - ui.BAR - ui.B - 3                          # fim da area de conteudo


def escreve(col, y, s, cor, fundo=None):
    ui.lcd().text(ui.X0 + col * 8, y, txt(s)[:ui.COLS - col], cor, ui.BG if fundo is None else fundo)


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


T_SEL = _c565(16, 50, 38)                              # fundo do item escolhido
T_MARCA = _c565(72, 214, 150)                          # barrinha verde a esquerda do item escolhido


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
    """Lista colorida no estilo das telas de horarios. Devolve o indice, a tecla de `teclas` ou None (Esc)."""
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


def item_linha(l, extra=''):
    """Linha de onibus na lista: numero em laranja (e o extra, ex.: distancia, a direita) e o nome embaixo."""
    seg = [(0, l[0], T_LARANJA)]
    if extra:
        seg.append((ui.COLS - len(extra) - 1, extra, T_AMARELO))
    return [seg, [(0, txt(l[1])[:ui.COLS - 1], T_CLARO)]]


def proximos_horarios(B, l):
    """Proximo horario grande de cada sentido, quanto falta e os seguintes."""
    lt = D.agora()
    agora = lt[3] * 60 + lt[4]
    ui.screen('Proximos horarios ' + l[0], 'Esc volta')
    y = ui.Y0 + 1
    for s in quebrar(txt(l[1]), ui.COLS, 2):
        escreve(0, y, s, T_BRANCO)
        y += LH
    escreve(0, y, 'R$ %.2f  %s' % (l[2], l[3]), T_CINZA)
    y += LH
    for it in l[4]:
        if y > Y_FIM - 60:
            break
        y += 4
        separador(y)
        y += 6
        ms, tempo, dia = B.proximas(l[0], it[0], lt, 7)
        nome = D.NOME_SENTIDO.get(it[0], it[0]).upper()
        escreve(0, y, nome, T_LARANJA)
        escreve(len(nome) + 2, y, D.DIAS[dia] + (('   viagem ~%d min' % tempo) if tempo else ''), T_CINZA)
        y += LH + 3
        if not ms:
            escreve(1, y, 'sem horario hoje', T_CINZA)
            y += LH * 2
            continue
        grande(1, y, D.hhmm(ms[0]), T_BRANCO if ms[0] < 1440 else T_CLARO)
        escreve(13, y, 'proximo' if ms[0] < 1440 else 'amanha', T_CINZA)
        escreve(13, y + 9, 'em ' + tempo_txt(ms[0] - agora), T_AMARELO)
        y += 16 + 7
        escreve(1, y, 'depois', T_CINZA)
        col = 8
        for m in ms[1:7]:
            if col + 5 > ui.COLS:
                break
            escreve(col, y, D.hhmm(m), T_CLARO if m < 1440 else T_CINZA)
            col += 6
        y += LH
    ui.getkey()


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


def tempo_txt(m):
    m = int(m)
    return '%d min' % m if m < 60 else '%dh%02d' % (m // 60, m % 60)


def todos_horarios(B, l):
    """Todos os horarios em grade: a hora a esquerda (laranja) e os minutos ao lado. Nos dias que incluem hoje,
    os que ja passaram ficam apagados e o proximo fica em destaque."""
    hs = B.horarios(l[0])
    if not hs:
        aviso('Horarios ' + l[0], [('Sem horarios cadastrados.', T_AMARELO)])
        return
    lt = D.agora()
    agora, hoje = lt[3] * 60 + lt[4], lt[6]
    ls = []                                              # cada linha: [(coluna, texto, cor, fundo)]
    for sen, grupos in hs.items():
        for dias, tempo, ms in grupos:
            nome = D.NOME_SENTIDO.get(sen, sen).upper()
            dt = D.dias_txt(dias)
            if ls:
                ls.append('sep')
            ls.append([(0, nome, T_LARANJA, ui.BG), (len(nome) + 1, dt, T_BRANCO, ui.BG),
                       (len(nome) + len(dt) + 2, '%d viagens' % len(ms), T_CINZA, ui.BG)])
            vale = dias & (1 << hoje)
            prox = None
            if vale:
                for m in ms:
                    if m >= agora:
                        prox = m
                        break
            horas = {}
            for m in ms:
                h = m // 60
                if h in horas:
                    horas[h].append(m)
                else:
                    horas[h] = [m]
            for h in sorted(horas):
                mins = horas[h]
                for i in range(0, len(mins), 11):
                    seg = [(0, '%02dh' % h, T_LARANJA, ui.BG)] if i == 0 else []
                    for j, m in enumerate(mins[i:i + 11]):
                        cor, fundo = T_CLARO, ui.BG
                        if vale and m < agora:
                            cor = T_CINZA
                        elif m == prox:
                            cor, fundo = T_AMARELO, T_FUNDO_PROX
                        seg.append((4 + 3 * j, '%02d' % (m % 60), cor, fundo))
                    ls.append(seg)
    i = 0
    rows = (Y_FIM - ui.Y0) // LH
    while True:
        ui.screen('Horarios ' + l[0], 'setas rolam  Esc volta')
        y = ui.Y0 + 1
        for seg in ls[i:i + rows]:
            if seg == 'sep':
                separador(y + LH // 2 - 1)
            else:
                for col, t, cor, fundo in seg:
                    escreve(col, y, t, cor, fundo)
            y += LH
        k = ui.getkey()
        if k == 'esc' or k == 'enter':
            return
        if k == 'down':
            i = min(max(0, len(ls) - rows), i + rows // 2)
        elif k == 'up':
            i = max(0, i - rows // 2)


def lista_paradas(B, l, it, titulo='Paradas'):
    """Escolhe uma parada do itinerario: devolve (metros, indice) ou None."""
    ps = B.paradas_da(it)
    if not ps:
        aviso(titulo, [('Nenhuma parada perto do trajeto.', T_AMARELO)])
        return None
    its = [[[(0, '%2d' % (n + 1), T_LARANJA), (3, nome_parada(B.parada_info(i)[1], ui.COLS - 12), T_CLARO),
             (ui.COLS - 8, '%7s' % ('%.1f km' % (s / 1000)), T_CINZA)]]
           for n, (s, i) in enumerate(ps)]
    k = escolher('%s %s %s' % (titulo, l[0], D.NOME_SENTIDO.get(it[0], '')), its,
                 cab=[('%d paradas' % len(ps), T_CINZA)], rodape='setas  Enter escolhe  Esc volta')
    return None if k is None else ps[k]


def abrir_linha(l):
    B = base()
    favs = ler_fav()
    sel = 0
    while True:
        fav = l[0] in favs
        op = ['Proximos horarios', 'Todos os horarios', 'Mapa do trajeto', 'Paradas', 'Acompanhar a viagem (GPS)',
              'Simular a viagem', 'Onibus ao vivo (internet)', 'Tirar das favoritas' if fav else 'Favoritar']
        cab = [(t, T_BRANCO) for t in quebrar(txt(l[1]), ui.COLS, 2)]
        cab.append(('R$ %.2f  ' % l[2] + '  '.join('%s %.1f km' % (D.NOME_SENTIDO.get(it[0], ''), it[3]) for it in l[4]), T_CINZA))
        k = escolher('Linha %s' % l[0] + (' *' if fav else ''), op, sel, cab=cab)
        if k is None:
            return
        sel = k
        if k == 0:
            proximos_horarios(B, l)
        elif k == 1:
            todos_horarios(B, l)
        elif k == 2:
            it = escolher_sentido(l)
            if it:
                mapa_linha(B, l, it)
        elif k == 3:
            it = escolher_sentido(l)
            if it:
                p = lista_paradas(B, l, it)
                if p:
                    inf = B.parada_info(p[1])
                    aviso('Parada', [(nome_parada(inf[1], 200), T_BRANCO), (inf[1], T_CINZA), '',
                                     ('codigo %s' % inf[0], T_CLARO), ('%.1f km do inicio da linha' % (p[0] / 1000), T_AMARELO)])
        elif k in (4, 5):
            it = escolher_sentido(l, 'Vai em qual')
            if it:
                p = lista_paradas(B, l, it, 'Descer em')
                if p:
                    acompanhar(B, l, it, p, simular=(k == 5))
        elif k == 6:
            it = escolher_sentido(l)
            if it:
                vivo_lista(B, l, it)
        elif k == 7:
            if fav:
                favs.remove(l[0])
            else:
                favs.append(l[0])
            salvar_fav(favs)


def vivo_lista(B, l, it):
    ui.screen('Onibus ao vivo ' + l[0], 'Esc volta')
    escreve(0, ui.Y0 + 3, 'perguntando a Semob...', T_AMARELO)
    try:
        bs, ref = ao_vivo(l[0])
    except Exception as e:
        aviso('Ao vivo', [('Nao consegui', T_AMARELO), (str(e), T_CINZA)])
        return
    if not bs:
        aviso('Ao vivo ' + l[0], [('Nenhum onibus desta linha mandou posicao nos ultimos 10 min.', T_CLARO), '',
                                  ('Hora da Semob: ' + (ref[11:16] or '?'), T_CINZA)])
        return
    pts = B.tracado(it)
    acc = acumulado(pts)
    its = []
    for b in sorted(bs, key=lambda b: localizar(pts, acc, b['x'], b['y'])[0]):
        s, fora, _ = localizar(pts, acc, b['x'], b['y'])
        onde = ('km %.1f' % (s / 1000), T_BRANCO) if fora < 80 else ('fora do trajeto', T_CINZA)
        its.append([[(0, b['hora'], T_AMARELO), (6, onde[0], onde[1]), (ui.COLS - 9, '%3d km/h' % int(b['vel']),
                                                                          T_CLARO if b['vel'] > 3 else T_CINZA)],
                    [(6, 'onibus ' + b['prefixo'][-6:], T_CINZA)]])
    cab = [('%d onibus agora  (hora = ultima posicao)' % len(bs), T_CLARO)]
    k = escolher('Ao vivo %s %s' % (l[0], D.NOME_SENTIDO.get(it[0], '')), its, cab=cab,
                 rodape='M ou Enter: mapa  Esc volta', teclas='mM')
    if k is not None:
        mapa_linha(B, l, it, bs)


def mapa_linha(B, l, it, onibus=None):
    """Trajeto no mapa (tela quase inteira)."""
    global c, mfb
    mw, mh = W - 8, H - 34
    c = canvas.Canvas()
    mfb = framebuf.FrameBuffer(bytearray(mw * mh * 2), mw, mh, framebuf.RGB565)
    its = l[4]
    k_it = its.index(it)
    # ao vivo: [ligado, ticks da ultima pergunta, hora local dela 'HH:MM', erro ou '', onibus]
    vivo = [bool(onibus), time.ticks_ms(), hora_local() if onibus else '', '', onibus or []]

    def atualizar_vivo(est):
        try:
            bs, _ = ao_vivo(l[0])
            vivo[4] = bs
            vivo[3] = ''
            vivo[2] = hora_local()
        except Exception as e:
            vivo[3] = str(e)
        vivo[1] = time.ticks_ms()
        est['onibus'] = [(b['x'], b['y']) for b in vivo[4]]

    def rodape(est, its, aviso=None):
        """Ultima linha: com o ao vivo ligado, quantos onibus, hora da ultima atualizacao e quando vem a proxima."""
        c.rect(0, H - 15, W, 15, FUNDO, True)
        if vivo[0]:
            if aviso:
                t, cor = aviso, AMARELO
            else:
                falta = max(0, VIVO_S - time.ticks_diff(time.ticks_ms(), vivo[1]) // 1000)
                if vivo[3]:
                    t, cor = 'sem resposta, tenta em %ds' % falta, VERMELHO
                else:
                    t, cor = 'AO VIVO %d onib. %s prox %2ds' % (len(vivo[4]), vivo[2], falta), AMARELO
            c.text(t[:31], 4, H - 13, cor)
            c.text('A desl', W - 50, H - 13, DIM)
        else:
            rod = 'setas +/- S sentido A ao vivo Esc' if len(its) > 1 else 'setas  +/- zoom  A ao vivo  Esc'
            c.text(rod[:39], 4, H - 13, DIM)
        c.show()

    try:
        while True:
            it = its[k_it]
            pts = B.tracado(it)
            ps = B.paradas_da(it)
            z, x, y = zoom_para(pts, mw, mh)
            est = {'x': x, 'y': y, 'zoom': z, 'pts': pts, 'ruas': ruas_gps(),
                   'paradas': [B.parada_xy(i) + (BRANCO,) for _, i in ps],
                   'onibus': [(b['x'], b['y']) for b in vivo[4]] if vivo[0] else []}
            troca = False
            redesenha = True
            while True:
                if vivo[0] and time.ticks_diff(time.ticks_ms(), vivo[1]) >= VIVO_S * 1000:
                    rodape(est, its, 'atualizando...')
                    atualizar_vivo(est)
                    redesenha = True
                if redesenha:
                    c.fill(FUNDO)
                    c.text(('%s %s  %.1f km  %d paradas' % (l[0], D.NOME_SENTIDO.get(it[0], ''), it[3], len(ps)))[:39], 4, 4, TXT)
                    desenhar_mapa(mfb, mw, mh, est)
                    c.blit(mfb, 4, 16)
                    c.rect(3, 15, mw + 2, mh + 2, LINHA)
                    redesenha = False
                rodape(est, its)
                k = ui.getkey_timeout(1000) if vivo[0] else ui.getkey()
                if k is None:
                    continue
                redesenha = True
                if k == 'esc':
                    return
                if mover(est, k, mw):
                    continue
                if k == 'enter':
                    est['zoom'], est['x'], est['y'] = zoom_para(pts, mw, mh)
                elif k in ('s', 'S') and len(its) > 1:
                    k_it = (k_it + 1) % len(its)
                    troca = True
                    break
                elif k in ('a', 'A'):
                    if vivo[0]:
                        vivo[0] = False                         # desliga (os onibus somem do mapa)
                        est['onibus'] = []
                    else:
                        vivo[0] = True
                        rodape(est, its, 'perguntando a Semob...')
                        atualizar_vivo(est)
            if not troca:
                return
    finally:
        c = mfb = None
        ui.flush_keys()


# ---------------- acompanhar a viagem ----------------
class Sim:
    """Onibus simulado andando no trajeto (para testar sem GPS): para 15 s em cada parada."""
    def __init__(self, pts, acc, paradas, s0=0.0, kmh=28.0):
        self.pts, self.acc, self.par = pts, acc, [s for s, _ in paradas]
        self.s = s0
        self.kmh = kmh
        self.fix = True
        self.vel = 0.0
        self.sats = 9
        self.parado = 0
        self.novo = True
        self.x, self.y = pts[0]
        self.rumo = 0.0
        self.mult = 4
        self._k = 0
        self.desc = 'simulacao %dx' % self.mult
        self._pos()

    def _pos(self):
        s = min(self.s, self.acc[-1])
        k = self._k
        while k < len(self.acc) - 2 and self.acc[k + 1] < s:
            k += 1
        self._k = k
        a, b = self.pts[k], self.pts[k + 1]
        L = self.acc[k + 1] - self.acc[k] or 1
        f = (s - self.acc[k]) / L
        self.x, self.y = a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
        self.rumo = math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 360

    def atualizar(self, dt_ms=0):
        dt = dt_ms / 1000 * self.mult
        if self.parado > 0:
            self.parado -= dt
            self.vel = 0.0
        else:
            ant = self.s
            self.s += self.kmh / 3.6 * dt
            self.vel = self.kmh
            for p in self.par:
                if ant < p <= self.s:
                    self.s = p
                    self.parado = 15
                    break
        self._pos()
        self.novo = True

    def fechar(self):
        pass


def acompanhar(B, l, it, destino, simular=False):
    """Mostra onde voce esta no trajeto e avisa a hora de descer na parada `destino` (metros, indice)."""
    global c, mfb
    import gps
    pts = B.tracado(it)
    acc = acumulado(pts)
    ps = B.paradas_da(it)
    s_dest, i_dest = destino
    nome_dest = nome_parada(B.parada_info(i_dest)[1], 60)
    if simular:
        antes = [s for s, _ in ps if s < s_dest]           # comeca 4 paradas antes do destino
        inicio = antes[-4] if len(antes) >= 4 else 0.0
        fonte = Sim(pts, acc, ps, inicio)
    else:
        cfg = gps.ler_cfg()
        try:
            fonte = gps.GPS(gps.Proj(D.LAT0, D.LON0), cfg)
        except Exception as e:
            aviso('GPS', [('Nao abri o GPS', T_AMARELO), (str(e), T_CINZA)])
            return
        gps.preparar(fonte, cfg, None)
    MX, MY, MW, MH = 4, 16, 196, 190
    c = canvas.Canvas()
    gps.c = c
    mfb = framebuf.FrameBuffer(bytearray(MW * MH * 2), MW, MH, framebuf.RGB565)
    est = {'x': pts[0][0], 'y': pts[0][1], 'zoom': 2, 'pts': pts, 'acc': acc, 'ruas': ruas_gps(),
           'paradas': [B.parada_xy(i) + (BRANCO if i != i_dest else LARANJA,) for _, i in ps],
           'destino': B.parada_xy(i_dest), 'feito': -1, 'eu': None}
    k_seg = 0
    s = fora = None
    alerta = 0                                           # 1 prepare-se, 2 desca agora
    livre = None                                         # mapa solto pelas setas (ticks)
    t0 = time.ticks_ms()
    try:
        while True:
            t = time.ticks_ms()
            fonte.atualizar(time.ticks_diff(t, t0))
            t0 = t
            if fonte.fix:
                s, fora, k_seg = localizar(pts, acc, fonte.x, fonte.y, k_seg)
                est['eu'] = (fonte.x, fonte.y, fonte.rumo)
                est['feito'] = s if fora < 120 else -1
                if livre is None or time.ticks_diff(t, livre) > 15000:
                    est['x'], est['y'] = fonte.x, fonte.y
                    livre = None
            # tela
            c.fill(FUNDO)
            c.text(('%s > %s' % (l[0], nome_dest))[:39], 4, 4, TXT)
            desenhar_mapa(mfb, MW, MH, est)
            c.blit(mfb, MX, MY)
            c.rect(MX - 1, MY - 1, MW + 2, MH + 2, LINHA)
            px = MX + MW + 8
            if not fonte.fix:
                c.text('BUSCANDO', px, 24, LARANJA)
                c.text('SATELITES', px, 36, LARANJA)
                c.text('sat %d' % fonte.sats, px, 52, DIM)
            else:
                falta = s_dest - s
                faltam = sum(1 for q, _ in ps if s + 15 < q <= s_dest + 1)
                c.text('FALTAM', px, 20, DIM)
                if falta > -30:
                    gps.digitos('%d' % faltam, px, 32, VERDE if faltam > 1 else LARANJA)
                    c.text('parada' if faltam == 1 else 'paradas', px + 40, 44, DIM)
                    c.text('%.1f km' % max(0.0, falta / 1000) if falta >= 1000 else '%d m' % max(0, falta), px, 62, TXT)
                    v = fonte.vel if fonte.vel > 8 else VEL_ONIBUS
                    c.text('~%s' % tempo_txt(max(0, falta) / 1000 / v * 60 + 0.5), px, 74, TXT)
                else:
                    c.text('passou!', px, 34, VERMELHO)
                prox = [q for q in ps if q[0] > s + 15]
                c.text('PROXIMA', px, 96, DIM)
                if prox:
                    nm = nome_parada(B.parada_info(prox[0][1])[1], 60)
                    for r, ln in enumerate(quebrar(nm, 13, 3)):
                        c.text(ln, px, 108 + r * 10, TXT)
                    c.text('em %d m' % (prox[0][0] - s), px, 140, DIM)
                c.text('%d km/h' % int(fonte.vel), px, 160, DIM)
                if fora > 120:
                    c.text('fora do', px, 176, LARANJA)
                    c.text('trajeto %dm' % min(9999, fora), px, 186, LARANJA)
                # avisos
                if -30 < falta < 180 or (faltam == 0 and falta < 400):
                    novo = 2
                elif faltam == 1 or falta < 600:
                    novo = 1
                else:
                    novo = 0
                if novo > alerta:
                    alerta = novo
                if alerta == 2 and falta > -30:
                    if (t // 400) % 2:
                        c.rect(MX + 10, MY + MH // 2 - 22, MW - 20, 44, VERDE, True)
                        c.text2('DESCA', MX + 58, MY + MH // 2 - 18, FUNDO, 2)
                        c.text2('AGORA', MX + 58, MY + MH // 2 + 2, FUNDO, 2)
                elif alerta == 1:
                    av = 'desca na proxima' if faltam <= 1 else 'prepare-se: faltam %d' % faltam
                    c.rect(MX + 6, MY + 4, MW - 12, 14, FUNDO_MAPA, True)
                    c.rect(MX + 6, MY + 4, MW - 12, 14, LARANJA)
                    c.text(av, MX + (MW - len(av) * 8) // 2, MY + 7, LARANJA)
            c.text(('Esc sai  setas +/-  Enter centra  ' + getattr(fonte, 'desc', ''))[:39], 4, H - 13, DIM)
            c.show()
            # teclas
            if ui.key_available():
                k = ui.getkey()
                if k == 'esc':
                    return
                if mover(est, k, MW):
                    if k in ('up', 'down', 'left', 'right'):
                        livre = time.ticks_ms()
                elif k == 'enter':
                    livre = None
                elif k in ('>', '.') and simular:
                    fonte.mult = min(16, fonte.mult * 2)
                    fonte.desc = 'simulacao %dx' % fonte.mult
                elif k in ('<', ',') and simular:
                    fonte.mult = max(1, fonte.mult // 2)
                    fonte.desc = 'simulacao %dx' % fonte.mult
            time.sleep_ms(120)
    finally:
        fonte.fechar()
        c = mfb = None
        gps.c = None
        ui.flush_keys()


# ---------------- buscas ----------------
def buscar_linha():
    q = ui.prompt('Buscar linha', 'Numero (0.111) ou parte do nome:')
    if not q:
        return
    lista_linhas('Linhas: ' + q, base().buscar(q))


def buscar_bairro():
    q = ui.prompt('Buscar bairro', 'Bairro ou regiao (Taguatinga, Asa Norte):')
    if not q:
        return
    B = base()
    lugares = [(r[0], r[1], r[2]) for r in B.regiao(q)]
    if not lugares:
        try:
            import gps_online as O
            if O.conectado() or escolher('Nao conheco "%s"' % q[:16], [('Buscar na internet', 'precisa de Wi-Fi'), 'Voltar']) == 0:
                if not conectar():
                    caixa = (-15.40, -48.40, -16.40, -47.20)
                    lugares = [(n, la, lo) for n, la, lo in O.nominatim(q + ', Distrito Federal', caixa)]
        except Exception as e:
            aviso('Bairro', [('Busca na internet falhou', T_AMARELO), (str(e), T_CINZA)])
            return
    if not lugares:
        aviso('Bairro', [('Nao achei "%s".' % q[:24], T_AMARELO), '', 'Tente outra grafia ou uma regiao proxima (Taguatinga, Gama...).'])
        return
    i = 0 if len(lugares) == 1 else escolher('Qual lugar?', [txt(n)[:ui.COLS - 1] for n, _, _ in lugares])
    if i is None:
        return
    nome, la, lo = lugares[i]
    ui.screen('Onibus: ' + nome[:24], '')
    escreve(0, ui.Y0 + 3, 'procurando linhas...', T_AMARELO)
    x, y = D.xy(la, lo)
    r = B.perto(x, y, 800, 60)
    lista_linhas(nome[:22], [v[1] for v in r], ['%d m' % int(v[0]) for v in r])


def perto_de_mim():
    import gps
    cfg = gps.ler_cfg()
    pos = gps._posicao_gps(cfg)
    if not pos:
        return
    B = base()
    x, y = D.xy(*pos)
    ps = B.paradas_perto(x, y, 500, 10)
    r = B.perto(x, y, 400, 40)
    op = [[[(0, 'Linhas a ate 400 m', T_BRANCO), (ui.COLS - 6, '%5d' % len(r), T_AMARELO)]]]
    op += [[[(0, nome_parada(B.parada_info(i)[1], ui.COLS - 8), T_CLARO), (ui.COLS - 6, '%4d m' % int(d), T_AMARELO)]]
           for d, i in ps]
    cab = [('Voce esta em %.5f, %.5f' % pos, T_CINZA), ('Paradas mais perto: Enter mostra as linhas', T_CINZA)]
    sel = 0
    while True:
        k = escolher('Perto de mim', op, sel, cab=cab)
        if k is None:
            return
        sel = k
        if k == 0:
            lista_linhas('Perto de mim', [v[1] for v in r], ['%d m' % int(v[0]) for v in r])
        else:
            px, py = B.parada_xy(ps[k - 1][1])
            rr = B.perto(px, py, 40, 40)
            lista_linhas('Na parada', [v[1] for v in rr])


def favoritas():
    B = base()
    ls = [B.linha(cd) for cd in ler_fav()]
    ls = [l for l in ls if l]
    if not ls:
        aviso('Favoritas', [('Nenhuma ainda.', T_AMARELO), '', 'Abra uma linha e escolha Favoritar.'])
        return
    lista_linhas('Favoritas', ls)


def run():
    sel = 0
    while True:
        inf = D.info()
        if not inf:
            k = escolher('Onibus DF', [('Baixar as linhas do DF', 'precisa de Wi-Fi, leva uns 25 min'), 'Voltar'],
                         cab=[('Primeiro baixe as linhas, paradas e horarios (cerca de 6 MB no cartao).', T_CLARO)])
            if k != 0:
                return
            baixar()
            continue
        nf = len(ler_fav())
        op = [('Buscar linha', 'pelo numero (0.111) ou parte do nome'),
              ('Buscar por bairro', 'Taguatinga, Asa Norte, Gama...'),
              ('Perto de mim', 'paradas e linhas em volta (GPS)'),
              ('Favoritas', '%d linha%s' % (nf, '' if nf == 1 else 's')),
              ('Atualizar as linhas', 'baixa de novo da Semob (Wi-Fi)'),
              'Voltar']
        q = inf.get('quando', '')
        cab = [('%d linhas do DF' % inf.get('linhas', 0), T_LARANJA),
               ('baixadas em %s/%s/%s' % (q[8:10], q[5:7], q[:4]) if len(q) >= 10 else '', T_CINZA)]
        k = escolher('Onibus DF', op, sel, cab=cab)
        if k is None or k == 5:
            return
        sel = k
        try:
            if k == 0:
                buscar_linha()
            elif k == 1:
                buscar_bairro()
            elif k == 2:
                perto_de_mim()
            elif k == 3:
                favoritas()
            elif k == 4:
                baixar()
        except OSError as e:
            aviso('Onibus', [('Erro', T_AMARELO), (str(e), T_CINZA), '', 'Se for falta de dados, baixe de novo.'])
