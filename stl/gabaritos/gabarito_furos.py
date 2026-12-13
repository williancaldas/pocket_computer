# gabarito_furos.py — gabarito de FURACAO impresso em 3D para a placa do Mirim (50x50 mm).
# Mesma moldura/aba dos gabaritos de caneta (encaixa por cima do lado do cobre), chapa mais grossa
# e um furo-guia em cada pad. Apoie a broca no furo e fure: todos os furos saem no passo certo (2,54 mm).
# Saida: gabarito_furos_1mm.stl/.3mf (broca 1,0 mm) e gabarito_furos_1.2mm.stl/.3mf (broca 1,2 mm)

import io, contextlib, importlib.util, zipfile
import numpy as np
import trimesh
import manifold3d as mf
from shapely.geometry import Point, box
from shapely.ops import unary_union

spec = importlib.util.spec_from_file_location('pcb', 'pcb_mirim.py')
pcb = importlib.util.module_from_spec(spec)
with contextlib.redirect_stdout(io.StringIO()):
    spec.loader.exec_module(pcb)

BOARD = pcb.BOARD
ESP = 2.0           # espessura da chapa (guia mais alto = broca mais reta)
PAREDE = 2.0
ABA = 2.5
FOLGA = 0.3
ESCAREADO = 2.4     # boca alargada em cima do furo para a broca "achar" o furo

def esp(x):
    return BOARD - x
def Y3(y):           # y do desenho (para baixo) -> y do solido (para cima)
    return BOARD - y

L = BOARD + 2 * (FOLGA + PAREDE)
o = -(FOLGA + PAREDE)
moldura2d = box(o, o, o + L, o + L)
aba2d = moldura2d.difference(box(-FOLGA, -FOLGA, BOARD + FOLGA, BOARD + FOLGA))
ent = Point(esp(0) + FOLGA + PAREDE, Y3(-FOLGA - PAREDE)).buffer(2.2)   # canto da chave liga/desliga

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

pads = [(esp(x), Y3(y)) for (x, y) in pcb.P.values()]

for broca, nome in ((1.0, 'gabarito_furos_1mm'), (1.2, 'gabarito_furos_1.2mm')):
    furo = broca + 0.15                       # folga para a broca girar sem morder o PLA
    furos = unary_union([Point(x, y).buffer(furo / 2, resolution=20) for x, y in pads])
    bocas = unary_union([Point(x, y).buffer(ESCAREADO / 2, resolution=20) for x, y in pads])
    # chapa inteira com o furo fino; a parte de cima (0,6 mm) com a boca alargada
    chapa = cross(moldura2d.difference(furos).difference(ent)).extrude(ESP)
    boca = cross(bocas).extrude(0.6).translate((0, 0, ESP - 0.6))
    chapa = chapa - boca
    aba = cross(aba2d.difference(ent)).extrude(ABA).translate((0, 0, -ABA))
    sol = chapa + aba
    # imprimir com a face que encosta no cobre (z=0) virada para cima: a chapa fica na mesa, aba para cima
    sol = sol.rotate((180, 0, 0)).translate((0, 0, ESP))
    mesh = sol.to_mesh()
    m = trimesh.Trimesh(vertices=np.asarray(mesh.vert_properties)[:, :3], faces=np.asarray(mesh.tri_verts))
    m.export(nome + '.stl'); salvar_3mf(m, nome, 'Gabarito de furacao Mirim - broca %.1f mm' % broca)
    print(nome, 'furos=%d  diametro=%.2f  manifold=%s' % (len(pads), furo, m.is_watertight))

# previa
svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="%dmm" height="%dmm" viewBox="%.1f %.1f %.1f %.1f">' % (L + 2, L + 2, o - 1, o - 1, L + 2, L + 2),
       '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="white"/>' % (o - 1, o - 1, L + 2, L + 2),
       '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#777"/>' % (o, o, L, L),
       '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="none" stroke="#123" stroke-width="0.3" stroke-dasharray="1,1"/>' % (-FOLGA, -FOLGA, BOARD + 2 * FOLGA, BOARD + 2 * FOLGA)]
for n, (x, y) in pcb.P.items():
    X = esp(x)
    svg.append('<circle cx="%.2f" cy="%.2f" r="1.2" fill="#bbb"/><circle cx="%.2f" cy="%.2f" r="0.55" fill="white"/>' % (X, y, X, y))
    svg.append('<text x="%.1f" y="%.1f" font-size="0.9" font-family="sans-serif" fill="#fff">%s</text>' % (X + 1.0, y - 0.8, n.replace('LCD_', '').replace('SD_', '').replace('I_', '').replace('SW_', '')))
svg.append('</svg>')
open('gabarito_furos_previa.svg', 'w').write('\n'.join(svg))
