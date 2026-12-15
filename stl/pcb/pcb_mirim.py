# pcb_mirim.py — placa do Mirim, 50x50 mm, fenolite FACE SIMPLES (cobre embaixo)
# Gera: pcb_cobre.svg (1:1, NAO espelhado: e o que se imprime para transferencia termica, o ferro espelha),
#       pcb_cobre_espelhado.svg (como o cobre fica visto por baixo, so para conferir), pcb_componentes.svg (vista de cima),
#       pcb_lista.txt (material, conexoes, jumpers). Faz uma checagem (DRC) de cruzamentos e folgas.
#
# Disposicao (vista de cima): chave liga/desliga em cima a esquerda, XIAO no centro (USB para cima),
# I2C em cima a direita, display na borda direita, cartao SD embaixo a esquerda, bateria embaixo a direita.
# Origem no canto superior esquerdo, mm. Pads em passo 2,54 mm.

import math

BOARD = 50.0
PAD_D, HOLE_D = 1.9, 0.9
TW = 0.9            # largura da trilha
CL = 0.4            # folga minima cobre-cobre

# ---------------- pads: nome -> (x, y) ----------------
P = {}
def col(nomes, x, y0):
    for i, n in enumerate(nomes):
        P[n] = (x, y0 + i * 2.54)
def row(nomes, x0, y):
    for i, n in enumerate(nomes):
        P[n] = (x0 + i * 2.54, y)

# A placa continua 50 x 50 mm, mas o circuito ocupa so a faixa x >= 4 mm (a faixa da esquerda fica livre).
OX = 4.0                               # recuo do circuito em relacao a borda esquerda
def X(x):
    return x + OX
XL, XR, Y0 = X(17.1), X(32.34), 13.0                                       # XIAO 1 mm mais baixo (folga para o J3/J4)
col(['D0', 'D1', 'D2', 'D3', 'D4', 'D5', 'D6'], XL, Y0)                    # XIAO coluna esquerda (USB p/ cima)
col(['5V', 'GND', '3V3', 'D10', 'D9', 'D8', 'D7'], XR, Y0)                 # XIAO coluna direita
XJ1 = 44.5
col(['LCD_CS', 'LCD_DC', 'LCD_RST', 'LCD_SDA', 'LCD_SCL', 'LCD_VCC', 'LCD_GND'], XJ1, 18.0)   # J1 display (borda direita)
col(['SD_3V3', 'SD_CS', 'SD_MOSI', 'SD_CLK', 'SD_MISO', 'SD_GND'], 8.2, 35.05)                # J2 SD (vertical; modulo deitado 3 mm abaixo do XIAO)
row(['NTC', 'BAT+', 'BAT-'], 39.0, 41.3)                                    # J5 bateria (embaixo a direita)
row(['I_SDA1', 'I_GND1', 'I_VCC1', 'I_SCL1'], 36.86, 7.35)                 # J3 I2C CardKB (em cima a direita)
row(['I_SDA2', 'I_GND2', 'I_VCC2', 'I_SCL2'], 36.86, 9.89)                 # J4 I2C PN532
row(['SW_IN', 'SW_COM', 'SW_NC'], X(3.4), 4.5)                             # SW1 chave liga/desliga (em cima a esquerda)
P['XB+'] = (X(5.94), 7.04)                             # fio para o pad BAT+ do verso do XIAO
P['R1a'], P['R1b'] = (X(5.94), 9.5), (X(14.6), 9.5)    # 100k  BAT+ (apos a chave) -> VDIV
P['R2a'], P['XB-'] = (X(14.6), 12.3), (X(4.84), 12.3)  # 100k  VDIV -> GND (XB- = fio para o pad BAT- do XIAO)
P['R3a'], P['R3b'] = (7.3, 23.5), (17.46, 23.5)        # 10k   NTC -> 3V3

# ---------------- pads reforcados ----------------
# Pad pequeno descola com facilidade, principalmente onde vai fio (bateria, chave, XIAO) ou resistor.
# Todo pad cresce o quanto a folga deixa: forma = capsula (eixo de P+a ate P+b, raio r). O formato de
# cada pad e escolhido mais adiante (ajustar_pads), depois das trilhas, do maior para o menor.
PAD_FORMA = {}                         # nome -> (r, (ax, ay), (bx, by)); ausente = circulo de PAD_D
PRIORIDADE = ['BAT+', 'BAT-', 'NTC', 'SW_IN', 'SW_COM', 'SW_NC', 'XB+', 'XB-', 'R1a', 'R1b', 'R2a', 'R3a', 'R3b']

def pad_eixo(p):
    """((x1, y1), (x2, y2), r): eixo e raio da capsula do pad (eixo de comprimento zero = circulo)."""
    x, y = P[p]
    r, (ax, ay), (bx, by) = PAD_FORMA.get(p, (PAD_D / 2, (0.0, 0.0), (0.0, 0.0)))
    return (x + ax, y + ay), (x + bx, y + by), r

NETS = {
    'GND':  ['GND', 'LCD_GND', 'SD_GND', 'I_GND1', 'I_GND2', 'BAT-'],
    'GNDX': ['XB-'],                                   # ilha: fio do BAT- do XIAO e o R2
    '3V3':  ['3V3', 'LCD_RST', 'LCD_VCC', 'SD_3V3', 'I_VCC1', 'I_VCC2', 'R3b'],
    'SCK':  ['D8', 'LCD_SCL', 'SD_CLK'],
    'MOSI': ['D9', 'LCD_SDA', 'SD_MOSI'],
    'MISO': ['D7', 'SD_MISO'],
    'SD_CS': ['D10', 'SD_CS'],
    'LCD_CS': ['D3', 'LCD_CS'],
    'LCD_DC': ['D2', 'LCD_DC'],
    'SDA':  ['D5', 'I_SDA1', 'I_SDA2'],
    'SCL':  ['D4', 'I_SCL1', 'I_SCL2'],
    'VBAT': ['BAT+', 'SW_IN'],
    'VSW':  ['SW_COM', 'XB+', 'R1a'],
    'VDIV': ['R1b', 'R2a', 'D0'],
    'NTC':  ['NTC', 'R3a', 'D1'],
}
NET_OF = {p: n for n, l in NETS.items() for p in l}

U1, U2, U3, U4 = X(18.9), X(20.32), X(21.74), X(23.16)      # faixas que sobem (DC, CS, SCL, SDA)
L1, L2, L3, L4, L5 = 29.34, 30.64, 31.94, 33.24, 34.54      # faixas que descem (3V3, CS, MOSI, SCK, MISO) passo 1,3
T1, T2, T3, T4 = 1.65, 2.95, 4.25, 5.55                     # linhas da borda superior (passo 1,3)
E1, E2 = 46.3, 47.7                                         # faixas da borda direita (CS, DC)
EN = 5.8                                                    # faixa da esquerda (NTC)
YR = P['SD_GND'][1]                                         # trilho de GND embaixo (entra direto no GND do J2)
y = lambda n: P[n][1]

T = {
    'LCD_DC': [[P['D2'], (U1, y('D2')), (U1, T1), (E2, T1), (E2, y('LCD_DC')), P['LCD_DC']]],
    'LCD_CS': [[P['D3'], (U2, y('D3')), (U2, T2), (E1, T2), (E1, y('LCD_CS')), P['LCD_CS']]],
    'SCL': [[P['D4'], (U3, y('D4')), (U3, T3), (P['I_SCL1'][0], T3), P['I_SCL1'], P['I_SCL2']]],
    'SDA': [[P['D5'], (U4, y('D5')), (U4, T4), (P['I_SDA1'][0], T4), P['I_SDA1'], P['I_SDA2']]],
    'GND': [[P['GND'], (P['I_GND2'][0], y('GND')), P['I_GND2'], P['I_GND1']],
            [P['LCD_GND'], (XJ1, 37.6), (36.8, 37.6), (36.8, YR), P['SD_GND']],
            [P['BAT-'], (P['BAT-'][0], 37.6)]],
    '3V3': [[P['3V3'], (P['I_VCC2'][0], y('3V3')), P['I_VCC2'], P['I_VCC1']],
            [(38.3, y('3V3')), (38.3, 21.8), (40.3, 21.8), P['LCD_RST']],
            [P['3V3'], (L1, y('3V3')), (L1, y('SD_3V3')), P['SD_3V3']],
            [P['R3b'], (P['R3b'][0], y('SD_3V3'))]],
    'MOSI': [[P['D9'], (39.5, y('D9')), (39.5, y('LCD_SDA')), P['LCD_SDA']],
             [P['D9'], (L3, y('D9')), (L3, y('SD_MOSI')), P['SD_MOSI']]],
    'SCK': [[P['D8'], (38.2, y('D8')), (38.2, y('LCD_SCL')), P['LCD_SCL']],
            [P['D8'], (L4, y('D8')), (L4, y('SD_CLK')), P['SD_CLK']]],
    'SD_CS': [[P['D10'], (L2, y('D10')), (L2, y('SD_CS')), P['SD_CS']]],
    'MISO': [[P['D7'], (L5, y('D7')), (L5, y('SD_MISO')), P['SD_MISO']]],
    'VSW':  [[P['SW_COM'], P['XB+'], P['R1a']]],
    'VDIV': [[P['R1b'], (XL, 9.5), P['D0']], [P['R1b'], P['R2a']]],
    'NTC':  [[P['R3a'], (EN, 23.5), (EN, y('D1')), P['D1']]],
}
JUMPERS = [('GND', 'GND', 'LCD_GND', 'fio do pino GND do XIAO ao GND do J1 (leva o GND ao SD e a bateria)'),
           ('3V3', 'LCD_RST', 'LCD_VCC', 'fio curto entre os pinos RST e VCC do J1'),
           ('VBAT', 'BAT+', 'SW_IN', 'fio do BAT+ do J5 ao pino BAT+ da chave SW1 (ou solde o fio vermelho da bateria direto na chave)'),
           ('NTC', 'NTC', 'R3a', 'fio do NTC do J5 ao pad R3a (ou solde o fio amarelo da bateria direto no R3a)')]
HOLES = []        # sem furos de fixacao: fixar com fita dupla-face / espacadores colados

# ---------------- texto em cobre na faixa livre ----------------
# Letras de traco simples (u = ao longo da leitura, v = altura), em mm. O texto e lido de baixo para cima
# olhando o lado do COBRE: no desenho visto de cima ele aparece espelhado, e esta certo assim.
TEXTO = 'MIRIM v0.2'
TXT_H, TXT_W, TXT_ESP, TXT_TRACO = 2.8, 1.9, 0.75, 0.5     # altura, largura, espaco entre letras, traco
_GLIFO = {
    'M': [[(0, 0), (0, 1), (0.5, 0.5), (1, 1), (1, 0)]],
    'I': [[(0.5, 0), (0.5, 1)], [(0.2, 0), (0.8, 0)], [(0.2, 1), (0.8, 1)]],
    'R': [[(0, 0), (0, 1), (0.75, 1), (1, 0.85), (1, 0.65), (0.75, 0.5), (0, 0.5)], [(0.5, 0.5), (1, 0)]],
    'v': [[(0.1, 0.65), (0.5, 0), (0.9, 0.65)]],
    '0': [[(0.25, 0), (0.75, 0), (1, 0.2), (1, 0.8), (0.75, 1), (0.25, 1), (0, 0.8), (0, 0.2), (0.25, 0)]],
    '.': [[(0.1, 0), (0.1, 0.02)]],
    '2': [[(0, 0.8), (0.25, 1), (0.75, 1), (1, 0.8), (1, 0.6), (0, 0), (1, 0)]],
    ' ': [],
}
def texto_cobre():
    """Polilinhas do texto (coordenadas da placa vista de cima), centradas na faixa livre."""
    larg = {c: (0.25 if c == '.' else 1.0) * TXT_W for c in TEXTO}
    total = sum(larg[c] + TXT_ESP for c in TEXTO) - TXT_ESP
    u0, x0 = (BOARD - total) / 2, (OX - TXT_H) / 2           # comeco do texto (em y) e base das letras (em x)
    out = []
    for c in TEXTO:
        for poly in _GLIFO[c]:
            # u cresce para cima na placa (y diminui); a altura v cresce para a direita (x), o que espelha a letra
            out.append([(x0 + v * TXT_H, BOARD - u0 - u * TXT_W) for u, v in poly])
        u0 += larg[c] + TXT_ESP
    return out

# ---------------- DRC ----------------
def segs(net):
    out = []
    for poly in T.get(net, []):
        for a, b in zip(poly, poly[1:]):
            out.append((a, b))
    return out

def dist_pt_seg(p, a, b):
    ax, ay = a; bx, by = b; px, py = p
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0 if L2 == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L2))
    cx, cy = ax + t * dx, ay + t * dy
    return math.hypot(px - cx, py - cy)

def dist_seg_seg(a, b, c, d):
    def ccw(p, q, r):
        return (r[1] - p[1]) * (q[0] - p[0]) - (q[1] - p[1]) * (r[0] - p[0])
    if (ccw(a, c, d) * ccw(b, c, d) < 0) and (ccw(c, a, b) * ccw(d, a, b) < 0):
        return 0.0
    return min(dist_pt_seg(a, c, d), dist_pt_seg(b, c, d), dist_pt_seg(c, a, b), dist_pt_seg(d, a, b))

# ---------------- crescimento dos pads ----------------
def _candidatos():
    c = []
    for r in (1.25, 1.1, 1.05, 1.0):
        for L in (1.8, 1.4, 1.0, 0.6, 0.0):
            if L == 0:
                c.append((r, (0, 0), (0, 0)))
                continue
            h = L / 2
            c += [(r, (0, -h), (0, h)), (r, (-h, 0), (h, 0)),            # alongado nos dois sentidos
                  (r, (0, -L), (0, 0)), (r, (0, 0), (0, L)),              # so para cima / para baixo
                  (r, (-L, 0), (0, 0)), (r, (0, 0), (L, 0))]              # so para a esquerda / direita
    area = lambda f: math.pi * f[0] ** 2 + 2 * f[0] * math.dist(f[1], f[2])
    return sorted(c, key=area, reverse=True)

def _cabe(p):
    a, b, r = pad_eixo(p)
    for (x, y) in (a, b):
        if not (r + 0.5 <= x <= BOARD - r - 0.5 and r + 0.5 <= y <= BOARD - r - 0.5):
            return False
    for n in NETS:
        if n == NET_OF.get(p):
            continue
        for c, d in segs(n):
            if dist_seg_seg(a, b, c, d) - r - TW / 2 < CL - 1e-6:
                return False
    for q in P:
        if q == p or (NET_OF.get(q) is not None and NET_OF.get(q) == NET_OF.get(p)):
            continue
        a2, b2, r2 = pad_eixo(q)
        if dist_seg_seg(a, b, a2, b2) - r - r2 < CL - 1e-6:
            return False
    return True

def ajustar_pads():
    """Cada pad (os frageis primeiro) fica com o maior formato que respeita a folga CL."""
    for p in PRIORIDADE + sorted(q for q in P if q not in PRIORIDADE):
        for forma in _candidatos():
            # J3/J4 (I2C) tem quatro redes lado a lado em duas fileiras: pads ovais ali obrigariam um
            # quarto gabarito de caneta. Esses crescem so como circulo.
            if p.startswith('I_') and forma[1] != forma[2]:
                continue
            PAD_FORMA[p] = forma
            if _cabe(p):
                break
        else:
            PAD_FORMA.pop(p)

ajustar_pads()

erros = []
nets = list(NETS)
for i, n1 in enumerate(nets):
    s1 = segs(n1)
    for p in P:
        if NET_OF.get(p) == n1:
            continue
        e1, e2, r = pad_eixo(p)
        for a, b in s1:
            d = dist_seg_seg(e1, e2, a, b) - r - TW / 2
            if d < CL - 1e-6:
                erros.append('%s cruza/encosta no pad %s (folga %.2f mm)' % (n1, p, d))
    for n2 in nets[i + 1:]:
        for a, b in s1:
            for c, d_ in segs(n2):
                d = dist_seg_seg(a, b, c, d_)
                if d < TW + CL - 1e-6:
                    erros.append('%s x %s: folga %.2f mm em %s-%s / %s-%s' % (n1, n2, d, a, b, c, d_))
pl = list(P.items())
for i, (p1, c1) in enumerate(pl):
    for p2, c2 in pl[i + 1:]:
        a1, b1, r1 = pad_eixo(p1); a2, b2, r2 = pad_eixo(p2)
        if NET_OF.get(p1) != NET_OF.get(p2) and dist_seg_seg(a1, b1, a2, b2) - r1 - r2 < CL - 1e-6:
            erros.append('pads %s e %s muito proximos' % (p1, p2))
for p in P:
    a, b, r = pad_eixo(p)
    for (x, y) in (a, b):
        if not (r + 0.5 <= x <= BOARD - r - 0.5 and r + 0.5 <= y <= BOARD - r - 0.5):
            erros.append('pad %s perto demais da borda' % p)
for n in nets:
    for a, b in segs(n):
        for pt in (a, b):
            if not (1.2 <= pt[0] <= BOARD - 1.2 and 1.2 <= pt[1] <= BOARD - 1.2):
                erros.append('%s fora da placa em %s' % (n, pt))
for n, l in NETS.items():
    ligados = set()
    for poly in T.get(n, []):
        for pt in poly:
            for p, c in P.items():
                if c == pt:
                    ligados.add(p)
    faltam = [p for p in l if p not in ligados and not any(p in (a, b) for _, a, b, _ in JUMPERS)]
    if faltam and len(l) > 1:
        erros.append('%s: pinos sem trilha nem jumper: %s' % (n, faltam))
for poly in texto_cobre():
    for (x, y) in poly:
        if not (0.5 <= x <= OX - 0.3 and 0.5 <= y <= BOARD - 0.5):
            erros.append('texto fora da faixa livre em (%.1f, %.1f)' % (x, y))
print('DRC:', 'OK' if not erros else '%d problema(s)' % len(erros))
for e in erros:
    print('  -', e)

# ---------------- SVG ----------------
def cabecalho(titulo, espelhar):
    s = ['<svg xmlns="http://www.w3.org/2000/svg" width="%dmm" height="%dmm" viewBox="-1 -1 %d %d">' % (BOARD + 2, BOARD + 11, BOARD + 2, BOARD + 11),
         '<rect x="-1" y="-1" width="%d" height="%d" fill="white"/>' % (BOARD + 2, BOARD + 11),
         '<text x="1" y="%.1f" font-size="2" font-family="sans-serif">%s</text>' % (BOARD + 3.2, titulo),
         '<text x="1" y="%.1f" font-size="1.5" font-family="sans-serif">Mirim - 50 x 50 mm - imprimir a 100%% - pinos a 2,54 mm</text>' % (BOARD + 6.2),
         '<g transform="%s">' % ('translate(%d,0) scale(-1,1)' % BOARD if espelhar else ''),
         '<rect x="0.25" y="0.25" width="%.1f" height="%.1f" fill="none" stroke="black" stroke-width="0.3"/>' % (BOARD - 0.5, BOARD - 0.5)]
    return s

def cobre(s, cor='black', pad='black'):
    for poly in texto_cobre():
        s.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="%.2f" stroke-linecap="round" stroke-linejoin="round"/>'
                 % (' '.join('%.2f,%.2f' % pt for pt in poly), cor, TXT_TRACO))
    for n in nets:
        for a, b in segs(n):
            s.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" stroke-width="%.2f" stroke-linecap="round"/>' % (a[0], a[1], b[0], b[1], cor, TW))
    for p, (x, y) in P.items():
        (x1, y1), (x2, y2), r = pad_eixo(p)
        if (x1, y1) == (x2, y2):
            s.append('<circle cx="%.2f" cy="%.2f" r="%.2f" fill="%s"/>' % (x, y, r, pad))
        else:
            s.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" stroke-width="%.2f" stroke-linecap="round"/>' % (x1, y1, x2, y2, pad, 2 * r))
        s.append('<circle cx="%.2f" cy="%.2f" r="%.2f" fill="white"/>' % (x, y, HOLE_D / 2))

def componentes(s):
    az = '#06c'
    s.append('<line x1="%.1f" y1="0.5" x2="%.1f" y2="%.1f" stroke="#c33" stroke-width="0.3" stroke-dasharray="1.2,0.8"/>' % (OX, OX, BOARD - 0.5))
    s.append('<text x="%.1f" y="30" font-size="1.2" fill="#c33" font-family="sans-serif" transform="rotate(-90 %.1f 30)" text-anchor="middle">faixa livre 4 mm</text>' % (OX / 2 + 0.4, OX / 2 + 0.4))
    cx = (XL + XR) / 2
    s.append('<rect x="%.1f" y="%.1f" width="21.0" height="17.6" fill="none" stroke="%s" stroke-width="0.3" rx="1"/>' % (cx - 10.5, Y0 - 1.1, az))
    s.append('<rect x="%.1f" y="%.1f" width="9.0" height="2.0" fill="none" stroke="%s" stroke-width="0.3" rx="0.8"/>' % (cx - 4.5, Y0 - 2.6, az))
    s.append('<text x="%.2f" y="%.1f" font-size="1.8" fill="%s" font-family="sans-serif" text-anchor="middle">XIAO ESP32-S3</text>' % (cx, Y0 + 7.5, az))
    s.append('<text x="%.2f" y="%.1f" font-size="1.2" fill="%s" font-family="sans-serif" text-anchor="middle">USB-C para cima</text>' % (cx, Y0 + 9.5, az))
    for p in ['D0', 'D1', 'D2', 'D3', 'D4', 'D5', 'D6']:
        x, y = P[p]; s.append('<text x="%.1f" y="%.1f" font-size="1.1" font-family="sans-serif" text-anchor="end">%s</text>' % (x - 1.4, y + 0.4, p))
    for p in ['5V', 'GND', '3V3', 'D10', 'D9', 'D8', 'D7']:
        x, y = P[p]; s.append('<text x="%.1f" y="%.1f" font-size="1.1" font-family="sans-serif">%s</text>' % (x + 1.4, y + 0.4, p))
    def rotulo(n):
        return n.split('_')[-1].replace('1', '').replace('2', '') if '_' in n else n
    def caixa(nomes, titulo, lado, rot=True, tpos=None):
        xs = [P[n][0] for n in nomes]; ys = [P[n][1] for n in nomes]
        s.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="none" stroke="%s" stroke-width="0.3"/>'
                 % (min(xs) - 1.27, min(ys) - 1.27, max(xs) - min(xs) + 2.54, max(ys) - min(ys) + 2.54, az))
        if len(set(xs)) == 1:      # vertical
            s.append('<text x="%.1f" y="%.1f" font-size="1.3" fill="%s" font-family="sans-serif" transform="rotate(-90 %.1f %.1f)" text-anchor="middle">%s</text>'
                     % (min(xs) + lado * 2.9, (min(ys) + max(ys)) / 2, az, min(xs) + lado * 2.9, (min(ys) + max(ys)) / 2, titulo))
            for n in nomes:
                x, y = P[n]
                s.append('<text x="%.1f" y="%.1f" font-size="0.95" font-family="sans-serif" text-anchor="%s">%s</text>'
                         % (x - lado * 1.3, y + 0.35, 'start' if lado < 0 else 'end', rotulo(n)))
        else:                      # horizontal
            if tpos:
                s.append('<text x="%.1f" y="%.1f" font-size="1.2" fill="%s" font-family="sans-serif" text-anchor="end">%s</text>' % (tpos[0], tpos[1], az, titulo))
            else:
                s.append('<text x="%.1f" y="%.1f" font-size="1.2" fill="%s" font-family="sans-serif">%s</text>' % (min(xs) - 1.2, max(ys) + 2.6 if lado >= 0 else min(ys) - 1.7, az, titulo))
            if rot:
                for n in nomes:
                    x, y = P[n]
                    s.append('<text x="%.1f" y="%.1f" font-size="0.85" font-family="sans-serif" transform="rotate(-90 %.1f %.1f)" text-anchor="start">%s</text>'
                             % (x + 0.3, y - 1.4, x + 0.3, y - 1.4, rotulo(n)))
    caixa(['LCD_CS', 'LCD_DC', 'LCD_RST', 'LCD_SDA', 'LCD_SCL', 'LCD_VCC', 'LCD_GND'], 'J1 DISPLAY', -1)
    caixa(['SD_3V3', 'SD_CS', 'SD_MOSI', 'SD_CLK', 'SD_MISO', 'SD_GND'], 'J2 SD', -1)
    sx, sy = P['SD_3V3'][0] - 1.5, Y0 + 15.24 + 1.13 + 3.0
    s.append('<rect x="%.1f" y="%.1f" width="18" height="18" fill="none" stroke="%s" stroke-width="0.3" stroke-dasharray="1.2,0.8" rx="0.8"/>' % (sx, sy, az))
    s.append('<text x="%.1f" y="%.1f" font-size="1.2" fill="%s" font-family="sans-serif" text-anchor="middle">modulo SD deitado</text>' % (sx + 10.5, sy + 8.0, az))
    s.append('<text x="%.1f" y="%.1f" font-size="1.0" fill="%s" font-family="sans-serif" text-anchor="middle">(18 x 18, slot p/ direita)</text>' % (sx + 10.5, sy + 10.0, az))
    caixa(['I_SDA1', 'I_GND1', 'I_VCC1', 'I_SCL1'], 'J3 CardKB', 0, tpos=(35.6, 7.75))
    caixa(['I_SDA2', 'I_GND2', 'I_VCC2', 'I_SCL2'], 'J4 PN532', 0, rot=False, tpos=(35.6, 10.3))
    caixa(['NTC', 'BAT+', 'BAT-'], 'J5 BAT', 0)
    caixa(['SW_IN', 'SW_COM', 'SW_NC'], 'SW1 liga/desliga', 0, rot=False, tpos=(21.5, 2.9))
    for n in ['SW_IN', 'SW_COM', 'SW_NC']:
        x, y = P[n]
        s.append('<text x="%.1f" y="%.1f" font-size="0.8" font-family="sans-serif" text-anchor="middle">%s</text>' % (x, y - 1.4, {'SW_IN': 'BAT+', 'SW_COM': 'COM', 'SW_NC': '-'}[n]))
    for n, dx, dy, anc in (('XB+', 1.4, 0.35, 'start'), ('XB-', 0, 2.2, 'start')):
        x, y = P[n]
        s.append('<text x="%.1f" y="%.1f" font-size="0.9" fill="red" font-family="sans-serif" text-anchor="%s">%s fio p/ XIAO</text>' % (x + dx - (1.2 if n == 'XB-' else 0), y + dy, anc, n))
    for nome, a, b in (('R3 10k', 'R3a', 'R3b'), ('R1 100k', 'R1a', 'R1b'), ('R2 100k', 'R2a', 'XB-')):
        (x1, y1), (x2, y2) = P[a], P[b]
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        s.append('<rect x="%.1f" y="%.1f" width="6.5" height="2.4" fill="none" stroke="%s" stroke-width="0.3" rx="0.5"/>' % (mx - 3.25, my - 1.2, az))
        s.append('<text x="%.1f" y="%.1f" font-size="1.0" fill="%s" font-family="sans-serif" text-anchor="middle">%s</text>' % (mx, my + 0.35, az, nome))
    for i, (net, a, b, _) in enumerate(JUMPERS):
        (x1, y1), (x2, y2) = P[a], P[b]
        s.append('<path d="M%.1f,%.1f Q%.1f,%.1f %.1f,%.1f" fill="none" stroke="red" stroke-width="0.5" stroke-dasharray="1,0.6"/>'
                 % (x1, y1, (x1 + x2) / 2 - 4, (y1 + y2) / 2, x2, y2))
        s.append('<text x="%.1f" y="%.1f" font-size="1.1" fill="red" font-family="sans-serif" text-anchor="end">JP%d %s</text>' % ((x1 + x2) / 2 - 4.5, (y1 + y2) / 2 + 0.4, i + 1, net))

s = cabecalho('COBRE - imprimir ASSIM para transferencia termica (1:1, nao espelhar)', False)
cobre(s); s.append('</g></svg>'); open('pcb_cobre.svg', 'w').write('\n'.join(s))
s = cabecalho('COBRE visto por baixo (espelhado) - so para conferir a placa pronta', True)
cobre(s); s.append('</g></svg>'); open('pcb_cobre_espelhado.svg', 'w').write('\n'.join(s))
s = cabecalho('COMPONENTES - vista de cima (cobre em cinza)', False)
cobre(s, '#bbb', '#999'); componentes(s); s.append('</g></svg>'); open('pcb_componentes.svg', 'w').write('\n'.join(s))

with open('pcb_lista.txt', 'w') as f:
    f.write('PLACA DO MIRIM - 50x50 mm, fenolite face simples (cobre embaixo), trilhas 0,9 mm, folga 0,4 mm\n\n')
    f.write('LADOS (importante)\n')
    f.write('  pcb_cobre.pdf NAO e espelhado: imprima assim e passe o ferro com o papel virado para o cobre.\n')
    f.write('  O ato de virar o papel sobre a placa ja espelha o desenho. Resultado no cobre (visto por baixo) = pcb_cobre_espelhado.pdf.\n')
    f.write('  Gabaritos 3D: o entalhe redondo da moldura fica no canto da chave SW1; a aba desce em volta da placa com o cobre para cima.\n\n')
    f.write('DISPOSICAO (vista de cima)\n')
    f.write('  placa 50x50, mas o circuito ocupa so a faixa x >= 4 mm (4 mm livres na esquerda)\n')
    f.write('  chave liga/desliga em cima a esquerda | I2C (J3/J4) no canto superior direito | XIAO junto ao display\n')
    f.write('  display na borda direita | I2C (J3/J4) em cima a direita, a frente do XIAO | SD (J2) vertical a esquerda, modulo deitado 3 mm abaixo do XIAO | bateria (J5) embaixo a direita\n\n')
    f.write('COMPONENTES\n')
    f.write('  U1   XIAO ESP32-S3 sobre 2 barras de pinos femea 1x7 (15,24 mm entre as colunas)\n')
    f.write('  SW1  chave deslizante 3 pinos (passo 2,54): BAT+ | COM | (livre). Liga a bateria ao XIAO.\n')
    f.write('  XB+  pad: fio ate o pad BAT+ do verso do XIAO      XB-  pad: fio ate o pad BAT- do verso do XIAO\n')
    f.write('  J1   barra 1x7 display, de cima para baixo: CS DC RST SDA SCL VCC GND\n')
    f.write('  J2   barra 1x6 cartao SD, vertical junto a faixa livre, de cima para baixo: 3V3 CS MOSI CLK MISO GND (modulo apontando para a direita)\n')
    f.write('  J3   barra 1x4 I2C CardKB:  SDA GND VCC SCL     J4  barra 1x4 I2C PN532: SDA GND VCC SCL\n')
    f.write('  J5   barra 1x3 bateria, embaixo a direita: NTC(amarelo) BAT+(vermelho) BAT-(preto). BAT+ e NTC seguem por fio ate a chave e o R3a.\n')
    f.write('  R1, R2 100k (divisor da bateria -> D0)    R3 10k (pull-up do NTC -> D1)\n')
    f.write('  Opcional: C1 100-220 uF entre 3V3 e GND perto do XIAO (pads 3V3/GND das barras)\n')
    f.write('  Pads reforcados: cada pad cresce o quanto a folga de %.1f mm deixa (redondos de ate 2,5 mm ou ovais de ate\n' % CL)
    f.write('  2,5 x 4,3 mm). Os da bateria, da chave, dos resistores e dos fios XB+/XB- sao ajustados primeiro.\n')
    for p in PRIORIDADE:
        (x1, y1), (x2, y2), r = pad_eixo(p)
        f.write('    %-6s %.1f x %.1f mm\n' % (p, 2 * r + abs(x2 - x1), 2 * r + abs(y2 - y1)))
    f.write('  Prenda os fios da bateria e do XIAO com cola quente perto do pad: o fio nao pode puxar o cobre.\n\n')
    f.write('JUMPERS (fio isolado no lado dos componentes)\n')
    for i, (net, a, b, txt) in enumerate(JUMPERS):
        f.write('  JP%d  %-5s %s -> %s : %s\n' % (i + 1, net, a, b, txt))
    f.write('\nMUDANCAS NO SOFTWARE (3 constantes)\n')
    f.write('  term.py     LCD_SCK, LCD_MOSI = 7, 8     (MOSI passa a ser o D9 / GPIO8)\n')

    f.write('  storage.py  SD_CS = 9  (D10)   SD_MISO = 44  (D7)\n')
    f.write('  bateria.py  PIN_BAT = 1 (D0)   PIN_NTC = 2 (D1)   (trocados entre si)\n')
    f.write('  O ESP32-S3 aceita qualquer pino para SPI (matriz de GPIO); a 20 MHz nao muda nada.\n\n')
    f.write('REDES\n')
    for n, l in NETS.items():
        f.write('  %-7s %s\n' % (n, ', '.join(l)))
    f.write('  (R2 liga VDIV ao pad XB-, que e o GND vindo pelo fio do BAT- do XIAO)\n')
