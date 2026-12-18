# emergencia_dados.py — dados do app "SOS DF": locais de emergencia, ocorrencias por regiao e alertas da cidade
#
# /sd/emergencia/locais.json      [tipo, nome, endereco, bairro, telefone, lat, lon, 24 h, rede, posicao duvidosa]
# /sd/emergencia/seguranca.json   ocorrencias da SSP-DF por regiao e mes (ano atual e anterior)
# Os dois saem prontos do PC (descktop/emergencia_df.py). As unidades de saude tambem sao atualizadas pelo
# proprio Mirim, na API aberta do CNES (Ministerio da Saude), com Wi-Fi.
# /sd/emergencia/alertas.json     ultimos alertas baixados: INMET (avisos), Open-Meteo (ar e UV), InfoDengue,
#                                 ANA (reservatorios)
# Delegacias, PM e bombeiros: (c) colaboradores do OpenStreetMap, licenca ODbL.

import json, math, os, time
import mapas, storage

HOST = 'apidadosabertos.saude.gov.br'
CAMINHO = '/cnes/estabelecimentos?codigo_municipio=530010&status=1&codigo_tipo_unidade=%d&limit=20&offset=%d'
CNES = ((73, 'upa'), (5, 'hosp'), (7, 'hosp'), (2, 'ubs'), (70, 'caps'))       # tipo no CNES -> tipo no Mirim
SAUDE = ('upa', 'hosp', 'ubs', 'caps')
TIPOS = (('upa', 'UPA'), ('hosp', 'Hospital'), ('dp', 'Delegacia'), ('bomb', 'Bombeiros'), ('pm', 'Policia Militar'),
         ('ubs', 'Posto de saude (UBS)'), ('caps', 'Saude mental (CAPS)'))
TELEFONES = (('190', 'Policia Militar', 'crime ou perigo agora'),
             ('192', 'SAMU', 'urgencia medica, ambulancia'),
             ('193', 'Bombeiros', 'incendio, resgate, acidente'),
             ('197', 'Policia Civil', 'denuncias e informacoes'),
             ('199', 'Defesa Civil', 'alagamento, desabamento, risco'),
             ('180', 'Central da Mulher', 'violencia contra a mulher'),
             ('100', 'Direitos Humanos', 'crianca, idoso, pessoa vulneravel'),
             ('188', 'CVV', 'apoio emocional, 24 h'),
             ('191', 'PRF', 'emergencia em rodovia federal'))
PEQUENAS = ('de', 'da', 'do', 'das', 'dos', 'e')
SIGLAS = ('UPA', 'UBS', 'CAPS', 'DF', 'SES', 'HFA', 'II', 'III', 'IV', 'AD', 'SUS', 'SMHN', 'SGAS', 'SHLS', 'SGAN', 'SHIS',
          'QNN', 'QNM', 'QNO', 'QI', 'QE', 'QS', 'QN', 'AE', 'SIA', 'SCS', 'SCN', 'SQN', 'SQS', 'DR', 'EQNP', 'CL')


# O cadastro do CNES tem posicoes erradas (a UPA de Brazlandia aparece no Gama). Estas foram conferidas no
# OpenStreetMap em 18/12/2026: codigo CNES -> (lat, lon, 1 se so a quadra e conhecida)
CORRIGIR = {2840499: (-15.66529, -48.19802, 0),            # UPA Brazlandia
            935514: (-15.76975, -47.78511, 0),             # UPA Paranoa
            945595: (-15.89998, -48.03999, 0),             # UPA Riacho Fundo II
            7116756: (-15.9009, -47.77779, 0),             # UPA Sao Sebastiao
            10561: (-15.80222, -47.9355, 0),               # HFA
            2649497: (-15.86056, -48.04154, 0),            # Santa Marta
            2814897: (-15.81817, -47.98626, 0),            # Regional do Guara
            6665098: (-15.88001, -48.08197, 0),            # CAPS III Samambaia
            5554349: (-15.64674, -47.81639, 0),            # CAPS AD Sobradinho
            7379110: (-15.7985, -47.9375, 1)}              # CAPS do Cruzeiro
# nomes do cadastro que so quem trabalha la entende
NOMES = {10456: 'Hospital de Base', 10464: 'HRAN - Hospital da Asa Norte', 10472: 'HRG - Hospital do Gama',
         10480: 'HRC - Hospital de Ceilandia', 10499: 'HRT - Hospital de Taguatinga', 10502: 'HRS - Hospital de Sobradinho',
         10510: 'HUB - Hospital Universitario', 10529: 'HRPl - Hospital de Planaltina', 10537: 'HMIB - Materno Infantil',
         10545: 'HRBz - Hospital de Brazlandia', 10561: 'HFA - Forcas Armadas', 10618: 'HSVP - Psiquiatria (S. Vicente)',
         2645157: 'HRL - Hospital do Paranoa', 2672197: 'HRSam - Hospital de Samambaia', 2814897: 'HRGu - Hospital do Guara',
         5717515: 'HRSM - Hospital de Santa Maria', 5927579: 'HFAB - Forca Aerea', 7161158: 'HMAB - Hospital Militar',
         6708714: 'UPA Samambaia', 9710248: 'HJB - Hospital Jardim Botanico'}
# "hospital" no cadastro tambem e clinica do sono, de olhos, de reabilitacao...: ficam fora de um app de emergencia
NAO_URGENCIA = ('CLINICA', 'CLINICO', 'SONO', 'PLASTICA', 'CBV', 'ICL', 'DOMED', 'VITAL CARE')
ESPECIAIS = ('SAO VICENTE', 'CORACAO', 'HOME', 'MATERNIDADE', 'PRONTO ATENDIMENTO')     # do tipo 7, so estes


def pasta():
    return storage.MOUNT + '/emergencia'


def titulo(s):
    """'HOSPITAL DE BASE' -> 'Hospital de Base', sem mexer nas siglas."""
    out = []
    for i, p in enumerate(mapas.sem_acento(s or '').split()):
        u = p.upper()
        if u in SIGLAS or any(ch.isdigit() for ch in u):
            out.append(u)
        elif i and p.lower() in PEQUENAS:
            out.append(p.lower())
        else:
            out.append(u[:1] + p[1:].lower())
    return ' '.join(out)


def telefone(s):
    """'(61)3315-1450 / 1451' -> '3315-1450'. O que nao da para entender vira '' (melhor que um numero errado)."""
    n = ''.join([ch for ch in str(s or '') if '0' <= ch <= '9'])
    if n[:1] == '0':
        n = n[1:]
    if n[:2] == '61' and len(n) >= 10:
        n = n[2:]
    tam = 9 if n[:1] == '9' else 8
    if len(n) < tam or n[:1] not in '23459' or (tam == 8 and len(n) in (9, 10, 11)):
        return ''
    return n[:tam - 4] + '-' + n[tam - 4:tam]


def longe_da_regiao(nome, bairro, lat, lon, limite=6000):
    """True se a posicao nao combina com a regiao que o nome ou o bairro diz."""
    from onibus_dados import REGIOES
    for s in (nome, bairro):
        achou = [r for r in REGIOES if r[0].lower() in s.lower()]
        if achou:
            r = max(achou, key=lambda r: len(r[0]))
            return distancia(lat, lon, r[1], r[2]) > limite
    return False


def de_cnes(e, tipo):
    """Estabelecimento da API do CNES -> registro do locais.json, ou None se nao serve."""
    lat, lon = e.get('latitude_estabelecimento_decimo_grau'), e.get('longitude_estabelecimento_decimo_grau')
    bruto = mapas.sem_acento(e.get('nome_fantasia') or e.get('nome_razao_social') or '').upper()
    if lat is None or lon is None or not bruto or not (-16.1 < lat < -15.45 and -48.35 < lon < -47.25):
        return None
    cod = e.get('codigo_cnes')
    if tipo == 'hosp':
        if any(p in bruto for p in NAO_URGENCIA):
            return None
        if e.get('codigo_tipo_unidade') == 7 and not any(p in bruto for p in ESPECIAIS):
            return None
    if tipo == 'upa':
        if 'UPA' not in bruto.split() and 'PRONTO ATENDIMENTO' not in bruto:
            return None                                    # o cadastro tem policlinica marcada como UPA
        bruto = bruto.replace('UNIDADE DE PRONTO ATENDIMENTO', '').replace('UPA', '').strip()
        if bruto[:3] == 'DE ':
            bruto = bruto[3:]
        bruto = 'UPA ' + bruto
    elif tipo == 'ubs':
        bruto = bruto.replace('UNIDADE BASICA DE SAUDE', 'UBS')
    elif tipo == 'caps':
        bruto = bruto.replace('CENTRO DE ATENCAO PSICOSSOCIAL', 'CAPS').replace('CAPSI', 'CAPS INFANTIL')
    num = str(e.get('numero_estabelecimento') or '').strip()
    end = titulo(e.get('endereco_estabelecimento'))
    if num and num.upper() not in ('S/N', 'SN', '0'):
        end += ', ' + num
    nome, bairro = NOMES.get(cod) or titulo(bruto)[:60], titulo(e.get('bairro_estabelecimento'))[:30]
    duvida = 0
    if cod in CORRIGIR:
        lat, lon, duvida = CORRIGIR[cod]
    elif tipo != 'ubs' and longe_da_regiao(nome, bairro, lat, lon):     # UBS rural fica longe do centro mesmo
        duvida = 1
    nat = str(e.get('descricao_natureza_juridica_estabelecimento') or '')
    rede = 'militar' if nat == '1015' else 'SUS' if nat[:1] == '1' or nat in ('2011', '3077') else 'particular' if nat[:1] == '2' else ''
    return [tipo, nome, end[:70], bairro, telefone(e.get('numero_telefone_estabelecimento')), round(lat, 5), round(lon, 5),
            1 if '24 HORAS' in (e.get('descricao_turno_atendimento') or '').upper() else 0, rede, duvida]


def gravar(nome, obj):
    """Grava num .tmp e so entao troca: se faltar energia ou espaco, o arquivo antigo continua inteiro."""
    p = pasta()
    try:
        os.mkdir(p)
    except OSError:
        pass
    with open(p + '/' + nome + '.tmp', 'w') as f:
        json.dump(obj, f)
    try:
        os.remove(p + '/' + nome)
    except OSError:
        pass
    os.rename(p + '/' + nome + '.tmp', p + '/' + nome)


def ler(nome):
    for n in (nome, nome + '.tmp'):                        # o .tmp inteiro vale se a luz caiu bem na troca
        try:
            with open(pasta() + '/' + n, 'rb') as f:
                return json.loads(f.read())
        except (OSError, ValueError):
            pass
    return None


def baixar_saude(aviso=None, parar=None):
    """UPAs, hospitais, UBS e CAPS do DF. So devolve se baixou todos os tipos; senao levanta OSError."""
    import gc
    av = aviso or (lambda t: None)
    out, vistos = [], set()
    for cod, tipo in CNES:
        pos = n_tipo = 0
        while True:
            if parar and parar():
                raise OSError('cancelado')
            d = None
            for tent in range(3):
                gc.collect()
                try:
                    d = json.loads(mapas.pegar(HOST, CAMINHO % (cod, pos), 120000))['estabelecimentos']
                    break
                except (OSError, ValueError, KeyError) as e:
                    if tent == 2:
                        raise OSError('CNES: %s' % e)
                    time.sleep(1)
            for e in d:
                r = de_cnes(e, tipo)
                if r and e.get('codigo_cnes') not in vistos:
                    vistos.add(e.get('codigo_cnes'))
                    out.append(r)
                    n_tipo += 1
            pos += len(d)
            av('%s: %d' % (dict(TIPOS)[tipo], n_tipo))
            if len(d) < 20:
                break
        if not pos:
            raise OSError('CNES: nada do tipo %d' % cod)
    return out


def atualizar_saude(aviso=None, parar=None):
    """Troca so as unidades de saude do locais.json; policia e bombeiros ficam. Devolve quantas sao."""
    novos = baixar_saude(aviso, parar)
    d = ler('locais.json') or {'locais': []}
    d['locais'] = novos + [l for l in d['locais'] if l[0] not in SAUDE]
    t = time.localtime()
    d['saude'] = '%04d-%02d-%02d' % (t[0], t[1], t[2])
    gravar('locais.json', d)
    return len(novos)


def distancia(la1, lo1, la2, lo2):
    """Metros em linha reta (plano local: erro desprezivel no tamanho do DF)."""
    y = (la2 - la1) * 110540.0
    x = (lo2 - lo1) * 111320.0 * math.cos(math.radians((la1 + la2) / 2))
    return math.sqrt(x * x + y * y)


def rumo(la1, lo1, la2, lo2):
    """Direcao em graus (0 = norte, 90 = leste)."""
    y = (la2 - la1) * 110540.0
    x = (lo2 - lo1) * 111320.0 * math.cos(math.radians((la1 + la2) / 2))
    return math.degrees(math.atan2(x, y)) % 360


def perto(locais, lat, lon, tipos, n=8, so_24h=False):
    """Os `n` lugares mais perto: [(metros, local)]."""
    v = [(distancia(lat, lon, l[5], l[6]), i) for i, l in enumerate(locais) if l[0] in tipos and (l[7] or not so_24h)]
    v.sort()
    return [(m, locais[i]) for m, i in v[:n]]


def fmt_dist(m):
    return '%d m' % (m // 10 * 10) if m < 1000 else '%.1f km' % (m / 1000)


def variacao(antes, agora):
    """Texto da mudanca entre dois periodos iguais. Com poucos casos a porcentagem engana: mostra a diferenca."""
    if antes < 20:
        d = agora - antes
        return 'igual' if not d else '%+d caso%s' % (d, '' if abs(d) == 1 else 's')
    return '%+d%%' % round(100 * (agora - antes) / antes)


# ---------------- alertas da cidade ----------------
GEOCODE = '5300108'                                        # Brasilia no IBGE
LAT, LON = -15.79, -47.88
NIVEL_DENGUE = {1: 'verde', 2: 'amarelo', 3: 'laranja', 4: 'vermelho'}


def _campo(b, nome):
    """Valor de um campo texto (ou lista de textos) direto nos bytes do JSON, sem montar o objeto inteiro."""
    i = b.find(b'"' + nome + b'":')
    if i < 0:
        return ''
    i += len(nome) + 3
    if b[i:i + 1] == b'[':
        fim = b.find(b'"]', i) + 2
        if fim < 2:
            return ''
    else:
        fim = i + 1
        while True:
            fim = b.find(b'"', fim)
            if fim < 0:
                return ''
            if b[fim - 1:fim] != b'\\':
                break
            fim += 1
        fim += 1
    try:
        v = json.loads(bytes(b[i:fim]))
    except ValueError:
        return ''
    return mapas.sem_acento(' '.join(v) if isinstance(v, list) else str(v))


def ler_avisos(f, tam=4096):
    """Avisos do INMET que valem para Brasilia. A resposta tem ~500 KB (poligonos e listas de cidades do pais
    inteiro): le aos pedacos e guarda um aviso por vez."""
    MARCA = b'{"id":'
    out, vistos = [], set()

    def um(b):
        if GEOCODE.encode() not in b:
            return
        cod = _campo(b, b'codigo')
        if cod in vistos:                                  # o mesmo aviso vem em "hoje" e em "futuro"
            return
        vistos.add(cod)
        out.append([_campo(b, b'descricao'), _campo(b, b'severidade'), _campo(b, b'inicio')[:16], _campo(b, b'fim')[:16],
                    _campo(b, b'riscos')[:400], _campo(b, b'instrucoes')[:400]])
    partes = []
    ultimo = b''
    total = 0
    while True:
        p = f.read(tam)
        if not p:
            break
        total += len(p)
        j = ultimo + p                                     # a marca pode cair entre dois pedacos
        i = j.find(MARCA)
        if i < 0:
            corte = max(0, len(j) - len(MARCA))
            partes.append(j[:corte])
            ultimo = j[corte:]
            continue
        while i >= 0:
            partes.append(j[:i])
            um(b''.join(partes))
            partes = []
            k = j.find(MARCA, i + 1)
            if k < 0:
                corte = max(i + 1, len(j) - len(MARCA))
                partes = [j[i:corte]]
                ultimo = j[corte:]
                break
            j, i = j[i:], k - i
    partes.append(ultimo)
    buf = b''.join(partes)
    if not total or buf.rstrip()[-1:] != b'}':
        raise OSError('INMET: resposta cortada')
    um(buf)
    return out


def baixar_avisos():
    s, f = mapas._abrir('apiprevmet3.inmet.gov.br', '/avisos/ativos')
    try:
        return ler_avisos(f)
    finally:
        s.close()


def baixar_ar():
    """Qualidade do ar (modelo CAMS, via Open-Meteo: estimativa, nao e estacao de medicao) e indice UV."""
    d = json.loads(mapas.pegar('air-quality-api.open-meteo.com', '/v1/air-quality?latitude=%s&longitude=%s&current=us_aqi,pm2_5,'
                               'pm10,ozone,uv_index&hourly=uv_index&forecast_days=1&timezone=America%%2FSao_Paulo' % (LAT, LON)))
    c = d['current']
    return {'aqi': c['us_aqi'], 'pm25': c['pm2_5'], 'pm10': c['pm10'], 'o3': c['ozone'], 'uv': c['uv_index'],
            'uv_max': max([v for v in d['hourly']['uv_index'] if v is not None] or [0]), 'hora': c['time'][11:16]}


def baixar_dengue(t):
    """Semanas mais recentes do InfoDengue (Fiocruz/FGV), da mais nova para a mais velha."""
    sem = t[7] // 7 + 1
    ini = sem - 16
    d = json.loads(mapas.pegar('info.dengue.mat.br', '/api/alertcity?geocode=%s&disease=dengue&format=json&ew_start=%d&ew_end=%d'
                               '&ey_start=%d&ey_end=%d' % (GEOCODE, ini if ini > 0 else ini + 52, min(53, sem), t[0] if ini > 0 else t[0] - 1,
                                                           t[0])))
    d.sort(key=lambda s: -s['SE'])
    d = d[:12]
    if not d:
        raise OSError('sem semanas')
    return {'semana': d[0]['SE'], 'nivel': d[0]['nivel'], 'casos': [int(s['casos'] or 0) for s in d],
            'estimado': int(d[0]['casos_est'] or 0)}


def _medicao(d, m, a):
    """{'DESCOBERTO': (volume util em %, cota em m, 'dd/mm/aaaa')...} no dia (ou no ultimo com medicao antes dele)."""
    def num(v):
        try:
            v = float(v)
            return v if v == v else None                # 'NaN' tambem e falta de dado
        except (TypeError, ValueError):
            return None                                 # '-'
    ls = json.loads(mapas.pegar('www.ana.gov.br', '/sar/restportal/api/retornaMedicoes?data=%02d/%02d/%04d&siglaUf=DF&tipoSistema=4'
                                % (m, d, a)))           # a API quer mes/dia/ano
    return {mapas.sem_acento(r['reservatorio']): (num(r['volumeUtil']), num(r['cota']), r['data']) for r in ls if r['reservatorio']}


def baixar_agua(t):
    """Reservatorios do DF (ANA): {'data', 'res': [[nome, % hoje, cota, % ha um mes, % ha um ano]]}."""
    a, m, d = t[0], t[1], t[2]
    if a < 2024:
        raise OSError('relogio sem data')
    d2 = min(d, 28)                                     # existe em todo mes
    hj = _medicao(d, m, a)
    mes = _medicao(d2, m - 1 or 12, a if m > 1 else a - 1)
    ano = _medicao(d2 if m == 2 else d, m, a - 1)
    nada = (None, None, '')
    res = [[n, hj[n][0], hj[n][1], mes.get(n, nada)[0], ano.get(n, nada)[0]]
           for n in ('DESCOBERTO', 'SANTA MARIA', 'LAGO PARANOA') if n in hj]
    if not any([r[1] is not None for r in res]):        # sem medicao ha muitos dias: fica o dado anterior
        raise OSError('sem medicao recente')
    return {'data': hj[res[0][0]][2], 'res': res}


def atualizar_alertas(t, aviso=None):
    """Busca as quatro fontes; a que falhar fica com o dado antigo e a data dele. t = hora local.
    Devolve (alertas, [erros])."""
    import gc
    al = ler('alertas.json') or {}
    quando = '%04d-%02d-%02d %02d:%02d' % tuple(t[:5])
    erros = []
    for nome, rot, fn in (('avisos', 'avisos do INMET', baixar_avisos), ('ar', 'ar e UV', baixar_ar),
                          ('dengue', 'dengue', lambda: baixar_dengue(t)), ('agua', 'reservatorios', lambda: baixar_agua(t))):
        if aviso:
            aviso(rot)
        gc.collect()
        try:
            al[nome] = fn()
            al[nome + '_em'] = quando
        except (OSError, ValueError, KeyError, TypeError, IndexError, MemoryError) as e:
            erros.append('%s: %s' % (rot, str(e)[:40] or 'sem memoria'))
            if aviso:
                aviso(rot + ' falhou')
    if len(erros) < 4:
        gravar('alertas.json', al)
    return al, erros


def avisos_validos(al, agora):
    """Avisos que ainda nao acabaram. agora = 'AAAA-MM-DD HH:MM'."""
    return [a for a in al.get('avisos') or [] if a[3] >= agora]


def faixa_ar(v):
    """Indice de qualidade do ar (escala dos EUA) -> (texto, gravidade 0 a 3)."""
    return ('boa', 0) if v <= 50 else ('moderada', 1) if v <= 100 else ('ruim p/ sensiveis', 2) if v <= 150 else ('ruim', 3)


def faixa_uv(v):
    return ('baixo', 0) if v < 3 else ('moderado', 1) if v < 6 else ('alto', 2) if v < 8 else \
        ('muito alto', 3) if v < 11 else ('extremo', 3)
