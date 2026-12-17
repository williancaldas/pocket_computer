# mapas.py — mapas offline e rotas de bicicleta do app GPS
#
# Roda no Mirim (MicroPython) e no PC (CPython 3, usado pelo descktop/mapa_osm.py).
#
#   baixar()   baixa as ruas de uma regiao do OpenStreetMap (Overpass API) lendo a resposta linha a linha,
#              sem guardar o JSON inteiro na memoria, e grava em /sd/mapas/:
#                 <nome>.map   ruas para desenhar (MIRIMAP1, simplificadas, em metros a partir do centro)
#                 <nome>.gra   grafo das ruas para calcular rotas (MIRIGRA2: cruzamentos, mao unica, nomes e vizinhos prontos)
#   Grafo      le o .gra e calcula a rota de bicicleta (Dijkstra) entre dois ou mais pontos,
#              com as curvas e os nomes das ruas, no formato <nome>_rota.json que o gps.py usa.
#
# Dados (c) colaboradores do OpenStreetMap, licenca ODbL.

import math, struct, json, os
from array import array

try:
    import heapq
except ImportError:                     # pragma: no cover
    import uheapq as heapq

# Servidores do Overpass, tentados em ordem (o principal vive lotado)
OVERPASS = (('overpass-api.de', '/api/interpreter'),
            ('overpass.private.coffee', '/api/interpreter'),
            ('maps.mail.ru', '/osm/tools/overpass/api/interpreter'))
AGENTE = 'mirim-gps/1.0'

# highway -> classe do desenho: 0 grande, 1 media, 2 rua, 3 ciclovia/trilha, 4 so na rota (servico, calcada)
TIPOS = {
    'motorway': 0, 'trunk': 0, 'primary': 0, 'motorway_link': 1, 'trunk_link': 1, 'primary_link': 1,
    'secondary': 1, 'secondary_link': 1, 'tertiary': 2, 'tertiary_link': 2, 'unclassified': 2,
    'residential': 2, 'living_street': 2, 'pedestrian': 2, 'cycleway': 3, 'path': 3, 'track': 3,
    'service': 4, 'footway': 4,
}
VIAS = tuple(sorted(TIPOS))             # indice gravado no .gra (classe para o custo)
DESENHA = (0, 1, 2, 3)

# custo por metro em cada perfil (vias que nao estao aqui nao entram na rota: motorway)
PERFIS = {
    'bike': {'cycleway': 0.7, 'path': 0.9, 'track': 1.2, 'residential': 1.0, 'living_street': 1.0,
             'unclassified': 1.0, 'pedestrian': 1.2, 'service': 1.1, 'footway': 1.6, 'tertiary': 1.1,
             'tertiary_link': 1.1, 'secondary': 1.3, 'secondary_link': 1.3, 'primary': 1.6,
             'primary_link': 1.6, 'trunk': 2.5, 'trunk_link': 2.5},
    'curta': {'cycleway': 1.0, 'path': 1.0, 'track': 1.05, 'residential': 1.0, 'living_street': 1.0,
              'unclassified': 1.0, 'pedestrian': 1.05, 'service': 1.0, 'footway': 1.15, 'tertiary': 1.0,
              'tertiary_link': 1.0, 'secondary': 1.0, 'secondary_link': 1.0, 'primary': 1.05,
              'primary_link': 1.05, 'trunk': 1.4, 'trunk_link': 1.4},
}
NOME_PERFIL = {'bike': 'ciclovias e ruas calmas', 'curta': 'mais curta'}

TOL_M = 3.0                             # simplificacao das linhas (metros)
RAIO_MAX_M = 4000                       # maior regiao que o Mirim baixa (meio lado do quadrado)
FOLGA_M = 300                           # o que passa da borda ainda entra (ruas cortadas no limite)

_ACENTOS = {'á': 'a', 'à': 'a', 'ã': 'a', 'â': 'a', 'ä': 'a', 'é': 'e', 'è': 'e', 'ê': 'e', 'ë': 'e',
            'í': 'i', 'ì': 'i', 'î': 'i', 'ï': 'i', 'ó': 'o', 'ò': 'o', 'õ': 'o', 'ô': 'o', 'ö': 'o',
            'ú': 'u', 'ù': 'u', 'û': 'u', 'ü': 'u', 'ç': 'c', 'ñ': 'n',
            'Á': 'A', 'À': 'A', 'Ã': 'A', 'Â': 'A', 'Ä': 'A', 'É': 'E', 'È': 'E', 'Ê': 'E', 'Ë': 'E',
            'Í': 'I', 'Ì': 'I', 'Î': 'I', 'Ï': 'I', 'Ó': 'O', 'Ò': 'O', 'Õ': 'O', 'Ô': 'O', 'Ö': 'O',
            'Ú': 'U', 'Ù': 'U', 'Û': 'U', 'Ü': 'U', 'Ç': 'C', 'Ñ': 'N', 'º': 'o', 'ª': 'a', '°': ' ',
            '–': '-', '—': '-', '’': "'"}


def sem_acento(s):
    for ch in s:
        if ord(ch) > 127:
            return ''.join(_ACENTOS.get(c, '?' if ord(c) > 127 else c) for c in s)
    return s


class Proj:
    """Lat/lon -> metros (x leste, y norte) em torno do centro: plano local, erro desprezivel em ~10 km."""
    def __init__(self, lat0, lon0):
        self.lat0, self.lon0 = lat0, lon0
        self.kx = 111320.0 * math.cos(math.radians(lat0))
        self.ky = 110540.0

    def xy(self, lat, lon):
        return (lon - self.lon0) * self.kx, (lat - self.lat0) * self.ky

    def latlon(self, x, y):
        return self.lat0 + y / self.ky, self.lon0 + x / self.kx


def dp(pts, tol):
    """Douglas-Peucker sem recursao: devolve os indices dos pontos que ficam."""
    n = len(pts)
    if n < 3:
        return list(range(n))
    fica = bytearray(n)
    fica[0] = fica[n - 1] = 1
    pilha = [(0, n - 1)]
    while pilha:
        a, b = pilha.pop()
        (x1, y1), (x2, y2) = pts[a], pts[b]
        dx, dy = x2 - x1, y2 - y1
        L = math.sqrt(dx * dx + dy * dy)
        imax, dmax = 0, -1.0
        for i in range(a + 1, b):
            x, y = pts[i]
            d = abs(dy * (x - x1) - dx * (y - y1)) / L if L > 1e-6 else math.sqrt((x - x1) ** 2 + (y - y1) ** 2)
            if d > dmax:
                imax, dmax = i, d
        if dmax > tol:
            fica[imax] = 1
            pilha.append((a, imax))
            pilha.append((imax, b))
    return [i for i in range(n) if fica[i]]


# ---------------- leitura do Overpass, linha a linha ----------------
class Leitor:
    """Recebe as linhas do JSON do Overpass (saida 'out body geom', uma informacao por linha)
    e entrega cada via pronta: (ids dos nos, lista de (lat, lon), tags)."""
    def __init__(self, ao_ler_via):
        self.cb = ao_ler_via
        self.modo = ''
        self.ids, self.geo, self.tags = [], [], {}
        self.na_via = False
        self.vias = 0
        self.linhas = 0
        self.erro = ''

    def _fecha(self):
        if self.na_via and self.ids and len(self.ids) == len(self.geo):
            self.vias += 1
            self.cb(self.ids, self.geo, self.tags)
        self.na_via = False
        self.ids, self.geo, self.tags = [], [], {}
        self.modo = ''

    def linha(self, s):
        self.linhas += 1
        s = s.strip()
        if not s:
            return
        m = self.modo
        if m == 'nos':
            if s[0] == ']':
                self.modo = ''
            else:
                self.ids.append(int(s.rstrip(',')))
            return
        if m == 'geo':
            if s[0] == ']':
                self.modo = ''
            elif s[0] == '{':                     # { "lat": -15.7816971, "lon": -47.9252909 },
                p = s.split()
                try:
                    self.geo.append((float(p[2].rstrip(',')), float(p[4].rstrip(','))))
                except (IndexError, ValueError):
                    self.geo.append(None)
            else:                                  # null (no fora do recorte)
                self.geo.append(None)
            return
        if m == 'tags':
            if s[0] == '}':
                self._fecha()
                return
            i = s.find('": "')
            if i > 0:
                v = s[i + 4:].rstrip(',')
                if v.endswith('"'):
                    v = v[:-1]
                self.tags[s[1:i]] = v.replace('\\"', '"').replace('\\\\', '\\')
            return
        if s.startswith('"type"'):
            self._fecha()
            self.na_via = '"way"' in s
        elif not self.na_via:
            if s.startswith('"remark"'):          # o Overpass avisa erro (tempo esgotado, memoria)
                self.erro = s[9:].strip(' ",')[:80]
        elif s.startswith('"nodes"'):
            self.modo = 'nos'
        elif s.startswith('"geometry"'):
            self.modo = 'geo'
        elif s.startswith('"tags"'):
            self.modo = 'tags'
            if s.endswith('}') or s.endswith('},'):  # "tags": {} vazio
                self._fecha()

    def fim(self):
        self._fecha()


class Construtor:
    """Monta o .map e o .gra a partir das vias que o Leitor entrega."""
    def __init__(self, lat0, lon0, raio_m):
        self.proj = Proj(lat0, lon0)
        self.lim = raio_m + FOLGA_M
        self.mapa = bytearray()          # registros das vias (sem o cabecalho)
        self.n_mapa = 0
        self.pts_mapa = 0
        # vias para o grafo: pontos guardados em arrays (chave do no, x, y)
        self.k, self.gx, self.gy = array('i'), array('h'), array('h')
        self.vias = []                   # (inicio, fim, via, mao, nome)
        self.cont = {}                   # chave do no -> quantas vezes aparece (cruzamento se > 1)
        self.nomes, self.idx_nome = [''], {'': 0}

    def _nome(self, tags):
        n = sem_acento(tags.get('name', '') or tags.get('ref', ''))[:40]
        i = self.idx_nome.get(n)
        if i is None:
            i = self.idx_nome[n] = len(self.nomes)
            self.nomes.append(n)
        return i

    def via(self, ids, geo, tags):
        hw = tags.get('highway')
        if hw not in TIPOS:
            return
        L = self.lim
        xy = []
        for g in geo:
            if g is None:
                xy.append(None)
                continue
            x, y = self.proj.xy(g[0], g[1])
            xy.append((x, y) if -L <= x <= L and -L <= y <= L else None)
        # trechos continuos dentro da regiao
        trechos, ini = [], None
        for i, p in enumerate(xy + [None]):
            if p is not None and ini is None:
                ini = i
            elif p is None and ini is not None:
                if i - ini >= 2:
                    trechos.append((ini, i))
                ini = None
        if not trechos:
            return
        t = TIPOS[hw]
        if t in DESENHA:
            nome = sem_acento(tags.get('name', ''))[:40].encode()
            for a, b in trechos:
                pts = xy[a:b]
                q = [(int(round(pts[i][0])), int(round(pts[i][1]))) for i in dp(pts, TOL_M)]
                xs = [p[0] for p in q]; ys = [p[1] for p in q]
                self.mapa += struct.pack('<BBH4h', t, len(nome), len(q), min(xs), min(ys), max(xs), max(ys)) + nome
                for x, y in q:
                    self.mapa += struct.pack('<hh', x, y)
                self.n_mapa += 1
                self.pts_mapa += len(q)
        # grafo: so vias por onde a bicicleta pode passar
        if hw not in PERFIS['bike'] or tags.get('bicycle') == 'no':
            return
        if tags.get('access') in ('no', 'private') and tags.get('bicycle') not in ('yes', 'designated'):
            return
        ow = tags.get('oneway', '')
        if tags.get('junction') == 'roundabout' and not ow:
            ow = 'yes'
        if tags.get('oneway:bicycle') == 'no' or hw in ('cycleway', 'path', 'footway', 'pedestrian'):
            ow = 'no'
        mao = 1 if ow in ('yes', 'true', '1') else (2 if ow == '-1' else 3)    # bit0 ida, bit1 volta
        vi = VIAS.index(hw)
        nm = self._nome(tags)
        for a, b in trechos:
            i0 = len(self.k)
            for i in range(a, b):
                key = ids[i] & 0x3FFFFFFF
                self.k.append(key)
                self.gx.append(int(round(xy[i][0]))); self.gy.append(int(round(xy[i][1])))
                self.cont[key] = self.cont.get(key, 0) + 1
            self.vias.append((i0, len(self.k), vi, mao, nm))

    def gravar_mapa(self, caminho):
        with open(caminho, 'wb') as f:
            f.write(b'MIRIMAP1')
            f.write(struct.pack('<ddH', self.proj.lat0, self.proj.lon0, self.n_mapa))
            f.write(self.mapa)
        return 26 + len(self.mapa)

    def gravar_grafo(self, caminho):
        """Corta cada via nos cruzamentos: os nos viram vertices e cada pedaco vira uma aresta.
        Grava em colunas (MIRIGRA2), ja com a lista de vizinhos, para o Mirim carregar sem laco."""
        vert = {}                        # chave -> indice do vertice
        vxy = array('h')
        ea, eb, em = array('I'), array('I'), array('H')
        ev, emao, enome = bytearray(), bytearray(), array('H')
        epi = array('I', [0])            # inicio dos pontos do meio de cada aresta (em pontos)
        pts = array('h')
        k, gx, gy, cont = self.k, self.gx, self.gy, self.cont

        def vertice(i):
            key = k[i]
            v = vert.get(key)
            if v is not None and (abs(vxy[2 * v] - gx[i]) > 3 or abs(vxy[2 * v + 1] - gy[i]) > 3):
                key = key | 0x40000000              # mesma chave, outro lugar: colisao do id cortado
                v = vert.get(key)
            if v is None:
                v = vert[key] = len(vxy) // 2
                vxy.append(gx[i]); vxy.append(gy[i])
            return v

        for i0, i1, vi, mao, nm in self.vias:
            a = vertice(i0)
            meio = []
            m = 0.0
            for i in range(i0 + 1, i1):
                m += math.sqrt((gx[i] - gx[i - 1]) ** 2 + (gy[i] - gy[i - 1]) ** 2)
                if i == i1 - 1 or cont[k[i]] > 1:
                    b = vertice(i)
                    if b != a or meio:
                        if len(meio) > 2:            # simplifica os pontos do meio (so desenho da rota)
                            q = [(gx[i - len(meio) - 1], gy[i - len(meio) - 1])] + meio + [(gx[i], gy[i])]
                            meio = [q[j] for j in dp(q, TOL_M)[1:-1]]
                        ea.append(a); eb.append(b); em.append(min(65535, int(m + 0.5)))
                        ev.append(vi); emao.append(mao); enome.append(nm)
                        for x, y in meio:
                            pts.append(x); pts.append(y)
                        epi.append(len(pts) // 2)
                    a, meio, m = b, [], 0.0
                else:
                    meio.append((gx[i], gy[i]))
        nv, na = len(vxy) // 2, len(ea)
        # vizinhos (CSR): para cada vertice, (vizinho, aresta*2 + sentido)
        ini = array('I', [0] * (nv + 1))
        for e in range(na):
            if emao[e] & 1:
                ini[ea[e] + 1] += 1
            if emao[e] & 2:
                ini[eb[e] + 1] += 1
        for i in range(nv):
            ini[i + 1] += ini[i]
        nadj = ini[nv]
        viz, ar = array('I', [0] * nadj), array('I', [0] * nadj)
        pos = array('I', ini)
        for e in range(na):
            if emao[e] & 1:
                a = ea[e]
                viz[pos[a]], ar[pos[a]] = eb[e], e * 2
                pos[a] += 1
            if emao[e] & 2:
                b = eb[e]
                viz[pos[b]], ar[pos[b]] = ea[e], e * 2 + 1
                pos[b] += 1
        with open(caminho, 'wb') as f:
            f.write(b'MIRIGRA2')
            f.write(struct.pack('<ddIIIIH', self.proj.lat0, self.proj.lon0, nv, na, nadj, len(pts) // 2, len(self.nomes)))
            for col in (vxy, ini, viz, ar, ea, eb, em, ev, emao, enome, epi, pts):
                f.write(col)
            for n in self.nomes:
                b = n.encode()[:255]
                f.write(bytes((len(b),)) + b)
        return nv, na


def consulta(lat, lon, raio_m):
    """Texto da consulta ao Overpass e o recorte (sul, oeste, norte, leste)."""
    dlat = raio_m / 110540.0
    dlon = raio_m / (111320.0 * math.cos(math.radians(lat)))
    bb = (lat - dlat, lon - dlon, lat + dlat, lon + dlon)
    q = ('[out:json][timeout:120];way["highway"~"^(%s)$"](%.6f,%.6f,%.6f,%.6f);out body geom;'
         % ('|'.join(VIAS), bb[0], bb[1], bb[2], bb[3]))
    return q, bb


def _url(s):
    out = []
    for ch in s.encode():
        c = chr(ch)
        if c.isalpha() and ch < 128 or c.isdigit() or c in '-_.~':
            out.append(c)
        else:
            out.append('%%%02X' % ch)
    return ''.join(out)


def _abrir(host, caminho, corpo=None, timeout=60):
    """POST (ou GET, sem corpo) em HTTPS; devolve o socket ja depois do cabecalho, ou levanta OSError com o motivo."""
    import socket
    try:
        import ssl
    except ImportError:          # pragma: no cover
        import ussl as ssl
    ai = socket.getaddrinfo(host, 443, 0, socket.SOCK_STREAM)[0]
    s = socket.socket(ai[0], socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(ai[-1])
        if hasattr(ssl, 'SSLContext'):
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            try:
                ctx.check_hostname = False           # so no CPython; no MicroPython nao existe
            except AttributeError:
                pass
            ctx.verify_mode = ssl.CERT_NONE          # dados publicos do mapa: sem conferir certificado
            s = ctx.wrap_socket(s, server_hostname=host)
        else:
            s = ssl.wrap_socket(s, server_hostname=host)
        if corpo is None:
            req = 'GET %s HTTP/1.0\r\nHost: %s\r\nUser-Agent: %s\r\nConnection: close\r\n\r\n' % (caminho, host, AGENTE)
            corpo = b''
        else:
            req = ('POST %s HTTP/1.0\r\nHost: %s\r\nUser-Agent: %s\r\nContent-Type: application/x-www-form-urlencoded\r\n'
                   'Content-Length: %d\r\nConnection: close\r\n\r\n' % (caminho, host, AGENTE, len(corpo)))
        if hasattr(s, 'sendall'):
            s.sendall(req.encode() + corpo)
        else:
            s.write(req.encode() + corpo)
        f = s if hasattr(s, 'readline') else s.makefile('rb')
        status = f.readline()
        codigo = int(status.split()[1]) if len(status.split()) > 1 else 0
        while True:
            ln = f.readline()
            if not ln or ln in (b'\r\n', b'\n'):
                break
        if codigo != 200:
            raise OSError('HTTP %d' % codigo)
        return s, f
    except Exception:
        s.close()
        raise


def pegar(host, caminho, maximo=96000, timeout=20):
    """GET em HTTPS; devolve o corpo (bytes, ate `maximo`)."""
    s, f = _abrir(host, caminho, None, timeout)
    try:
        partes, n = [], 0
        while n < maximo:
            b = f.read(min(2048, maximo - n))
            if not b:
                break
            partes.append(b)
            n += len(b)
        return b''.join(partes)
    finally:
        s.close()


def ruas(caminho, q, limite=8, perto=None):
    """Ruas do .map cujo nome contem `q` (sem acento, sem maiuscula): [(nome, lat, lon)].
    O ponto e o meio do maior trecho, ou o ponto da rua mais perto de `perto` (x, y)."""
    q = sem_acento(q).lower().strip()
    if not q:
        return []
    with open(caminho, 'rb') as f:
        d = f.read()
    if d[:8] != b'MIRIMAP1':
        return []
    lat0, lon0, n = struct.unpack_from('<ddH', d, 8)
    pj = Proj(lat0, lon0)
    achou = {}                                   # nome -> (nota, x, y)
    off = 26
    for _ in range(n):
        t, ln, npt, x0, y0, x1, y1 = struct.unpack_from('<BBH4h', d, off)
        off += 12
        nome = d[off:off + ln].decode()
        off += ln
        if nome and q in sem_acento(nome).lower():
            if perto:
                melhor = None
                for i in range(npt):
                    x, y = struct.unpack_from('<hh', d, off + 4 * i)
                    dd = (x - perto[0]) ** 2 + (y - perto[1]) ** 2
                    if melhor is None or dd < melhor[0]:
                        melhor = (dd, x, y)
                nota = -melhor[0]
                x, y = melhor[1], melhor[2]
            else:
                x, y = struct.unpack_from('<hh', d, off + 4 * (npt // 2))
                nota = npt
            if nome not in achou or nota > achou[nome][0]:
                achou[nome] = (nota, x, y)
        off += npt * 4
    out = sorted(achou.items(), key=lambda kv: -kv[1][0])[:limite]
    res = []
    for nome, (nota, x, y) in out:
        la, lo = pj.latlon(x, y)
        res.append((nome, round(la, 6), round(lo, 6)))
    return res


def baixar(pasta, nome, lat, lon, raio_m, aviso=None, parar=None):
    """Baixa e grava <nome>.map e <nome>.gra em `pasta`. Devolve um resumo (dict).
    aviso(texto): progresso. parar(): True cancela. Levanta OSError/ValueError com a causa."""
    raio_m = max(300, min(RAIO_MAX_M, int(raio_m)))
    q, bb = consulta(lat, lon, raio_m)
    corpo = ('data=' + _url(q)).encode()
    con = Construtor(lat, lon, raio_m)
    erros = []
    for host, cam in OVERPASS:
        if parar and parar():
            raise OSError('cancelado')
        if aviso:
            aviso('pedindo ao ' + host)
        try:
            s, f = _abrir(host, cam, corpo)
        except Exception as e:
            erros.append('%s: %s' % (host.split('.')[0], e))
            continue
        lei = Leitor(con.via)
        try:
            n = 0
            while True:
                ln = f.readline()
                if not ln:
                    break
                lei.linha(ln.decode() if isinstance(ln, bytes) else ln)
                n += len(ln)
                if lei.linhas % 4000 == 0:
                    if aviso:
                        aviso('%d KB  %d vias' % (n // 1024, lei.vias))
                    if parar and parar():
                        raise OSError('cancelado')
            lei.fim()
        finally:
            s.close()
        if lei.erro and not lei.vias:
            erros.append('%s: %s' % (host.split('.')[0], lei.erro))
            con = Construtor(lat, lon, raio_m)
            continue
        if not lei.vias and lei.linhas < 20:
            erros.append('%s: resposta vazia' % host.split('.')[0])
            continue
        break
    else:
        raise OSError('; '.join(erros)[:120] or 'sem servidor')
    if not con.n_mapa:
        raise ValueError('nenhuma rua nesta regiao')
    return gravar(con, pasta, nome, aviso, {'centro': [lat, lon], 'raio_m': raio_m, 'bbox': list(bb)})


def gravar(con, pasta, nome, aviso=None, extra=None):
    try:
        os.mkdir(pasta)
    except OSError:
        pass
    if aviso:
        aviso('gravando o mapa')
    tam = con.gravar_mapa(pasta + '/' + nome + '.map')
    if aviso:
        aviso('montando o grafo de rotas')
    nv, na = con.gravar_grafo(pasta + '/' + nome + '.gra')
    info = {'nome': nome, 'vias': con.n_mapa, 'pontos': con.pts_mapa, 'kb': tam // 1024,
            'vertices': nv, 'arestas': na}
    info.update(extra or {})
    try:
        import time
        t = time.localtime()
        info['quando'] = '%04d-%02d-%02d %02d:%02d' % t[:5]
    except Exception:
        pass
    with open(pasta + '/' + nome + '.info.json', 'w') as f:
        json.dump(info, f)
    return info


# ---------------- rotas ----------------
def rumo(ax, ay, bx, by):
    return math.degrees(math.atan2(bx - ax, by - ay)) % 360


def curvas(xs, ys, ruas, min_ang=35, olhar=20):
    """Curva onde o rumo muda mais que min_ang graus, medido `olhar` metros antes e depois do ponto."""
    n = len(xs)
    if n < 3:
        return []
    acum = [0.0]
    for i in range(1, n):
        acum.append(acum[-1] + math.sqrt((xs[i] - xs[i - 1]) ** 2 + (ys[i] - ys[i - 1]) ** 2))

    def ponto_em(s):
        s = max(0.0, min(acum[-1], s))
        lo, hi = 1, n - 1
        while lo < hi:                       # primeiro j com acum[j] >= s
            mid = (lo + hi) // 2
            if acum[mid] < s:
                lo = mid + 1
            else:
                hi = mid
        j = lo
        seg = acum[j] - acum[j - 1] or 1e-9
        f = (s - acum[j - 1]) / seg
        return xs[j - 1] + (xs[j] - xs[j - 1]) * f, ys[j - 1] + (ys[j] - ys[j - 1]) * f

    out = []
    for i in range(1, n - 1):
        s = acum[i]
        ax, ay = ponto_em(s - olhar)
        bx, by = ponto_em(s + olhar)
        r1 = rumo(ax, ay, xs[i], ys[i])
        r2 = rumo(xs[i], ys[i], bx, by)
        d = (r2 - r1 + 540) % 360 - 180          # + direita, - esquerda
        if abs(d) >= min_ang:
            if out and s - acum[out[-1]['i']] < olhar * 1.5:
                if abs(d) > abs(out[-1]['ang']):
                    out[-1]['i'], out[-1]['ang'] = i, int(round(d))
            else:
                out.append({'i': i, 'ang': int(round(d))})
    for c in out:
        a = abs(c['ang'])
        lado = 'direita' if c['ang'] > 0 else 'esquerda'
        c['dir'] = 'retorno' if a > 150 else ('leve ' + lado if a < 55 else lado)
        c['rua'] = ruas[min(c['i'] + 1, n - 1)] if ruas else ''
        c['km'] = round(acum[c['i']] / 1000, 2)
    return out


try:
    import micropython
    _native = micropython.native              # codigo de maquina no ESP32: os lacos da rota ficam ~5x mais rapidos
except (ImportError, AttributeError):
    def _native(f):
        return f


@_native
def _perto(vxy, ini, nv, x, y):
    melhor, mv = 1e18, -1
    for v in range(nv):
        if ini[v + 1] == ini[v]:
            continue
        dx = vxy[2 * v] - x
        dy = vxy[2 * v + 1] - y
        d = dx * dx + dy * dy
        if d < melhor:
            melhor, mv = d, v
    return mv, melhor


@_native
def _astar(vxy, ini, viz, ar, em, ev, fator, fmin, a, b, dist, ant):
    """A*: dist e ant sao arrays do tamanho do grafo (reaproveitados). Devolve True se chegou."""
    bx, by = vxy[2 * b], vxy[2 * b + 1]
    dist[a] = 0.0
    tocados = [a]
    fila = [(0.0, a)]
    achou = False
    while fila:
        f, v = heapq.heappop(fila)
        if v == b:
            achou = True
            break
        c = dist[v]
        dx = vxy[2 * v] - bx
        dy = vxy[2 * v + 1] - by
        if f > c + math.sqrt(dx * dx + dy * dy) * fmin + 0.01:
            continue                                   # entrada velha da fila
        for j in range(ini[v], ini[v + 1]):
            w = viz[j]
            e = ar[j] >> 1
            nc = c + em[e] * fator[ev[e]]
            if nc < dist[w]:
                if dist[w] > 1e17:
                    tocados.append(w)
                dist[w] = nc
                ant[w] = j
                dx = vxy[2 * w] - bx
                dy = vxy[2 * w + 1] - by
                heapq.heappush(fila, (nc + math.sqrt(dx * dx + dy * dy) * fmin, w))
    return achou, tocados


class Grafo:
    def __init__(self, caminho):
        with open(caminho, 'rb') as f:
            d = bytearray(f.read())
        if d[:8] != b'MIRIGRA2':
            raise ValueError('grafo de formato antigo: baixe o mapa de novo')
        lat0, lon0, nv, na, nadj, npts, nn = struct.unpack_from('<ddIIIIH', d, 8)
        self.proj = Proj(lat0, lon0)
        off = [42]

        def col(tipo, n, tam):
            a = array(tipo, d[off[0]:off[0] + n * tam])
            off[0] += n * tam
            return a
        self.vxy = col('h', 2 * nv, 2)
        self.ini = col('I', nv + 1, 4)
        self.viz = col('I', nadj, 4)
        self.ar = col('I', nadj, 4)
        self.ea = col('I', na, 4)
        self.eb = col('I', na, 4)
        self.em = col('H', na, 2)
        self.ev = d[off[0]:off[0] + na]; off[0] += na
        self.emao = d[off[0]:off[0] + na]; off[0] += na
        self.enome = col('H', na, 2)
        self.epi = col('I', na + 1, 4)
        self.pts = col('h', 2 * npts, 2)
        o = off[0]
        self.nomes = []
        for _ in range(nn):
            ln = d[o]
            self.nomes.append(bytes(d[o + 1:o + 1 + ln]).decode())
            o += 1 + ln
        del d
        self.nv, self.na = nv, na
        self.dist = array('f', [1e18] * nv)          # reaproveitados a cada rota: so os tocados voltam a 1e18
        self.ant = array('i', [-1] * nv)

    def perto(self, x, y):
        """Vertice com saida mais perto de (x, y) e a distancia em metros."""
        v, d2 = _perto(self.vxy, self.ini, self.nv, x, y)
        return v, math.sqrt(d2)

    def _meio(self, e):
        out = []
        for i in range(self.epi[e], self.epi[e + 1]):
            out.append((self.pts[2 * i], self.pts[2 * i + 1]))
        return out

    def dijkstra(self, a, b, perfil='bike'):
        """Melhor caminho de a ate b (A* com a distancia em linha reta). Lista de aresta*2 + sentido, ou None."""
        custo_via = PERFIS.get(perfil, PERFIS['bike'])
        fator = array('f', [custo_via.get(v, 1.0) for v in VIAS])
        fmin = min(fator)
        if a == b:
            return []
        achou, tocados = _astar(self.vxy, self.ini, self.viz, self.ar, self.em, self.ev, fator, fmin,
                                a, b, self.dist, self.ant)
        cam = []
        if achou:
            v = b
            while v != a:
                j = self.ant[v]
                x = self.ar[j]
                cam.append(x)
                e = x >> 1
                v = self.eb[e] if x & 1 else self.ea[e]
            cam.reverse()
        for v in tocados:                                  # deixa os arrays prontos para a proxima
            self.dist[v] = 1e18
            self.ant[v] = -1
        return cam if achou else None

    def rota(self, pontos, perfil='bike', mapa=''):
        """pontos: [(lat, lon), ...] (partida, paradas, chegada). Devolve o dict da rota ou levanta ValueError."""
        if len(pontos) < 2:
            raise ValueError('precisa de partida e chegada')
        vs = []
        for la, lo in pontos:
            x, y = self.proj.xy(la, lo)
            v, d = self.perto(x, y)
            if v < 0:
                raise ValueError('mapa sem ruas')
            if d > 500:
                raise ValueError('ponto a %d m da rua mais perto (fora do mapa?)' % d)
            vs.append(v)
        p = self.vxy
        xs, ys, ruas = [p[2 * vs[0]]], [p[2 * vs[0] + 1]], []
        nome0 = ''
        for i in range(len(vs) - 1):
            cam = self.dijkstra(vs[i], vs[i + 1], perfil)
            if cam is None:
                raise ValueError('sem caminho de bicicleta entre o ponto %d e o %d' % (i + 1, i + 2))
            for x in cam:
                e, sentido = x >> 1, x & 1
                meio = self._meio(e)
                fim = self.eb[e]
                if sentido:
                    meio.reverse()
                    fim = self.ea[e]
                nome = self.nomes[self.enome[e]]
                for px, py in meio + [(p[2 * fim], p[2 * fim + 1])]:
                    if px == xs[-1] and py == ys[-1]:
                        continue
                    xs.append(px); ys.append(py); ruas.append(nome)
                if not nome0:
                    nome0 = nome
        ruas.insert(0, ruas[0] if ruas else nome0)
        total = 0.0
        for i in range(1, len(xs)):
            total += math.sqrt((xs[i] - xs[i - 1]) ** 2 + (ys[i] - ys[i - 1]) ** 2)
        pts = []
        for i in range(len(xs)):
            la, lo = self.proj.latlon(xs[i], ys[i])
            pts.append([round(la, 6), round(lo, 6)])
        return {'mapa': mapa, 'perfil': perfil, 'metros': int(total + 0.5),
                'paradas': [[round(a, 6), round(b, 6)] for a, b in pontos],
                'pontos': pts, 'ruas': ruas, 'curvas': curvas(xs, ys, ruas)}


# ---------------- desempenho numa rota (cronometro por trechos) ----------------
def trechos(total_m):
    """(n, comprimento): trechos iguais de ~250 m (~500 m em rotas acima de 3 km)."""
    alvo = 250 if total_m <= 3000 else 500
    n = max(1, int(total_m / alvo + 0.5))
    return n, total_m / n


class Cronometro:
    """Tempo de passagem por cada limite de trecho. s = metros ao longo da rota; t = segundos de passeio."""
    FIM_M = 15                       # chegar a 15 m do fim ja conta como chegada

    def __init__(self, total_m):
        self.total = total_m
        self.n, self.L = trechos(total_m)
        self.cruz = [None] * (self.n + 1)
        self.vmax = [0.0] * self.n
        self.s_ant = self.t_ant = None

    def passo(self, s, t, fora=0, kmh=0.0):
        """Devolve o indice do trecho que acabou de fechar, ou None."""
        if fora > 50:                                   # fora da rota: nao conta
            self.s_ant = None
            return None
        if self.s_ant is None:
            if self.cruz[0] is None and s < self.L * 0.5:
                self.cruz[0] = t                        # largada
            self.s_ant, self.t_ant = s, t
            return None
        fechou = None
        if self.s_ant < s < self.s_ant + 300:           # andando para a frente, sem pulo
            k = int(self.s_ant // self.L) + 1
            while k <= self.n:
                b = self.total - self.FIM_M if k == self.n else k * self.L
                if b > s:
                    break
                if self.cruz[k] is None and self.cruz[k - 1] is not None:
                    f = (b - self.s_ant) / (s - self.s_ant)
                    self.cruz[k] = self.t_ant + (t - self.t_ant) * max(0.0, min(1.0, f))
                    fechou = k - 1
                k += 1
        i = min(self.n - 1, int(s // self.L))
        if kmh > self.vmax[i]:
            self.vmax[i] = kmh
        self.s_ant, self.t_ant = s, t
        return fechou

    def tempo(self, i):
        a, b = self.cruz[i], self.cruz[i + 1]
        return None if a is None or b is None else b - a

    def resultado(self, ruas=None):
        """Dict guardado no resumo do passeio ('desempenho')."""
        ts, vs = [], []
        for i in range(self.n):
            t = self.tempo(i)
            ts.append(None if t is None else round(t, 1))
            vs.append(None if not t else round(self.L / t * 3.6, 1))
        ok = [i for i in range(self.n) if vs[i] is not None]
        r = {'n': self.n, 'L': round(self.L, 1), 'total': int(self.total), 't': ts, 'kmh': vs,
             'vmax': [round(v, 1) for v in self.vmax], 'ruas': ruas or [],
             'completo': len(ok) == self.n, 'feitos': len(ok)}
        if ok:
            r['rapido'] = max(ok, key=lambda i: vs[i])
            r['lento'] = min(ok, key=lambda i: vs[i])
        if r['completo']:
            r['tempo_s'] = round(self.cruz[self.n] - self.cruz[0], 1)
            r['media'] = round(self.total / r['tempo_s'] * 3.6, 1) if r['tempo_s'] else 0
        return r


class Trilho:
    """A rota (dict com 'pontos') em metros, para saber onde um ponto cai nela."""
    def __init__(self, rota):
        p = rota['pontos']
        self.proj = Proj(p[0][0], p[0][1])
        self.x, self.y, self.s = [], [], []
        acc = 0.0
        for la, lo in p:
            x, y = self.proj.xy(la, lo)
            if self.x:
                acc += math.sqrt((x - self.x[-1]) ** 2 + (y - self.y[-1]) ** 2)
            self.x.append(x); self.y.append(y); self.s.append(acc)
        self.total = acc
        self.ruas = rota.get('ruas') or []
        self.k = 0

    def localizar(self, lat, lon):
        """(metros ao longo da rota, metros fora dela); procura perto da ultima posicao e, perdido, na rota toda."""
        x, y = self.proj.xy(lat, lon)
        n = len(self.x) - 1

        def busca(a, b):
            m = (1e18, 0, 0.0)
            for k in range(a, b):
                ax, ay = self.x[k], self.y[k]
                dx, dy = self.x[k + 1] - ax, self.y[k + 1] - ay
                L = dx * dx + dy * dy
                f = 0.0 if L == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / L))
                d = (ax + dx * f - x) ** 2 + (ay + dy * f - y) ** 2
                if d < m[0]:
                    m = (d, k, f)
            return m

        d, k, f = busca(max(0, self.k - 3), min(n, self.k + 30))
        if d > 60 * 60:
            d, k, f = busca(0, n)
        self.k = k
        return self.s[k] + (self.s[k + 1] - self.s[k]) * f, math.sqrt(d)

    def rua_de_cada(self, n, L):
        """Nome da rua no meio de cada trecho."""
        out = []
        k = 0
        for i in range(n):
            meio = (i + 0.5) * L
            while k < len(self.s) - 1 and self.s[k + 1] < meio:
                k += 1
            out.append(rua_perto(self.ruas, k + 1))
        return out


def rua_perto(ruas, k):
    """Nome da rua no ponto k da rota; sem nome ali, o mais proximo antes ou depois."""
    n = len(ruas)
    for d in range(n):
        for j in (k - d, k + d):
            if 0 <= j < n and ruas[j]:
                return ruas[j]
    return ''


def _seg(hora):
    h, m, s = hora.split(':')
    return int(h) * 3600 + int(m) * 60 + int(s)


def desempenho_csv(rota, linhas):
    """Desempenho de um passeio ja gravado (linhas do CSV hora,lat,lon,kmh,alt) numa rota."""
    tr = Trilho(rota)
    cr = Cronometro(tr.total)
    t0 = ant = None
    dia = 0
    for ln in linhas:
        c = ln.strip().split(',')
        if len(c) < 4 or c[0] == 'hora':
            continue
        try:
            t = _seg(c[0])
            la, lo, v = float(c[1]), float(c[2]), float(c[3])
        except (ValueError, IndexError):
            continue
        if ant is not None and t + dia < ant - 43200:
            dia += 86400                                 # passou da meia-noite
        t += dia
        ant = t
        if t0 is None:
            t0 = t
        s, fora = tr.localizar(la, lo)
        cr.passo(s, t - t0, fora, v)
    return cr.resultado(tr.rua_de_cada(cr.n, cr.L))


def historico(pasta_passeios, rota_nome, rota=None, gravar=True):
    """Execucoes de uma rota: [{'arquivo', 'inicio', 'metros', 'media', 'max', 'desempenho'}], da mais nova
    para a mais velha. Passeios antigos sem 'desempenho' sao calculados pelo CSV (e guardados) se a rota vier."""
    out = []
    try:
        nomes = sorted(os.listdir(pasta_passeios), reverse=True)
    except OSError:
        return out
    for f in nomes:
        if not f.endswith('.json'):
            continue
        cam = pasta_passeios + '/' + f
        try:
            with open(cam) as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        if d.get('rota') != rota_nome:
            continue
        dp = d.get('desempenho')
        if dp is None and rota:
            try:
                with open(cam[:-5] + '.csv') as fh:
                    dp = desempenho_csv(rota, fh)
                if dp.get('feitos'):
                    d['desempenho'] = dp
                    if gravar:
                        with open(cam, 'w') as fh:
                            json.dump(d, fh)
            except (OSError, ValueError, ZeroDivisionError):
                dp = None
        if dp and dp.get('feitos'):
            out.append({'arquivo': f[:-5], 'inicio': d.get('inicio', ''), 'metros': d.get('metros', 0),
                        'media': d.get('media', 0), 'max': d.get('max', 0), 'desempenho': dp})
    return out


def melhores(hist, n):
    """Melhor tempo de cada trecho e o melhor tempo total, entre as execucoes com o mesmo numero de trechos."""
    best = [None] * n
    total = None
    for h in hist:
        dp = h['desempenho']
        if dp.get('n') != n:
            continue
        for i, t in enumerate(dp.get('t') or []):
            if t and (best[i] is None or t < best[i]):
                best[i] = t
        if dp.get('completo') and (total is None or dp['tempo_s'] < total):
            total = dp['tempo_s']
    return best, total


# ---------------- arquivos ----------------
def lista(pasta):
    """(mapas, rotas): mapas = [info], rotas = [{'arquivo', 'nome', 'mapa', 'metros', 'curvas'}]."""
    try:
        nomes = sorted(os.listdir(pasta))
    except OSError:
        return [], []
    mapas, rotas = [], []
    for f in nomes:
        if f.endswith('.map'):
            n = f[:-4]
            info = {'nome': n}
            try:
                with open(pasta + '/' + n + '.info.json') as fh:
                    info.update(json.load(fh))
            except (OSError, ValueError):
                pass
            info['nome'] = n
            info['tem_grafo'] = (n + '.gra') in nomes
            try:
                info['bytes'] = os.stat(pasta + '/' + f)[6]
            except OSError:
                info['bytes'] = 0
            mapas.append(info)
        elif f.endswith('_rota.json'):
            r = {'arquivo': f, 'nome': f[:-10], 'mapa': '', 'metros': 0, 'curvas': 0}
            try:
                with open(pasta + '/' + f) as fh:
                    d = json.load(fh)
                r['mapa'] = d.get('mapa') or f[:-10]
                r['metros'] = d.get('metros', 0)
                r['curvas'] = len(d.get('curvas', []))
                r['perfil'] = d.get('perfil', '')
                r['sobe'] = d.get('sobe')
            except (OSError, ValueError):
                pass
            rotas.append(r)
    return mapas, rotas


def nome_valido(n):
    return bool(n) and len(n) <= 24 and all(c.isalpha() and ord(c) < 128 or c.isdigit() or c in '-_' for c in n)
