# onibus_dados.py — dados das linhas de onibus do DF: download, arquivos no cartao e consultas
#
# Fonte: GeoServer da Semob-DF (dados abertos, o mesmo do DF no Ponto), servico WFS em JSON:
#   percuso das linhas   tracado de cada linha (ida, volta ou circular), numero, nome e tarifa
#   Horarios das Linhas  partidas, dias da semana e tempo de percurso
#   ponto_parada_v2025   paradas (lat/lon e endereco)
#   ultima_posicao       posicao de cada onibus agora (so com internet)
# O Mirim baixa tudo em pedacos pequenos (cabe na memoria) e grava em /sd/onibus/:
#   linhas.json    [[numero, nome, tarifa, faixa, [[sentido, inicio, pontos, km, x0, y0, x1, y1], ...]], ...]
#   tracados.bin   'MIRIBUS1' + <ddf> (lat0, lon0, metros por unidade) + pontos int16 x, y de todas as linhas
#   paradas.bin    'MIRIPAR1' + <ddfI> + int16 x, y de cada parada;  paradas.json [[codigo, endereco], ...]
#   horarios.json  {numero: {sentido: [[dias, tempo_min, [minutos do dia...]], ...]}}   dias: 7 bits, seg = 1
#   info.json      quando baixou e quantos itens
# Funciona igual no computador (CPython), para testar.

import json, os, math, struct, time
from array import array
import storage, mapas

HOST = 'geoserver.semob.df.gov.br'
WFS = '/geoserver/semob/ows?service=WFS&version=2.0.0&request=GetFeature&outputFormat=application/json'
CAMADA_LINHAS = 'semob:percuso das linhas'
CAMADA_HORARIOS = 'semob:Horários das Linhas'
CAMADA_PARADAS = 'semob:ponto_parada_v2025'
CAMADA_POSICAO = 'semob:ultima_posicao'
CIDADE = 'Distrito Federal'
LAT0, LON0 = -15.78, -47.85             # meio do DF (e entorno)
UNID = 3.0                              # metros por unidade no int16: +-98 km
SENTIDOS = {'IDA': 'I', 'VOLTA': 'V', 'CIRCULAR': 'C'}
NOME_SENTIDO = {'I': 'ida', 'V': 'volta', 'C': 'circular'}
DIAS = ('seg', 'ter', 'qua', 'qui', 'sex', 'sab', 'dom')

# centro das regioes do DF e entorno (OpenStreetMap), para buscar por bairro sem internet
REGIOES = (
    ('Plano Piloto', -15.7938, -47.8834), ('Rodoviaria do Plano Piloto', -15.7938, -47.8834),
    ('Asa Norte', -15.7628, -47.884), ('Asa Sul', -15.815, -47.905), ('Lago Sul', -15.8392, -47.8755),
    ('Lago Norte', -15.7342, -47.8642), ('Cruzeiro', -15.7908, -47.9374), ('Sudoeste', -15.8002, -47.9244),
    ('Octogonal', -15.8108, -47.9441), ('Noroeste', -15.7506, -47.9126), ('Taguatinga', -15.8335, -48.0566),
    ('Taguatinga Norte', -15.8031, -48.0676), ('Taguatinga Sul', -15.8518, -48.0419), ('Ceilandia', -15.8173, -48.1046),
    ('Samambaia', -15.877, -48.0881), ('Recanto das Emas', -15.9025, -48.0608), ('Riacho Fundo', -15.8833, -48.0175),
    ('Riacho Fundo II', -15.9071, -48.0488), ('Gama', -16.0171, -48.0653), ('Santa Maria', -16.0171, -48.0131),
    ('Nucleo Bandeirante', -15.8712, -47.968), ('Candangolandia', -15.8537, -47.9494), ('Park Way', -15.9027, -47.9633),
    ('Guara', -15.8236, -47.9768), ('Aguas Claras', -15.842, -48.0281), ('Vicente Pires', -15.8136, -48.0156),
    ('Estrutural', -15.7789, -47.9961), ('SIA', -15.8062, -47.9592), ('Sobradinho', -15.6501, -47.7848),
    ('Sobradinho II', -15.6437, -47.826), ('Planaltina', -15.6182, -47.6556), ('Paranoa', -15.7754, -47.7798),
    ('Itapoa', -15.7485, -47.7697), ('Sao Sebastiao', -15.9034, -47.7718), ('Jardim Botanico', -15.8639, -47.7885),
    ('Brazlandia', -15.6809, -48.1943), ('Varjao', -15.7108, -47.8763), ('Fercal', -15.6002, -47.8716),
    ('Arniqueira', -15.859, -48.0122), ('Sol Nascente', -15.8437, -48.1348), ('Por do Sol', -15.8569, -48.1198),
    ('Vila Planalto', -15.7927, -47.8503), ('Setor Comercial Sul', -15.7971, -47.8895),
    ('Esplanada dos Ministerios', -15.7966, -47.8706), ('UnB', -15.7631, -47.8706),
    ('Aeroporto', -15.8697, -47.9208), ('Valparaiso de Goias', -16.0686, -47.9765),
    ('Aguas Lindas de Goias', -15.7392, -48.2793), ('Novo Gama', -16.055, -48.0359),
    ('Cidade Ocidental', -16.1001, -47.9445), ('Luziania', -16.2535, -47.95), ('Formosa', -15.5492, -47.3301),
    ('Planaltina de Goias', -15.4295, -47.6063), ('Santo Antonio do Descoberto', -16.0713, -48.2379),
)

KX = 111320.0 * math.cos(math.radians(LAT0))
KY = 110540.0


def xy(lat, lon):
    """lat/lon -> metros a partir do meio do DF."""
    return (lon - LON0) * KX, (lat - LAT0) * KY


def latlon(x, y):
    return LAT0 + y / KY, LON0 + x / KX


def pasta():
    return storage.MOUNT + '/onibus'


def _q(s):
    return mapas._url(s)


def _url(camada, extra=''):
    return WFS + '&typeNames=' + _q(camada) + extra


LOG = [None]


def _log(t):
    """Linha no /sd/onibus/baixar.log (com a memoria livre), para achar onde o download parou."""
    try:
        import gc
        livre = gc.mem_free()
    except (ImportError, AttributeError):
        livre = -1
    try:
        with open(pasta() + '/baixar.log', 'a') as f:
            f.write('%d %s livre=%d\n' % (time.time(), t, livre))
    except OSError:
        pass


def _corpo(caminho, maximo):
    """GET na Semob lendo o corpo direto num buffer do tamanho certo (Content-Length): sem copias na memoria."""
    import socket
    try:
        import ssl
    except ImportError:          # pragma: no cover
        import ussl as ssl
    ai = socket.getaddrinfo(HOST, 443, 0, socket.SOCK_STREAM)[0]
    s = socket.socket(ai[0], socket.SOCK_STREAM)
    s.settimeout(60)
    try:
        s.connect(ai[-1])
        if hasattr(ssl, 'SSLContext'):
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            try:
                ctx.check_hostname = False
            except AttributeError:
                pass
            ctx.verify_mode = ssl.CERT_NONE
            s = ctx.wrap_socket(s, server_hostname=HOST)
        else:
            s = ssl.wrap_socket(s, server_hostname=HOST)
        req = 'GET %s HTTP/1.0\r\nHost: %s\r\nUser-Agent: %s\r\nConnection: close\r\n\r\n' % (caminho, HOST, mapas.AGENTE)
        (s.sendall if hasattr(s, 'sendall') else s.write)(req.encode())
        f = s if hasattr(s, 'readline') else s.makefile('rb')
        st = f.readline().split()
        codigo = int(st[1]) if len(st) > 1 else 0
        tam = None
        while True:
            ln = f.readline()
            if not ln or ln in (b'\r\n', b'\n'):
                break
            if ln[:15].lower() == b'content-length:':
                tam = int(ln[15:].strip())
        if codigo != 200:
            raise OSError('HTTP %d' % codigo)
        if tam is None:                              # sem tamanho: le em pedacos (como o mapas.pegar)
            partes, n = [], 0
            while n < maximo:
                b = f.read(4096)
                if not b:
                    break
                partes.append(b)
                n += len(b)
            return b''.join(partes)
        if tam > maximo:
            raise OSError('pagina grande demais (%d KB)' % (tam // 1024))
        buf = bytearray(tam)
        mv = memoryview(buf)
        n = 0
        while n < tam:
            k = f.readinto(mv[n:]) if hasattr(f, 'readinto') else None
            if k is None:
                b = f.read(min(4096, tam - n))
                k = len(b)
                mv[n:n + k] = b
            if not k:
                break
            n += k
        if n < tam:
            raise OSError('resposta cortada (%d de %d)' % (n, tam))
        return buf
    finally:
        s.close()


def _pedir(camada, extra, maximo=700000, tentativas=3):
    """Uma pagina do WFS: lista de features."""
    import gc
    erro = None
    for _ in range(tentativas):
        gc.collect()
        try:
            corpo = _corpo(_url(camada, extra), maximo)
            d = json.loads(corpo)
            corpo = None
            return d.get('features') or [], d.get('numberMatched')
        except (OSError, ValueError) as e:
            erro = e
            _log('erro %s %s' % (camada, e))
            time.sleep(1)
        except MemoryError:
            corpo = d = None
            gc.collect()
            _log('sem memoria %s %s' % (camada, extra[-40:]))
            raise
    raise OSError('Semob: %s' % erro)


def _i16(v):
    v = int(round(v / UNID))
    return -32768 if v < -32768 else (32767 if v > 32767 else v)


def simplificar(pts, perto=8.0, longe=80.0):
    """Tira pontos quase em linha reta (O(n)): fica um ponto se ele desvia mais de `perto` metros da reta
    entre o ultimo que ficou e o seguinte, ou se ja andou `longe` metros. pts = [(x, y)] em metros."""
    n = len(pts)
    if n < 3:
        return pts
    out = [pts[0]]
    ax, ay = pts[0]
    for i in range(1, n - 1):
        x, y = pts[i]
        bx, by = pts[i + 1]
        dx, dy = bx - ax, by - ay
        L = dx * dx + dy * dy
        if L > 0:
            d = abs((x - ax) * dy - (y - ay) * dx) / math.sqrt(L)
        else:
            d = math.sqrt((x - ax) ** 2 + (y - ay) ** 2)
        if d > perto or (x - ax) ** 2 + (y - ay) ** 2 > longe * longe:
            out.append((x, y))
            ax, ay = x, y
    out.append(pts[-1])
    return out


# ---------------- download ----------------
def baixar(aviso=None, por_pagina=4):
    """Baixa linhas, tracados, paradas e horarios. aviso(texto, fracao) mostra o progresso.
    Grava em arquivos .tmp e so troca os antigos no fim (se cair a rede, os dados velhos ficam)."""
    av = aviso or (lambda t, f=None: None)
    p = pasta()
    try:
        os.mkdir(p)
    except OSError:
        pass
    t0 = time.time()
    try:
        os.remove(p + '/baixar.log')
    except OSError:
        pass
    _log('inicio')
    # 1) linhas e tracados
    linhas = {}                                     # numero -> [numero, nome, tarifa, faixa, [sentidos]]
    inicio = 0
    total = None
    feitos = 0
    with open(p + '/tracados.tmp', 'wb') as ft:
        ft.write(b'MIRIBUS1' + struct.pack('<ddf', LAT0, LON0, UNID))
        while True:
            fs, total = _pedir(CAMADA_LINHAS, '&srsName=EPSG:4326&sortBy=id_linha&count=%d&startIndex=%d'
                               '&propertyName=cd_linha,lin_sentido,tx_linha,fx_tarifaria,vl_tarifa,lin_extensao,situacao,geo_linhas_lin_31983'
                               % (por_pagina, feitos))
            if not fs:
                break
            for f in fs:
                pr = f.get('properties') or {}
                g = f.get('geometry') or {}
                cs = g.get('coordinates') or []
                if g.get('type') == 'MultiLineString':
                    cs = [c for parte in cs for c in parte]
                if pr.get('situacao') not in (None, 'ATIVA') or len(cs) < 2 or not pr.get('cd_linha'):
                    continue
                pts = simplificar([xy(c[1], c[0]) for c in cs])
                a = array('h')
                for x, y in pts:
                    a.append(_i16(x))
                    a.append(_i16(y))
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                ft.write(bytes(a))
                cd = pr['cd_linha'].strip()
                ln = linhas.get(cd)
                if ln is None:
                    ln = linhas[cd] = [cd, (pr.get('tx_linha') or '').strip(), pr.get('vl_tarifa') or 0,
                                       (pr.get('fx_tarifaria') or '').strip(), []]
                ln[4].append([SENTIDOS.get((pr.get('lin_sentido') or '').upper(), 'C'), inicio, len(pts),
                              round(float(pr.get('lin_extensao') or 0), 2), _i16(min(xs)), _i16(min(ys)), _i16(max(xs)), _i16(max(ys))])
                inicio += len(pts)
            feitos += len(fs)
            fs = f = g = cs = pts = a = None
            if feitos % 100 < por_pagina:
                _log('linhas %d' % feitos)
            av('linhas %d de %s' % (feitos, total or '?'), 0.6 * feitos / (total or 1500))
            if total and feitos >= total:
                break
    # 2) paradas
    _log('paradas')
    par = array('h')
    info_par = []
    feitos = 0
    while True:
        fs, tot_p = _pedir(CAMADA_PARADAS, '&sortBy=cod_parada_v2025&count=800&startIndex=%d'
                           '&propertyName=cod_parada_v2025,latitude,longitude,endereco,parada_ativa' % feitos)
        if not fs:
            break
        for f in fs:
            pr = f.get('properties') or {}
            if pr.get('parada_ativa') is False or pr.get('latitude') is None:
                continue
            x, y = xy(float(pr['latitude']), float(pr['longitude']))
            par.append(_i16(x))
            par.append(_i16(y))
            info_par.append([pr.get('cod_parada_v2025'), (pr.get('endereco') or '').strip()])
        feitos += len(fs)
        av('paradas %d de %s' % (feitos, tot_p or '?'), 0.6 + 0.1 * feitos / (tot_p or 7000))
        if tot_p and feitos >= tot_p:
            break
    with open(p + '/paradas.tmp', 'wb') as f:
        f.write(b'MIRIPAR1' + struct.pack('<ddfI', LAT0, LON0, UNID, len(info_par)))
        f.write(bytes(par))
    with open(p + '/paradas_info.tmp', 'w') as f:
        json.dump(info_par, f)
    par = info_par = None
    # 3) horarios
    _log('horarios')
    hor = {}
    feitos = 0
    hoje = '%04d-%02d-%02d' % agora()[:3]
    while True:
        fs, tot_h = _pedir(CAMADA_HORARIOS, '&sortBy=id_linha&count=1000&startIndex=%d'
                           '&propertyName=cd_linha,sentido,hr_prevista,dias_semana,tempo_percurso,dt_final_vigencia' % feitos)
        if not fs:
            break
        for f in fs:
            pr = f.get('properties') or {}
            fim = pr.get('dt_final_vigencia')
            if fim and fim[:10] < hoje:
                continue
            cd = (pr.get('cd_linha') or '').strip()
            h = (pr.get('hr_prevista') or '').strip()
            ds = pr.get('dias_semana') or ''
            if not cd or len(h) < 4 or ':' not in h:
                continue
            hh, mm = h.split(':')[:2]
            m = int(hh) * 60 + int(mm)
            dias = 0
            for i, ch in enumerate(ds[:7]):
                if ch == 'S':
                    dias |= 1 << i
            sen = (pr.get('sentido') or 'C').strip()[:1] or 'C'
            grupos = hor.setdefault(cd, {}).setdefault(sen, {})
            g = grupos.get(dias)
            if g is None:
                g = grupos[dias] = [dias, int(pr.get('tempo_percurso') or 0), []]
            g[2].append(m)
        feitos += len(fs)
        fs = None
        _log('horarios %d' % feitos)
        av('horarios %d de %s' % (feitos, tot_h or '?'), 0.7 + 0.28 * feitos / (tot_h or 45000))
        if tot_h and feitos >= tot_h:
            break
    for cd in hor:
        for sen in hor[cd]:
            gs = list(hor[cd][sen].values())
            for g in gs:
                g[2] = sorted(set(g[2]))
            hor[cd][sen] = gs
    with open(p + '/horarios.tmp', 'w') as f:
        json.dump(hor, f)
    n_hor = sum(len(g[2]) for v in hor.values() for gs in v.values() for g in gs)
    hor = None
    lista = sorted(linhas.values(), key=lambda l: _ordem(l[0]))
    with open(p + '/linhas.tmp', 'w') as f:
        json.dump(lista, f)
    try:
        os.remove(p + '/busca.json')               # recalculado na primeira busca
    except OSError:
        pass
    # troca os arquivos de uma vez
    for a, b in (('tracados.tmp', 'tracados.bin'), ('paradas.tmp', 'paradas.bin'), ('paradas_info.tmp', 'paradas.json'),
                 ('horarios.tmp', 'horarios.json'), ('linhas.tmp', 'linhas.json')):
        try:
            os.remove(p + '/' + b)
        except OSError:
            pass
        os.rename(p + '/' + a, p + '/' + b)
    try:
        indexar(p, lista, lambda t, f=None: av(t, 0.98 + 0.02 * (f or 0)))
    except Exception as e:                          # sem o indice o "perto" funciona, so mais devagar
        _log('indice: %s' % e)
    info = {'cidade': CIDADE, 'quando': '%04d-%02d-%02d %02d:%02d' % agora()[:5], 'linhas': len(lista),
            'itinerarios': sum(len(l[4]) for l in lista), 'paradas': len(_ler_json(p + '/paradas.json') or []),
            'horarios': n_hor, 'segundos': int(time.time() - t0), 'fonte': 'Semob-DF (dados abertos)'}
    with open(p + '/info.json', 'w') as f:
        json.dump(info, f)
    av('pronto', 1.0)
    return info


def _ordem(cd):
    """Ordem natural do numero da linha: 0.111 < 0.112 < 102.1 < 110.2."""
    out = []
    for parte in cd.replace('-', '.').split('.'):
        try:
            out.append((0, int(parte), ''))
        except ValueError:
            out.append((1, 0, parte))
    return out


def agora():
    """Hora local: o relogio do Mirim fica em UTC e o fuso vem do app Tempo (tarefas.agora)."""
    try:
        import tarefas
        return tarefas.agora()
    except Exception:
        return time.localtime()


def _ler_json(c):
    try:
        with open(c, 'rb') as f:
            return json.loads(f.read())                # binario de uma vez: json.load(f) le de 1 em 1 byte
    except (OSError, ValueError):
        return None


GI = 150                                            # celula do indice "perto": 150 unidades = 450 m


def _cel(x, y):
    return (x // GI) * 4096 + y // GI


def indexar(p=None, linhas=None, aviso=None):
    """Cria o perto.bin: para cada celula de 450 m, os trechos de itinerario que passam nela, com os pontos,
    para o "perto de mim" ler so as celulas em volta (uma leitura por celula, sem varrer 190 mil trechos).
    Le o tracados.bin em ordem. Se faltar memoria, refaz em faixas do mapa (mais lento, menos memoria).
    Formato: 'MIRIPER2' <II> (itinerarios, celulas) <I> (inicio da tabela) | blocos int16 | tabela <ii> (celula, deslocamento)."""
    import gc
    p = p or pasta()
    linhas = linhas or _ler_json(p + '/linhas.json')
    its = [it for l in linhas for it in l[4]]
    for faixas in (1, 4, 12):
        gc.collect()
        try:
            _indexar(p, its, faixas, aviso)
            break
        except MemoryError:
            gc.collect()
            _log('indice sem memoria com %d faixa(s)' % faixas)
    else:
        raise MemoryError('indice perto')
    try:
        os.remove(p + '/perto.bin')
    except OSError:
        pass
    os.rename(p + '/perto.tmp', p + '/perto.bin')


def _indexar(p, its, faixas, aviso):
    import gc
    xmin = min(it[4] for it in its) // GI
    xmax = max(it[6] for it in its) // GI
    passo = (xmax - xmin) // faixas + 1
    tab = array('i')
    off = 0
    with open(p + '/perto.tmp', 'wb') as out, open(p + '/tracados.bin', 'rb') as f:
        out.write(b'MIRIPER2' + bytes(12))
        for fx in range(faixas):
            c0, c1 = xmin + fx * passo, xmin + (fx + 1) * passo          # colunas de celulas desta faixa
            cel = {}
            for n_it, it in enumerate(its):
                if it[6] // GI < c0 or it[4] // GI >= c1:
                    continue
                f.seek(28 + it[1] * 4)
                a = array('h', f.read(it[2] * 4))
                atual, k0 = None, 0
                for k in range(it[2]):
                    cx = a[2 * k] // GI
                    c = cx * 4096 + a[2 * k + 1] // GI if c0 <= cx < c1 else None
                    if c != atual:
                        if atual is not None:
                            _ind_add(cel, atual, n_it, a, k0, k)
                        atual, k0 = c, max(0, k - 1)
                if atual is not None:
                    _ind_add(cel, atual, n_it, a, k0, it[2] - 1)
                if aviso and n_it % 100 == 0:
                    aviso('indice %d/%d %d de %d' % (fx + 1, faixas, n_it, len(its)), (fx + n_it / len(its)) / faixas)
            a = None
            for c in sorted(cel):
                tab.append(c)
                tab.append(off)
                blk = cel.pop(c)
                out.write(bytes(blk))
                off += len(blk)
                blk = None
            cel = None
            gc.collect()
        pos = out.tell()
        out.write(bytes(tab))
        out.seek(8)
        out.write(struct.pack('<III', len(its), len(tab) // 2, pos))


def _ind_add(cel, c, n_it, pts, k0, k1):
    """Bloco da celula: itinerario, numero de pontos e os pontos (x, y) do trecho k0..k1."""
    a = cel.get(c)
    if a is None:
        a = cel[c] = array('h')
    a.append(n_it)
    a.append(k1 - k0 + 1)
    for i in range(2 * k0, 2 * k1 + 2):
        a.append(pts[i])


def chaves_busca(p, linhas):
    """Nomes das linhas sem acento e em minusculas, para a busca. Ficam salvos em busca.json
    (tirar acento de 923 nomes leva segundos no Mirim)."""
    ch = _ler_json(p + '/busca.json')
    if not ch or len(ch) != len(linhas):
        ch = [mapas.sem_acento(l[1]).lower() for l in linhas]
        try:
            with open(p + '/busca.json', 'w') as f:
                json.dump(ch, f)
        except OSError:
            pass
    return ch


def info():
    return _ler_json(pasta() + '/info.json')


# ---------------- consultas ----------------
class Base:
    """Os dados baixados. Carrega cada parte so quando precisa."""

    def __init__(self, p=None):
        self.p = p or pasta()
        self.linhas = _ler_json(self.p + '/linhas.json')
        if not self.linhas:
            raise OSError('linhas de onibus nao baixadas')
        self.info = _ler_json(self.p + '/info.json') or {}
        self._idx = {l[0]: i for i, l in enumerate(self.linhas)}
        self._chave = None
        self._pts = None
        self._par = None
        self._par_info = None
        self._hor = None

    # --- linhas
    def linha(self, cd):
        i = self._idx.get(cd)
        return None if i is None else self.linhas[i]

    def buscar(self, q, limite=40):
        """Linhas pelo numero ('0.111', '110') ou por parte do nome ('papuda', 'gama')."""
        q = mapas.sem_acento(q).lower().strip()
        if not q:
            return []
        if self._chave is None:
            self._chave = chaves_busca(self.p, self.linhas)
        num, nome = [], []
        for i, l in enumerate(self.linhas):
            if l[0] == q or l[0].startswith(q):
                num.append(l)
            elif q in self._chave[i]:
                nome.append(l)
        return (num + nome)[:limite]

    def _arq(self):
        """tracados.bin aberto (fica aberto): cada itinerario e lido do cartao so quando precisa,
        sem carregar o arquivo inteiro (1,5 MB nao cabem de uma vez na memoria do Mirim)."""
        if self._pts is None:
            f = open(self.p + '/tracados.bin', 'rb')
            if f.read(8) != b'MIRIBUS1':
                f.close()
                raise OSError('tracados.bin invalido')
            self._pts = f
        return self._pts

    def _seg(self, it, f=None):
        """Pontos do itinerario em unidades de 3 m: array('h') x0, y0, x1, y1..."""
        f = f or self._arq()
        f.seek(28 + it[1] * 4)
        return array('h', f.read(it[2] * 4))

    def _seg_parte(self, it, k0, k1):
        """Pontos k0..k1 (inclusive) do itinerario."""
        f = self._arq()
        f.seek(28 + (it[1] + k0) * 4)
        return array('h', f.read((k1 - k0 + 1) * 4))

    def _indice(self):
        """Tabela do perto.bin (cria o arquivo se faltar): (celulas, deslocamentos)."""
        if getattr(self, '_ind', None) is None:
            self._its = [(l, it) for l in self.linhas for it in l[4]]
            for tentativa in (0, 1):
                try:
                    f = open(self.p + '/perto.bin', 'rb')
                    cab = f.read(20)
                    n_its, n_c, pos = struct.unpack('<III', cab[8:20])
                    if cab[:8] == b'MIRIPER2' and n_its == len(self._its):
                        f.seek(pos)
                        tab = array('i', f.read(8 * n_c))
                        self._ind = (f, tab, n_c, pos)
                        break
                    f.close()
                except (OSError, ValueError):
                    pass
                if tentativa == 0:
                    indexar(self.p, self.linhas)
            else:
                raise OSError('indice perto.bin invalido')
        return self._ind

    def _trechos_perto(self, x0, y0, x1, y1):
        """(itinerario, pontos array('h')) dos trechos nas celulas que cobrem a caixa: uma leitura por celula."""
        f, tab, n_c, fim_dados = self._indice()
        base = 20
        for cx in range(x0 // GI, x1 // GI + 1):
            for cy in range(y0 // GI, y1 // GI + 1):
                c = cx * 4096 + cy
                lo, hi = 0, n_c                                  # busca binaria na tabela
                while lo < hi:
                    m = (lo + hi) // 2
                    if tab[2 * m] < c:
                        lo = m + 1
                    else:
                        hi = m
                if lo >= n_c or tab[2 * lo] != c:
                    continue
                ini = tab[2 * lo + 1]
                f.seek(base + 2 * ini)
                fim = tab[2 * lo + 3] if lo + 1 < n_c else (fim_dados - base) // 2
                a = array('h', f.read(2 * (fim - ini)))
                j = 0
                while j < len(a):
                    n_it, n = a[j], a[j + 1]
                    yield n_it, a, j + 2, n
                    j += 2 + 2 * n

    def tracado(self, it):
        """[(x, y)] em metros de um itinerario [sentido, inicio, n, km, ...]."""
        p = self._seg(it)
        return [(p[2 * k] * UNID, p[2 * k + 1] * UNID) for k in range(it[2])]

    def perto(self, x, y, raio=500, limite=30):
        """Linhas que passam a ate `raio` metros: [(metros, linha, itinerario)], a mais perto primeiro."""
        r = int(raio / UNID + 0.5)                    # tudo em inteiros no laco: no MicroPython cada float novo
        ux, uy = int(x / UNID), int(y / UNID)         # ocupa memoria e faz a limpeza (GC) rodar sem parar
        x0, x1, y0, y1 = ux - r, ux + r, uy - r, uy + r
        r2 = r * r
        out = {}
        for n_it, p, j0, n in self._trechos_perto(x0, y0, x1, y1):
            l, it = self._its[n_it]
            melhor = r2
            ax, ay = p[j0], p[j0 + 1]
            for k in range(1, n):
                bx, by = p[j0 + 2 * k], p[j0 + 2 * k + 1]
                if (ax < x0 and bx < x0) or (ax > x1 and bx > x1) or (ay < y0 and by < y0) or (ay > y1 and by > y1):
                    ax, ay = bx, by
                    continue
                dx, dy = bx - ax, by - ay
                L = dx * dx + dy * dy
                f = 0.0 if L == 0 else ((ux - ax) * dx + (uy - ay) * dy) / L
                f = 0.0 if f < 0 else (1.0 if f > 1 else f)
                ex, ey = ax + dx * f - ux, ay + dy * f - uy
                d = ex * ex + ey * ey
                if d < melhor:
                    melhor = d
                ax, ay = bx, by
            if melhor < r2:
                m = math.sqrt(melhor) * UNID
                if l[0] not in out or m < out[l[0]][0]:
                    out[l[0]] = (m, l, it)
        return sorted(out.values(), key=lambda v: v[0])[:limite]

    # --- paradas
    def _paradas(self):
        if self._par is None:
            with open(self.p + '/paradas.bin', 'rb') as f:
                d = f.read()
            if d[:8] != b'MIRIPAR1':
                raise OSError('paradas.bin invalido')
            self._par = array('h', d[32:])
        return self._par

    _G = 100                                               # celula da grade de paradas: 100 unidades = 300 m

    def _grade(self):
        """Paradas por celula de 300 m, para achar as perto de um trajeto sem varrer todas.
        Uma ordenacao so (paradas em ordem de celula) e um dicionario celula -> (inicio, fim) nessa ordem:
        poucos objetos novos, rapido no MicroPython."""
        if getattr(self, '_gr', None) is None:
            p = self._paradas()
            G = self._G
            n = len(p) // 2
            cel = array('i', bytes(4 * n))
            for i in range(n):
                cel[i] = (p[2 * i] // G) * 4096 + p[2 * i + 1] // G
            ordem = array('H', sorted(range(n), key=lambda i: cel[i]))
            g = {}
            ini = 0
            for j in range(1, n + 1):
                if j == n or cel[ordem[j]] != cel[ordem[ini]]:
                    g[cel[ordem[ini]]] = (ini, j)
                    ini = j
            self._gr = (g, ordem)
        return self._gr

    def parada_info(self, i):
        if self._par_info is None:
            self._par_info = _ler_json(self.p + '/paradas.json') or []
        return self._par_info[i] if i < len(self._par_info) else [0, '']

    def parada_xy(self, i):
        p = self._paradas()
        return p[2 * i] * UNID, p[2 * i + 1] * UNID

    def paradas_perto(self, x, y, raio=400, limite=12):
        p = self._paradas()
        ux, uy, r = x / UNID, y / UNID, raio / UNID
        out = []
        for i in range(len(p) // 2):
            dx, dy = p[2 * i] - ux, p[2 * i + 1] - uy
            if -r < dx < r and -r < dy < r:
                d = dx * dx + dy * dy
                if d < r * r:
                    out.append((math.sqrt(d) * UNID, i))
        out.sort()
        return out[:limite]

    def paradas_da(self, it, raio=35):
        """Paradas ao longo de um itinerario, em ordem: [(metros desde o inicio, indice da parada)]."""
        p = self._paradas()
        t = self._seg(it)
        i0, n = 0, it[2]
        r = int(raio / UNID + 0.5)
        # comprimento acumulado (em unidades)
        acc = [0.0]
        for k in range(1, n):
            dx = t[i0 + 2 * k] - t[i0 + 2 * k - 2]
            dy = t[i0 + 2 * k + 1] - t[i0 + 2 * k - 1]
            acc.append(acc[-1] + math.sqrt(dx * dx + dy * dy))
        r2 = r * r
        G = self._G
        grade, ordem = self._grade()
        melhor = {}                                         # parada -> (d2, metros no trajeto)
        for k in range(n - 1):
            ax, ay = t[2 * k], t[2 * k + 1]
            bx, by = t[2 * k + 2], t[2 * k + 3]
            dx, dy = bx - ax, by - ay
            L = dx * dx + dy * dy
            sx0, sx1 = (ax, bx) if ax < bx else (bx, ax)
            sy0, sy1 = (ay, by) if ay < by else (by, ay)
            sx0 -= r
            sx1 += r
            sy0 -= r
            sy1 += r
            for cx in range(sx0 // G, sx1 // G + 1):
                for cy in range(sy0 // G, sy1 // G + 1):
                    c = cx * 4096 + cy
                    if c not in grade:
                        continue
                    ini, fim = grade[c]
                    for j in range(ini, fim):
                        i = ordem[j]
                        ux, uy = p[2 * i], p[2 * i + 1]
                        if ux < sx0 or ux > sx1 or uy < sy0 or uy > sy1:
                            continue
                        f = 0.0 if L == 0 else ((ux - ax) * dx + (uy - ay) * dy) / L
                        f = 0.0 if f < 0 else (1.0 if f > 1 else f)
                        ex, ey = ax + dx * f - ux, ay + dy * f - uy
                        d = ex * ex + ey * ey
                        if d < r2 and (i not in melhor or d < melhor[i][0]):
                            melhor[i] = (d, acc[k] + math.sqrt(L) * f)
        out = [(v[1] * UNID, i) for i, v in melhor.items()]
        out.sort()
        # a mesma parada nao entra duas vezes seguidas (pontos de onibus dos dois lados da via)
        limpo = []
        for s, i in out:
            if limpo and s - limpo[-1][0] < 25:
                continue
            limpo.append((s, i))
        return limpo

    # --- horarios
    def horarios(self, cd):
        """{sentido: [[dias, tempo_min, [minutos...]], ...]} da linha."""
        if self._hor is None:
            self._hor = _ler_json(self.p + '/horarios.json') or {}
        return self._hor.get(cd) or {}

    def do_dia(self, cd, sentido, dia):
        """Partidas (minutos do dia) da linha num dia da semana (0 = segunda) e o tempo de percurso."""
        out, tempo = [], 0
        hs = self.horarios(cd)
        grupos = hs.get(sentido) or ([] if sentido != 'C' else [])
        if not grupos and len(hs) == 1:                   # linha circular gravada com outro sentido
            grupos = list(hs.values())[0]
        for dias, tp, ms in grupos:
            if dias & (1 << dia):
                out += ms
                tempo = tempo or tp
        return sorted(set(out)), tempo

    def proximas(self, cd, sentido, agora=None, n=6):
        """As proximas partidas a partir de agora: (lista de minutos, tempo de percurso, dia usado)."""
        lt = agora or globals()['agora']()
        dia, m = lt[6], lt[3] * 60 + lt[4]
        ms, tempo = self.do_dia(cd, sentido, dia)
        fut = [x for x in ms if x >= m]
        if len(fut) < n:                                   # vira o dia
            ms2, _ = self.do_dia(cd, sentido, (dia + 1) % 7)
            fut += [x + 1440 for x in ms2]
        return fut[:n], tempo, dia

    # --- bairro
    def regiao(self, q):
        """Regioes conhecidas pelo nome: [(nome, lat, lon)]."""
        q = mapas.sem_acento(q).lower().strip()
        return [r for r in REGIOES if q and q in r[0].lower()]


def hhmm(m):
    m = int(m) % 1440
    return '%02d:%02d' % (m // 60, m % 60)


def dias_txt(d):
    if d == 0b0011111:
        return 'seg a sex'
    if d == 0b1111111:
        return 'todos os dias'
    if d == 0b1100000:
        return 'sab e dom'
    return ' '.join(DIAS[i] for i in range(7) if d & (1 << i))


# ---------------- ao vivo ----------------
def ao_vivo(cd, minutos=10):
    """Onibus da linha agora (precisa de internet): [{'x', 'y', 'vel', 'hora', 'prefixo', 'sentido', 'rumo'}].
    So os que mandaram posicao nos ultimos `minutos` (a hora vem da propria Semob, horario de Brasilia)."""
    filtro = _q("cd_linha='%s'" % cd)
    fs, _ = _pedir(CAMADA_POSICAO, '&CQL_FILTER=' + filtro + '&count=200', 200000, 2)
    out = []
    novas = []
    for f in fs:
        pr = f.get('properties') or {}
        if pr.get('latitude') is None or not pr.get('datalocal'):
            continue
        novas.append(pr['datalocal'])
    lt = agora()
    ref = '%04d-%02d-%02d %02d:%02d:%02d' % lt[:6] if lt[0] >= 2025 else (max(novas) if novas else '')
    for f in fs:
        pr = f.get('properties') or {}
        if pr.get('latitude') is None or not pr.get('datalocal'):
            continue
        if _min_entre(pr['datalocal'], ref) > minutos:
            continue
        x, y = xy(float(pr['latitude']), float(pr['longitude']))
        out.append({'x': x, 'y': y, 'lat': float(pr['latitude']), 'lon': float(pr['longitude']),
                    'vel': float(pr.get('velocidade') or 0), 'hora': pr['datalocal'][11:16],
                    'prefixo': pr.get('prefixo') or '', 'sentido': pr.get('sentido') or '',
                    'rumo': float(pr.get('direcao') or 0)})
    return out, ref


def _min_entre(a, b):
    """Minutos de a ate b ('AAAA-MM-DD HH:MM:SS'); grande se for outro dia."""
    if a[:10] != b[:10]:
        return 9999
    try:
        ma = int(a[11:13]) * 60 + int(a[14:16])
        mb = int(b[11:13]) * 60 + int(b[14:16])
    except ValueError:
        return 9999
    return mb - ma
