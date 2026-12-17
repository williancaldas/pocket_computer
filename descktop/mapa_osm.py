#!/usr/bin/env python3
# mapa_osm.py — gera o mapa offline e a rota de bicicleta para o app GPS do Mirim
#
# Roda no PC (CPython 3, so stdlib). Baixa as ruas de uma regiao do OpenStreetMap (Overpass API),
# simplifica as linhas e grava um arquivo binario pequeno que o Mirim desenha sem internet.
# Com --de e --ate, tambem calcula a rota de bicicleta (Dijkstra sobre as ruas) e as curvas.
#
# Saida (copie a pasta para o cartao SD, em /sd/mapas/):
#   sd/mapas/<nome>.map         ruas: tipo, nome e pontos em metros a partir do centro
#   sd/mapas/<nome>_rota.json   rota: pontos (lat, lon), curvas e nomes das ruas
#
# Exemplos:
#   python3 descktop/mapa_osm.py                 # Brasilia: Torre de TV -> Praca dos Tres Poderes
#   python3 descktop/mapa_osm.py --nome casa --bbox -15.84,-47.95,-15.80,-47.90 \
#           --de -15.835,-47.940 --ate -15.810,-47.905
#   python3 descktop/mapa_osm.py --osm bsb.json  # usa um JSON do Overpass ja baixado
#
# Dados (c) colaboradores do OpenStreetMap, licenca ODbL.

import argparse, heapq, json, math, os, struct, sys, unicodedata
import urllib.parse, urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OVERPASS = 'https://overpass-api.de/api/interpreter'

# tipo gravado no mapa: 0 grande, 1 media, 2 rua, 3 ciclovia/trilha, 4 calcada/servico (so na rota)
TIPOS = {
    'motorway': 0, 'trunk': 0, 'primary': 0, 'motorway_link': 1, 'trunk_link': 1, 'primary_link': 1,
    'secondary': 1, 'secondary_link': 1, 'tertiary': 2, 'tertiary_link': 2, 'unclassified': 2,
    'residential': 2, 'living_street': 2, 'pedestrian': 2, 'cycleway': 3, 'path': 3, 'track': 3,
    'service': 4, 'footway': 4,
}
DESENHA = (0, 1, 2, 3)          # tipos que vao para o .map (servico e calcada deixam o arquivo grande demais)
# custo por metro para a bicicleta: prefere ciclovia, evita via expressa
CUSTO = {'cycleway': 0.7, 'path': 0.9, 'track': 1.2, 'residential': 1.0, 'living_street': 1.0,
         'unclassified': 1.0, 'pedestrian': 1.2, 'service': 1.1, 'footway': 1.6, 'tertiary': 1.1,
         'tertiary_link': 1.1, 'secondary': 1.3, 'secondary_link': 1.3, 'primary': 1.6,
         'primary_link': 1.6, 'trunk': 2.5, 'trunk_link': 2.5}


def sem_acento(s):
    s = unicodedata.normalize('NFKD', s or '')
    return ''.join(c for c in s if ord(c) < 128)


def baixar(bbox):
    s, w, n, e = bbox
    q = ('[out:json][timeout:90];way["highway"~"^(%s)$"](%f,%f,%f,%f);out body geom;'
         % ('|'.join(TIPOS), s, w, n, e))
    req = urllib.request.Request(OVERPASS, data=urllib.parse.urlencode({'data': q}).encode(),
                                 headers={'User-Agent': 'mirim-mapa/1.0'})
    print('Baixando ruas do OpenStreetMap...')
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.load(r)


class Proj:
    """Lat/lon -> metros (x leste, y norte) em torno do centro: plano local, erro desprezivel em ~10 km."""
    def __init__(self, lat0, lon0):
        self.lat0, self.lon0 = lat0, lon0
        self.kx = 111320.0 * math.cos(math.radians(lat0))
        self.ky = 110540.0

    def xy(self, lat, lon):
        return (lon - self.lon0) * self.kx, (lat - self.lat0) * self.ky


def dp(pts, tol):
    """Douglas-Peucker: tira pontos que se desviam menos de `tol` metros da reta."""
    if len(pts) < 3:
        return pts
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy) or 1e-9
    imax, dmax = 0, -1
    for i in range(1, len(pts) - 1):
        x, y = pts[i]
        d = abs(dy * (x - x1) - dx * (y - y1)) / L if L > 1e-6 else math.hypot(x - x1, y - y1)
        if d > dmax:
            imax, dmax = i, d
    if dmax <= tol:
        return [pts[0], pts[-1]]
    return dp(pts[:imax + 1], tol)[:-1] + dp(pts[imax:], tol)


def gravar_mapa(caminho, vias, proj, tol):
    out = bytearray(b'MIRIMAP1')
    out += struct.pack('<ddH', proj.lat0, proj.lon0, 0)
    n = 0
    pontos = 0
    for w in vias:
        t = TIPOS[w['tags']['highway']]
        if t not in DESENHA:
            continue
        pts = [proj.xy(g['lat'], g['lon']) for g in w['geometry']]
        pts = [(int(round(x)), int(round(y))) for x, y in dp(pts, tol)]
        if len(pts) < 2:
            continue
        nome = sem_acento(w['tags'].get('name', ''))[:40].encode()
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        out += struct.pack('<BBH4h', t, len(nome), len(pts), min(xs), min(ys), max(xs), max(ys)) + nome
        for x, y in pts:
            out += struct.pack('<hh', x, y)
        n += 1
        pontos += len(pts)
    struct.pack_into('<H', out, 8 + 16, n)
    with open(caminho, 'wb') as f:
        f.write(out)
    print('Mapa: %d vias, %d pontos, %d KB -> %s' % (n, pontos, len(out) // 1024, caminho))


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def montar_grafo(vias, proj):
    """No -> lista de (vizinho, custo, metros, via). Respeita mao unica (salvo oneway:bicycle=no)."""
    coord, viz = {}, {}
    for w in vias:
        tags = w['tags']
        hw = tags['highway']
        if hw not in CUSTO or tags.get('access') in ('no', 'private') or tags.get('bicycle') == 'no':
            continue
        nos = w['nodes']
        for nid, g in zip(nos, w['geometry']):
            coord[nid] = (g['lat'], g['lon'])
        mao = tags.get('oneway')
        if tags.get('oneway:bicycle') == 'no':
            mao = 'no'
        k = CUSTO[hw]
        for a, b in zip(nos, nos[1:]):
            m = dist(proj.xy(*coord[a]), proj.xy(*coord[b]))
            if mao != '-1':
                viz.setdefault(a, []).append((b, m * k, m, w))
            if mao not in ('yes', 'true', '1') or hw in ('cycleway', 'path'):
                viz.setdefault(b, []).append((a, m * k, m, w))
    return coord, viz


def mais_perto(coord, viz, proj, lat, lon):
    p = proj.xy(lat, lon)
    return min((n for n in coord if n in viz), key=lambda n: dist(proj.xy(*coord[n]), p))


def dijkstra(viz, a, b):
    custo, ant = {a: 0.0}, {}
    fila = [(0.0, a)]
    while fila:
        c, n = heapq.heappop(fila)
        if n == b:
            break
        if c > custo.get(n, 1e18):
            continue
        for m, k, _, w in viz.get(n, ()):
            nc = c + k
            if nc < custo.get(m, 1e18):
                custo[m] = nc
                ant[m] = (n, w)
                heapq.heappush(fila, (nc, m))
    if b not in ant:
        return None
    caminho, n = [], b
    while n != a:
        p, w = ant[n]
        caminho.append((n, w))
        n = p
    caminho.append((a, None))
    caminho.reverse()
    # caminho: [(no, via_que_leva_ate_ele)], a primeira via e None
    return caminho


def rumo(a, b):
    return math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 360


def calcular_curvas(pts_xy, ruas, min_ang=35, olhar=20):
    """Curva onde o rumo muda mais que min_ang graus, medido `olhar` metros antes e depois do ponto."""
    n = len(pts_xy)
    acum = [0.0]
    for i in range(1, n):
        acum.append(acum[-1] + dist(pts_xy[i - 1], pts_xy[i]))

    def ponto_em(s):
        s = max(0.0, min(acum[-1], s))
        j = 1
        while j < n - 1 and acum[j] < s:
            j += 1
        a, b = pts_xy[j - 1], pts_xy[j]
        seg = acum[j] - acum[j - 1] or 1e-9
        f = (s - acum[j - 1]) / seg
        return a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f

    curvas = []
    i = 1
    while i < n - 1:
        s = acum[i]
        r1 = rumo(ponto_em(s - olhar), pts_xy[i])
        r2 = rumo(pts_xy[i], ponto_em(s + olhar))
        d = (r2 - r1 + 540) % 360 - 180          # + direita, - esquerda
        if abs(d) >= min_ang:
            if curvas and s - acum[curvas[-1]['i']] < olhar * 1.5:
                if abs(d) > abs(curvas[-1]['ang']):
                    curvas[-1].update(i=i, ang=round(d))
            else:
                curvas.append({'i': i, 'ang': round(d)})
        i += 1
    for c in curvas:
        a = abs(c['ang'])
        lado = 'direita' if c['ang'] > 0 else 'esquerda'
        c['dir'] = 'retorno' if a > 150 else ('leve ' + lado if a < 55 else lado)
        c['rua'] = ruas[min(c['i'] + 1, n - 1)] if ruas else ''
    return curvas


def gravar_rota(caminho, vias, proj, de, ate):
    coord, viz = montar_grafo(vias, proj)
    a = mais_perto(coord, viz, proj, *de)
    b = mais_perto(coord, viz, proj, *ate)
    cam = dijkstra(viz, a, b)
    if not cam:
        print('Nao achei rota entre os dois pontos.')
        return
    pts = [coord[n] for n, _ in cam]
    ruas = [sem_acento((w or {}).get('tags', {}).get('name', '')) for _, w in cam]
    ruas[0] = ruas[1] if len(ruas) > 1 else ''
    # tira pontos repetidos
    lim, lim_r = [pts[0]], [ruas[0]]
    for p, r in zip(pts[1:], ruas[1:]):
        if p != lim[-1]:
            lim.append(p); lim_r.append(r)
    xy = [proj.xy(*p) for p in lim]
    curvas = calcular_curvas(xy, lim_r)
    total = sum(dist(xy[i - 1], xy[i]) for i in range(1, len(xy)))
    rota = {'de': list(de), 'ate': list(ate), 'metros': round(total),
            'pontos': [[round(la, 6), round(lo, 6)] for la, lo in lim], 'ruas': lim_r, 'curvas': curvas}
    with open(caminho, 'w') as f:
        json.dump(rota, f, separators=(',', ':'))
    print('Rota: %.2f km, %d pontos, %d curvas -> %s' % (total / 1000, len(lim), len(curvas), caminho))
    for c in curvas:
        print('   %-14s %4d graus  %s' % (c['dir'], c['ang'], c['rua']))


def par(s):
    a, b = s.split(',')
    return float(a), float(b)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Mapa offline e rota de bicicleta para o app GPS do Mirim')
    ap.add_argument('--nome', default='brasilia')
    ap.add_argument('--bbox', default='-15.815,-47.915,-15.775,-47.850', help='sul,oeste,norte,leste')
    ap.add_argument('--de', default='-15.7905,-47.8925', help='lat,lon da partida (padrao: Torre de TV)')
    ap.add_argument('--ate', default='-15.8003,-47.8608', help='lat,lon da chegada (padrao: Praca dos Tres Poderes)')
    ap.add_argument('--sem-rota', action='store_true')
    ap.add_argument('--osm', help='JSON do Overpass ja baixado (sem internet)')
    ap.add_argument('--tol', type=float, default=3.0, help='simplificacao das linhas, em metros')
    ap.add_argument('--saida', default=os.path.join(RAIZ, 'sd', 'mapas'))
    a = ap.parse_args()

    bbox = [float(v) for v in a.bbox.split(',')]
    if a.osm:
        with open(a.osm) as f:
            dados = json.load(f)
    else:
        dados = baixar(bbox)
    vias = [e for e in dados['elements'] if e.get('type') == 'way' and e.get('tags', {}).get('highway') in TIPOS
            and 'geometry' in e]
    if not vias:
        sys.exit('Nenhuma rua na regiao.')
    proj = Proj((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)
    os.makedirs(a.saida, exist_ok=True)
    gravar_mapa(os.path.join(a.saida, a.nome + '.map'), vias, proj, a.tol)
    if not a.sem_rota:
        gravar_rota(os.path.join(a.saida, a.nome + '_rota.json'), vias, proj, par(a.de), par(a.ate))
    print('Copie a pasta mapas/ para a raiz do cartao SD (/sd/mapas/).')
