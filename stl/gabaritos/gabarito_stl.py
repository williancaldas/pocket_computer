# gabarito_stl.py — gabaritos (stencils) impressos em 3D para desenhar as trilhas com caneta
# permanente direto no cobre da placa do Mirim (50x50 mm). Usa a geometria de pcb_mirim.py.
#
# As trilhas sao divididas em GRUPOS, um gabarito por grupo, de modo que dentro de cada gabarito
# nenhuma parede entre ranhuras fique mais fina que PAREDE_MIN. Assim nada se mexe na impressao.
# Uso: encaixe o gabarito 1, pinte as ranhuras e furos; troque pelo 2, pinte; pelo 3, pinte.
# O encaixe (aba em volta da placa) garante que os tres ficam alinhados entre si.
#
# Saida: gabarito_1.stl/.3mf, gabarito_2..., gabarito_previa.svg/.png

import io, contextlib, importlib.util, itertools, zipfile, math
import numpy as np
import trimesh
import manifold3d as mf
from shapely.geometry import LineString, Point, box
from shapely.ops import unary_union

spec = importlib.util.spec_from_file_location('pcb', 'pcb_mirim.py')
pcb = importlib.util.module_from_spec(spec)
with contextlib.redirect_stdout(io.StringIO()):
    spec.loader.exec_module(pcb)

BOARD = pcb.BOARD
RANHURA = 1.0       # largura da ranhura (caneta 0,5-0,7 mm)
MARGEM_PAD = 0.05   # o furo do pad no gabarito e o pad do pcb_mirim.py (oval ou redondo) menos esta margem
PAREDE_MIN = 1.0    # parede minima entre ranhuras dentro de um mesmo gabarito
ESP = 1.0           # espessura da chapa com o desenho
PAREDE = 2.0        # largura da moldura
ABA = 2.5           # altura da aba que abraca a placa
FOLGA = 0.3         # folga de cada lado para a placa entrar

def esp(x):          # espelha: o gabarito fica sobre o cobre, logo o desenho e o espelhado
    return BOARD - x
def Y3(y):           # o desenho usa y para baixo (SVG); no solido 3D o y cresce para cima
    return BOARD - y

# Todo pad e pintado, inclusive os ligados so por fio (BAT+, chave, XB-) e os sem ligacao (5V, D6, chave livre):
# sem tinta o percloreto corroi o cobre em volta do furo e o pad sai fraco. Cada pad sem rede vira um item proprio.
pads_de = {n: list(l) for n, l in pcb.NETS.items()}
for p in pcb.P:
    if p not in pcb.NET_OF:
        pads_de[p] = [p]
nets = list(pads_de)

def pad_forma(p):    # o pad (redondo ou oval) ja espelhado, menos a margem
    (x1, y1), (x2, y2), r = pcb.pad_eixo(p)
    if (x1, y1) == (x2, y2):
        return Point(esp(x1), Y3(y1)).buffer(r - MARGEM_PAD, resolution=24)
    return LineString([(esp(x1), Y3(y1)), (esp(x2), Y3(y2))]).buffer(r - MARGEM_PAD, resolution=24, cap_style=1)

def corte(n):        # o que o gabarito abre para a rede n: ranhuras das trilhas + pads
    formas = [LineString([(esp(a[0]), Y3(a[1])), (esp(b[0]), Y3(b[1]))]).buffer(RANHURA / 2, cap_style=1)
              for a, b in pcb.segs(n)] if n in pcb.NETS else []
    formas += [pad_forma(p) for p in pads_de[n]]
    return unary_union(formas)
corte_de = {n: corte(n) for n in nets}

# ---------- divide em grupos: redes "vizinhas" (parede ficaria fina) vao para gabaritos diferentes ----------
adj = {n: set() for n in nets}
for a, b in itertools.combinations(nets, 2):
    if corte_de[a].distance(corte_de[b]) < PAREDE_MIN - 0.02:
        adj[a].add(b); adj[b].add(a)
def colorir(k):           # tenta pintar com k cores (backtracking); None se nao der
    ordem = sorted(nets, key=lambda n: -len(adj[n]))
    cor = {}
    def rec(i):
        if i == len(ordem):
            return True
        n = ordem[i]
        for c in range(k):
            if all(cor.get(v) != c for v in adj[n]):
                cor[n] = c
                if rec(i + 1):
                    return True
                del cor[n]
        return False
    return cor if rec(0) else None
grupo = None
for k in range(2, 8):
    grupo = colorir(k)
    if grupo:
        break
NG = max(grupo.values()) + 1
grupos = [[n for n in nets if grupo[n] == g] for g in range(NG)]

# ---------- geometria comum ----------
L = BOARD + 2 * (FOLGA + PAREDE)          # lado externo da moldura
o = -(FOLGA + PAREDE)                     # origem da moldura
moldura2d = box(o, o, o + L, o + L)
aba2d = moldura2d.difference(box(-FOLGA, -FOLGA, BOARD + FOLGA, BOARD + FOLGA))
# entalhe de orientacao: canto da chave liga/desliga (em cima a esquerda na vista de cima -> em cima a direita no espelho)
ent = Point(esp(0) + FOLGA + PAREDE, Y3(-FOLGA - PAREDE)).buffer(2.2)

def cross(poly2d):
    partes = [poly2d] if poly2d.geom_type == 'Polygon' else list(poly2d.geoms)
    aneis = []
    for p in partes:
        aneis.append(list(p.exterior.coords)[:-1])
        for i in p.interiors:
            aneis.append(list(i.coords)[:-1])
    return mf.CrossSection(aneis, mf.FillRule.EvenOdd)

def salvar_3mf(m, nome, titulo):
    m = m.copy(); b = m.bounds
    m.apply_translation((-(b[0][0] + b[1][0]) / 2, -(b[0][1] + b[1][1]) / 2, -b[0][2]))
    verts = '\n'.join('<vertex x="%.4f" y="%.4f" z="%.4f"/>' % tuple(v) for v in m.vertices)
    tris = '\n'.join('<triangle v1="%d" v2="%d" v3="%d"/>' % tuple(f) for f in m.faces)
    model = ('<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" '
             'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n<metadata name="Title">%s</metadata>\n'
             '<resources><object id="1" name="%s" type="model"><mesh><vertices>\n%s\n</vertices><triangles>\n%s\n'
             '</triangles></mesh></object></resources>\n<build><item objectid="1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/></build></model>'
             % (titulo, nome, verts, tris))
    ct = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    with zipfile.ZipFile(nome + '.3mf', 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', ct); z.writestr('_rels/.rels', rels); z.writestr('3D/3dmodel.model', model)

cores = ['#1b7', '#c41', '#27c', '#b80', '#92b', '#178', '#a35']
svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="%dmm" height="%dmm" viewBox="%.1f %.1f %.1f %.1f">' % ((L + 2) * (NG + 1), L + 8, o - 1, o - 7, (L + 2) * (NG + 1), L + 8)]
svg.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="white"/>' % (o - 1, o - 7, (L + 2) * (NG + 1), L + 8))

for g, lista in enumerate(grupos):
    abertura = unary_union([corte_de[n] for n in lista])
    chapa2d = moldura2d.difference(abertura).difference(ent)
    # marcas do numero do gabarito: g+1 entalhes na borda de cima
    marcas = [Point(o + 6 + 4 * k, Y3(o)).buffer(1.0) for k in range(g + 1)]
    chapa2d = chapa2d.difference(unary_union(marcas))
    aba_g = aba2d.difference(ent).difference(unary_union(marcas))
    npoly = 1 if chapa2d.geom_type == 'Polygon' else len(chapa2d.geoms)
    r = PAREDE_MIN / 2 - 0.02
    perdida = chapa2d.area - chapa2d.buffer(-r).buffer(r).area
    chapa = cross(chapa2d).extrude(ESP)
    aba = cross(aba_g).extrude(ABA).translate((0, 0, -ABA))
    sol = (chapa + aba).rotate((180, 0, 0)).translate((0, 0, ESP))   # chapa na mesa, aba para cima
    mesh = sol.to_mesh()
    m = trimesh.Trimesh(vertices=np.asarray(mesh.vert_properties)[:, :3], faces=np.asarray(mesh.tri_verts))
    nome = 'gabarito_%d' % (g + 1)
    m.export(nome + '.stl'); salvar_3mf(m, nome, 'Gabarito Mirim %d de %d - caneta' % (g + 1, NG))
    print('%s: %s | pecas=%d | area com parede < %.1f mm: %.2f mm2 | manifold=%s' % (nome, ', '.join(lista), npoly, PAREDE_MIN, perdida, m.is_watertight))
    # previa
    dx = g * (L + 2)
    def ring(rg):
        return 'M' + ' L'.join('%.2f,%.2f' % (c[0] + dx, Y3(c[1])) for c in rg.coords) + ' Z'
    for p in ([chapa2d] if chapa2d.geom_type == 'Polygon' else chapa2d.geoms):
        svg.append('<path d="%s" fill="%s" fill-rule="evenodd"/>' % (ring(p.exterior) + ' ' + ' '.join(ring(i) for i in p.interiors), cores[g % len(cores)]))
    svg.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="none" stroke="#123" stroke-width="0.3" stroke-dasharray="1,1"/>' % (-FOLGA + dx, -FOLGA, BOARD + 2 * FOLGA, BOARD + 2 * FOLGA))
    svg.append('<text x="%.1f" y="%.1f" font-size="2.4" font-family="sans-serif">Gabarito %d</text>' % (o + dx, o - 3.0, g + 1))
    svg.append('<text x="%.1f" y="%.1f" font-size="1.4" font-family="sans-serif">%s</text>' % (o + dx, o - 0.8, ', '.join(lista)))
    # contornos dos conectores (espelhados) e nomes dos pinos deste gabarito
    CONN = [('J1 DISPLAY', ['LCD_CS', 'LCD_DC', 'LCD_RST', 'LCD_SDA', 'LCD_SCL', 'LCD_VCC', 'LCD_GND']),
            ('J2 SD', ['SD_3V3', 'SD_CS', 'SD_MOSI', 'SD_CLK', 'SD_MISO', 'SD_GND']),
            ('J3 CardKB', ['I_GND1', 'I_VCC1', 'I_SDA1', 'I_SCL1']), ('J4 PN532', ['I_GND2', 'I_VCC2', 'I_SDA2', 'I_SCL2']),
            ('J5 BAT', ['NTC', 'BAT-', 'BAT+']), ('SW1', ['SW_IN', 'SW_COM', 'SW_NC']),
            ('XIAO esq.', ['D0', 'D1', 'D2', 'D3', 'D4', 'D5', 'D6']), ('XIAO dir.', ['5V', 'GND', '3V3', 'D10', 'D9', 'D8', 'D7']),
            ('R1', ['R1a', 'R1b']), ('R2', ['R2a', 'XB-']), ('R3', ['R3a', 'R3b'])]
    def rot(n):
        return n.split('_')[-1].replace('1', '').replace('2', '') if '_' in n and not n.startswith('SW') else n.replace('SW_', '')
    for titulo, pins in CONN:
        xs = [esp(pcb.P[p][0]) + dx for p in pins]; ys = [pcb.P[p][1] for p in pins]
        svg.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="none" stroke="#fff" stroke-width="0.25" stroke-dasharray="0.6,0.4"/>'
                   % (min(xs) - 1.27, min(ys) - 1.27, max(xs) - min(xs) + 2.54, max(ys) - min(ys) + 2.54))
        tx, ty = (min(xs) - 1.2, max(ys) + 2.5) if len(set(xs)) > 1 else (max(xs) + 1.5, min(ys) - 1.6)
        svg.append('<text x="%.1f" y="%.1f" font-size="1.3" fill="#fff" font-family="sans-serif">%s</text>' % (tx, ty, titulo))
    for n in lista:
        for p in pads_de[n]:
            x, y = esp(pcb.P[p][0]) + dx, pcb.P[p][1]
            svg.append('<text x="%.1f" y="%.1f" font-size="1.0" font-weight="bold" fill="#000" font-family="sans-serif">%s</text>' % (x + 1.1, y - 0.9, rot(p)))
        if not pcb.segs(n):          # rede so de fio ou pad sem ligacao: nao tem trilha para rotular
            continue
        # nome da rede no meio do segmento mais longo
        a, b = max(pcb.segs(n), key=lambda sg: math.dist(*sg))
        mx, my = (esp(a[0]) + esp(b[0])) / 2 + dx, (a[1] + b[1]) / 2
        vert = abs(a[0] - b[0]) < 0.01
        svg.append('<text x="%.1f" y="%.1f" font-size="1.1" fill="#ff0" font-family="sans-serif" text-anchor="middle"%s>%s</text>'
                   % (mx + (1.4 if vert else 0), my - (0 if vert else 0.9), ' transform="rotate(-90 %.1f %.1f)"' % (mx + 1.4, my) if vert else '', n))
# painel extra: gabarito de furacao (gabarito_furos.py), mesma moldura, um furo por pad
dx = NG * (L + 2)
svg.append('<text x="%.1f" y="%.1f" font-size="2.4" font-family="sans-serif">Gabarito de furacao</text>' % (o + dx, o - 3.0))
svg.append('<text x="%.1f" y="%.1f" font-size="1.4" font-family="sans-serif">48 furos-guia (broca 1,0 ou 1,2 mm), chapa de 2 mm</text>' % (o + dx, o - 0.8))
svg.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#777"/>' % (o + dx, o, L, L))
svg.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="none" stroke="#123" stroke-width="0.3" stroke-dasharray="1,1"/>' % (-FOLGA + dx, -FOLGA, BOARD + 2 * FOLGA, BOARD + 2 * FOLGA))
for n, (x, y) in pcb.P.items():
    X = esp(x) + dx
    svg.append('<circle cx="%.2f" cy="%.2f" r="1.2" fill="#bbb"/><circle cx="%.2f" cy="%.2f" r="0.55" fill="white"/>' % (X, y, X, y))
    svg.append('<text x="%.1f" y="%.1f" font-size="0.9" font-family="sans-serif" fill="#fff">%s</text>' % (X + 1.0, y - 0.8, n.replace('LCD_', '').replace('SD_', '').replace('I_', '').replace('SW_', '')))
svg.append('</svg>')
open('gabarito_previa.svg', 'w').write('\n'.join(svg))
print('grupos:', NG)
