#!/usr/bin/env python3
# mapa_osm.py — gera no PC o mapa offline e a rota de bicicleta para o app GPS do Mirim
#
# Usa o mesmo codigo que o Mirim (system/mapas.py): baixa as ruas de uma regiao do OpenStreetMap
# (Overpass API), simplifica as linhas e grava em sd/mapas/:
#   <nome>.map          ruas para desenhar (binario, ~100 KB)
#   <nome>.gra          grafo das ruas, para montar rotas na aba GPS do app Web
#   <nome>.info.json    centro, tamanho e contagens
#   <nome>_rota.json    rota de bicicleta (com --de e --ate): pontos, curvas e nomes das ruas
# Copie os arquivos para /sd/mapas/ no cartao (ou pelo app Web, aba Arquivos).
# O proprio Mirim tambem baixa mapas (app GPS > Baixar mapa, ou aba GPS do app Web).
#
# Exemplos:
#   python3 descktop/mapa_osm.py                 # Brasilia: Torre de TV -> Praca dos Tres Poderes
#   python3 descktop/mapa_osm.py --nome casa --centro -15.82,-47.93 --raio 2000 \
#           --de -15.835,-47.940 --ate -15.810,-47.905
#   python3 descktop/mapa_osm.py --osm bsb.json  # usa um JSON do Overpass ja baixado ('out body geom')
#
# Dados (c) colaboradores do OpenStreetMap, licenca ODbL.

import argparse, io, json, math, os, sys
import urllib.parse, urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, 'system'))
import mapas  # noqa: E402
import types  # noqa: E402
sys.modules.setdefault('ui', types.ModuleType('ui'))      # gps_online importa o ui do Mirim; aqui so usamos as contas
import gps_online  # noqa: E402


def altitudes(r):
    """Perfil de subidas da rota (Open-Meteo), como a aba GPS do app Web grava."""
    ad, ll = gps_online.perfil(r, 80)
    url = 'https://api.open-meteo.com/v1/elevation?latitude=%s&longitude=%s' % (
        ','.join('%.5f' % p[0] for p in ll), ','.join('%.5f' % p[1] for p in ll))
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': mapas.AGENTE}), timeout=30) as f:
        alt = json.load(f)['elevation']
    r['alt'], r['alt_d'] = alt, ad
    r['sobe'], r['desce'], r['rampa'] = gps_online.subidas(ad, alt)


def par(s):
    a, b = s.split(',')
    return float(a), float(b)


def linhas_overpass(consulta):
    corpo = urllib.parse.urlencode({'data': consulta}).encode()
    erros = []
    for host, cam in mapas.OVERPASS:
        print('Baixando do', host, '...')
        req = urllib.request.Request('https://%s%s' % (host, cam), data=corpo, headers={'User-Agent': mapas.AGENTE})
        try:
            with urllib.request.urlopen(req, timeout=240) as r:
                texto = r.read().decode('utf-8')
        except Exception as e:
            erros.append('%s: %s' % (host, e))
            continue
        if '"elements"' in texto:
            return io.StringIO(texto)
        erros.append('%s: resposta sem dados' % host)
    sys.exit('Nao baixou: ' + '; '.join(erros))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Mapa offline e rota de bicicleta para o app GPS do Mirim')
    ap.add_argument('--nome', default='brasilia')
    ap.add_argument('--centro', help='lat,lon do centro do mapa')
    ap.add_argument('--raio', type=int, help='metros do centro ate a borda (ate %d no Mirim)' % mapas.RAIO_MAX_M)
    ap.add_argument('--bbox', default='-15.815,-47.915,-15.775,-47.850',
                    help='sul,oeste,norte,leste (usado quando nao ha --centro)')
    ap.add_argument('--de', default='-15.7905,-47.8925', help='lat,lon da partida (padrao: Torre de TV)')
    ap.add_argument('--ate', default='-15.8003,-47.8608', help='lat,lon da chegada (padrao: Praca dos Tres Poderes)')
    ap.add_argument('--via', action='append', default=[], help='lat,lon de uma parada no meio (pode repetir)')
    ap.add_argument('--perfil', default='bike', choices=sorted(mapas.PERFIS))
    ap.add_argument('--sem-rota', action='store_true')
    ap.add_argument('--osm', help='JSON do Overpass ja baixado (sem internet)')
    ap.add_argument('--saida', default=os.path.join(RAIZ, 'sd', 'mapas'))
    a = ap.parse_args()

    if a.centro:
        lat, lon = par(a.centro)
        raio = a.raio or 2000
        consulta, bbox = mapas.consulta(lat, lon, raio)
    else:
        s, w, n, e = [float(v) for v in a.bbox.split(',')]
        lat, lon = (s + n) / 2, (w + e) / 2
        raio = a.raio or int(max((n - s) / 2 * 110540, (e - w) / 2 * 111320 * math.cos(math.radians(lat))))
        bbox = [s, w, n, e]
        consulta = ('[out:json][timeout:120];way["highway"~"^(%s)$"](%f,%f,%f,%f);out body geom;'
                    % ('|'.join(mapas.VIAS), s, w, n, e))
    con = mapas.Construtor(lat, lon, raio)
    lei = mapas.Leitor(con.via)
    fonte = open(a.osm, encoding='utf-8') if a.osm else linhas_overpass(consulta)
    for ln in fonte:
        lei.linha(ln)
    lei.fim()
    if not con.n_mapa:
        sys.exit('Nenhuma rua na regiao.' + (' Overpass: ' + lei.erro if lei.erro else ''))
    info = mapas.gravar(con, a.saida, a.nome, None, {'centro': [lat, lon], 'raio_m': raio, 'bbox': list(bbox)})
    print('Mapa: %d vias, %d pontos, %d KB; grafo: %d cruzamentos, %d trechos -> %s' % (
        info['vias'], info['pontos'], info['kb'], info['vertices'], info['arestas'], a.saida))
    if not a.sem_rota:
        g = mapas.Grafo(os.path.join(a.saida, a.nome + '.gra'))
        pontos = [par(a.de)] + [par(v) for v in a.via] + [par(a.ate)]
        r = g.rota(pontos, a.perfil, a.nome)
        try:
            altitudes(r)
            print('Subidas: sobe %d m, desce %d m, rampa maxima %.1f%%' % (r['sobe'], r['desce'], r['rampa']))
        except Exception as e:
            print('Sem perfil de subidas (Open-Meteo):', e)
        with open(os.path.join(a.saida, a.nome + '_rota.json'), 'w') as f:
            json.dump(r, f, separators=(',', ':'))
        print('Rota: %.2f km, %d pontos, %d curvas -> %s_rota.json' % (r['metros'] / 1000, len(r['pontos']),
                                                                       len(r['curvas']), a.nome))
        for c in r['curvas']:
            print('   %5.2f km  %-14s %4d graus  %s' % (c['km'], c['dir'], c['ang'], c['rua']))
