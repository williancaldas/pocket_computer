#!/usr/bin/env python3
"""Baixa as ciclovias do DF (dados abertos da Semob-DF) e grava sd/mapas/ciclovias.cic para o app GPS do Mirim.

    python3 descktop/ciclovias_df.py [--json arquivo.json]

Depois copie o arquivo para /sd/mapas no Mirim (cartao ou app Web, aba Arquivos).

Formato MIRICIC1 (little-endian): lat0 lon0 (d), metros totais (I), n de regioes, nomes e linhas (H H H);
regiao: tam nome (B B), metros (I), caixa (4h); nome: tam, regiao (B B), texto;
linha: tipo, luz (B B), nome, pontos (H H), caixa (4h) e os pontos (h h). Coordenadas em passos de 2 m.
"""
import argparse, json, math, os, struct, sys, unicodedata, urllib.request

URL = ('https://geoserver.semob.df.gov.br/geoserver/semob/ows?service=WFS&version=2.0.0&request=GetFeature'
       '&typeName=semob:ciclovias_existentes&outputFormat=application/json&srsName=EPSG:4326')
SAIDA = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'sd', 'mapas', 'ciclovias.cic')
LAT0, LON0, PASSO, TOL = -15.79, -47.81, 2.0, 2.5
TIPOS = {'ciclovia': 0, 'infraestrutura em parques': 0, 'ciclofaixa': 1}       # o resto: 2, dividida com pedestre ou carro


def ascii_(s):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(s or '')) if ord(c) < 128).strip()


def dp(p, tol):
    """Douglas-Peucker."""
    if len(p) < 3:
        return p
    (ax, ay), (bx, by) = p[0], p[-1]
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy

    def dist(q):
        f = 0 if L2 == 0 else max(0, min(1, ((q[0] - ax) * dx + (q[1] - ay) * dy) / L2))
        return math.hypot(q[0] - ax - f * dx, q[1] - ay - f * dy)
    i = max(range(1, len(p) - 1), key=lambda k: dist(p[k]))
    return [p[0], p[-1]] if dist(p[i]) <= tol else dp(p[:i + 1], tol)[:-1] + dp(p[i:], tol)


def comp(p):
    return sum(math.dist(a, b) for a, b in zip(p, p[1:]))


def emendar(ls):
    """Junta os trechos que se tocam (ate 2 m): menos linhas para o Mirim percorrer."""
    ls = [l for l in ls if len(l) > 1]
    out = []
    while ls:
        a = ls.pop()
        mudou = True
        while mudou:
            mudou = False
            for i, b in enumerate(ls):
                if math.dist(a[-1], b[0]) < 2:
                    a = a + b[1:]
                elif math.dist(a[-1], b[-1]) < 2:
                    a = a + b[-2::-1]
                elif math.dist(a[0], b[-1]) < 2:
                    a = b + a[1:]
                elif math.dist(a[0], b[0]) < 2:
                    a = b[:0:-1] + a
                else:
                    continue
                ls.pop(i)
                mudou = True
                break
        out.append(a)
    return out


def caixa(pts):
    return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', help='GeoJSON ja baixado')
    a = ap.parse_args()
    if a.json:
        d = json.load(open(a.json, encoding='utf-8'))
    else:
        print('baixando da Semob-DF...')
        d = json.load(urllib.request.urlopen(urllib.request.Request(URL, headers={'User-Agent': 'mirim-gps/1.0'}), timeout=180))
    kx, ky = 111320.0 * math.cos(math.radians(LAT0)), 110540.0
    grupos, metros, regs = {}, 0.0, {}
    for f in d['features']:
        g, p = f['geometry'], f['properties']
        if not g:
            continue
        ls = g['coordinates'] if g['type'] == 'MultiLineString' else [g['coordinates']]
        reg = ascii_(p['regiao_adm']) or 'DF'
        ch = (TIPOS.get(ascii_(p['tipologia']).lower(), 2), {'sim': 1, 'nao': 0}.get(p['iluminacao'], 2),
              ' '.join(ascii_(p['descricao']).split())[:40] or 'sem nome', reg)
        for l in ls:
            q = [((c[0] - LON0) * kx, (c[1] - LAT0) * ky) for c in l]
            if not all(math.isfinite(v) and abs(v) < 60000 for c in q for v in c):
                sys.exit('coordenada fora do DF: ' + str(p))
            grupos.setdefault(ch, []).append(q)
            metros += comp(q)
            r = regs.setdefault(reg, [0.0, []])
            r[0] += comp(q)
            r[1] += q
    nr = sorted(regs)
    nomes = sorted({(k[2], k[3]) for k in grupos})
    linhas = []
    for (t, luz, n, r), ls in grupos.items():
        for l in emendar(ls):
            q = []
            for x, y in dp(l, TOL):
                c = (round(x / PASSO), round(y / PASSO))
                if not q or q[-1] != c:
                    q.append(c)
            if len(q) > 1:
                linhas.append((t, luz, nomes.index((n, r)), q))
    linhas.sort(key=lambda l: -l[0])                       # as ciclovias de verdade por cima
    b = bytearray(b'MIRICIC1' + struct.pack('<ddIHHH', LAT0, LON0, round(metros), len(nr), len(nomes), len(linhas)))
    for r in nr:
        m, pts = regs[r]
        b += struct.pack('<BBI4h', len(r), 0, round(m), *[round(v / PASSO) for v in caixa(pts)]) + r.encode()
    for n, r in nomes:
        b += struct.pack('<BB', len(n), nr.index(r)) + n.encode()
    for t, luz, n, q in linhas:
        b += struct.pack('<BBHH4h', t, luz, n, len(q), *caixa(q)) + struct.pack('<%dh' % (2 * len(q)), *[v for c in q for v in c])
    with open(SAIDA, 'wb') as f:
        f.write(b)
    print('%.0f km, %d regioes, %d nomes, %d linhas, %d pontos, %d KB -> %s' % (
        metros / 1000, len(nr), len(nomes), len(linhas), sum(len(l[3]) for l in linhas), len(b) // 1024, os.path.normpath(SAIDA)))
    print('depois de simplificar: %.0f km' % (sum(comp(l[3]) for l in linhas) * PASSO / 1000))


if __name__ == '__main__':
    main()
