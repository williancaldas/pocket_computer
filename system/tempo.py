# tempo.py — app "Tempo" do Mirim: relogio grande, temperatura, umidade e previsao com icones coloridos
#
# Usa o Wi-Fi do wifi.json (mesmo do app Web), acerta a hora por NTP e busca a previsao na
# Open-Meteo (gratis, sem cadastro). A cidade e perguntada na primeira vez e guardada em
# /sd/tempo.json (ou /tempo.json): {"cidade": "Coari", "lat": -4.08, "lon": -63.14, "fuso": -4}
#
# Teclas: C troca a cidade, R atualiza agora, Esc volta. A previsao e atualizada a cada 15 min.

import time, json, network
import ui, storage, canvas
import term as T

CFG = (storage.MOUNT if storage.mounted() else '') + '/tempo.json'
ATUALIZA_MS = 15 * 60 * 1000
DIAS = ('Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sab', 'Dom')
MESES = ('jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez')

c = None                      # canvas (criado em run)
W, H = canvas.W, canvas.H
# cores
BRANCO = canvas.rgb(255, 255, 255)
CINZA = canvas.rgb(150, 150, 150)
ESCURO = canvas.rgb(60, 60, 70)
FUNDO = canvas.rgb(8, 12, 24)
AMARELO = canvas.rgb(255, 210, 40)
LARANJA = canvas.rgb(255, 140, 30)
AZUL = canvas.rgb(70, 150, 255)
AZULC = canvas.rgb(140, 200, 255)
VERDE = canvas.rgb(0, 230, 90)
VERM = canvas.rgb(255, 80, 80)
NUVEM = canvas.rgb(225, 230, 240)
NUVEM2 = canvas.rgb(130, 135, 150)
ROXO = canvas.rgb(180, 120, 255)

dados = {'ok': False, 'erro': '', 'quando': None}
cfg = {}


# ---------------- configuracao / rede ----------------
def ler_cfg():
    global cfg
    try:
        with open(CFG) as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    return cfg


def salvar_cfg():
    try:
        with open(CFG, 'w') as f:
            json.dump(cfg, f)
    except OSError:
        pass


def requests():
    try:
        import requests as r
    except ImportError:
        import urequests as r
    return r


def _url(s):
    """Codifica espacos e caracteres fora do ASCII para a URL."""
    out = ''
    for ch in s:
        if ch == ' ':
            out += '+'
        elif ord(ch) < 128 and (ch.isalpha() or ch.isdigit() or ch in '-_.'):
            out += ch
        else:
            out += ''.join('%%%02X' % b for b in ch.encode())
    return out


def geocodificar(nome):
    """Nome da cidade -> (nome, lat, lon, fuso em horas) pela API de geocodificacao da Open-Meteo."""
    url = 'https://geocoding-api.open-meteo.com/v1/search?name=%s&count=1&language=pt&format=json' % _url(nome)
    r = requests().get(url, timeout=15)
    j = r.json()
    r.close()
    res = j.get('results')
    if not res:
        raise ValueError('cidade nao encontrada')
    g = res[0]
    return g['name'] + (', ' + g['admin1'] if g.get('admin1') else ''), g['latitude'], g['longitude'], g.get('timezone', '')


def escolher_cidade():
    nome = ui.prompt('Tempo', 'Cidade (so o nome, ex.: Coari):', cfg.get('cidade', '').split(',')[0])
    if not nome:
        return False
    nome = nome.split(',')[0].strip()
    import espera
    log = espera.abrir('Tempo', 'Ligando o Wi-Fi')
    if not conectar(log):
        ui.message('Tempo', ['Sem rede: nao da para procurar a cidade.', 'Confira o Wi-Fi no app Web.'])
        return False
    log('Procurando ' + nome + '...')
    try:
        n, lat, lon, tz = geocodificar(nome)
    except Exception as e:
        ui.message('Tempo', ['Nao encontrei "%s":' % nome, str(e)[:38], '',
                             'Dica: so o nome da cidade, sem acento', 'e sem estado. Ou informe lat/lon.'])
        lat = ui.prompt('Tempo', 'Latitude (ex.: -4.085) ou Esc:')
        lon = ui.prompt('Tempo', 'Longitude (ex.: -63.141):') if lat else None
        try:
            lat, lon = float(lat), float(lon)
        except (TypeError, ValueError):
            return False
        n = nome
    fuso = ui.prompt('Tempo', 'Fuso em horas (Manaus -4, Brasilia -3):', str(cfg.get('fuso', -4)))
    try:
        fuso = int(fuso)
    except (TypeError, ValueError):
        fuso = -4
    cfg.update({'cidade': ui.sem_acento(n), 'lat': lat, 'lon': lon, 'fuso': fuso})
    salvar_cfg()
    try:
        import tarefas
        tarefas.definir_fuso(fuso)
    except Exception:
        pass
    return True


def conectar(linha, silencioso=False):
    sta = network.WLAN(network.STA_IF)
    sta.active(True)
    try:
        sta.config(pm=network.WLAN.PM_NONE)
    except Exception:
        pass
    if sta.isconnected():
        return True
    try:
        import web
        w = web.ler_config()
    except Exception:
        w = None
    if not w:
        if not silencioso:
            ui.message('Tempo', ['Sem rede salva (wifi.json).', 'Abra o app Web > Editar rede Wi-Fi.'])
        return False
    linha('Conectando em ' + w['ssid'] + '...')
    import relogio
    erro = relogio.conectar_sta(sta, w['ssid'], w.get('senha', ''))
    if erro:
        linha('Erro no Wi-Fi: ' + erro[:24])
        return False
    for _ in range(30):
        if sta.isconnected():
            return True
        time.sleep_ms(500)
    linha('Nao conectou; mostrando so o relogio.')
    return False


def acertar_relogio():
    """NTP (tambem atualiza o RTC PCF8563). Sem resposta, vale a hora do RTC se houver."""
    import relogio
    return relogio.ntp() or relogio.confiavel()


def buscar():
    """Previsao atual + 4 dias. Guarda em `dados`."""
    url = ('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s'
           '&current=temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m,weather_code,is_day'
           '&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max'
           '&timezone=auto&forecast_days=4') % (cfg['lat'], cfg['lon'])
    try:
        r = requests().get(url, timeout=15)
        j = r.json()
        r.close()
        cu, d = j['current'], j['daily']
        dados.update({'ok': True, 'erro': '', 'quando': time.ticks_ms(),
                      'temp': cu['temperature_2m'], 'umid': cu['relative_humidity_2m'],
                      'sens': cu['apparent_temperature'], 'vento': cu['wind_speed_10m'],
                      'cod': cu['weather_code'], 'dia': cu.get('is_day', 1),
                      'dias': [(d['time'][i], d['weather_code'][i], d['temperature_2m_max'][i],
                                d['temperature_2m_min'][i], d['precipitation_probability_max'][i])
                               for i in range(len(d['time']))]})
    except Exception as e:
        dados['erro'] = str(e)
        dados['quando'] = time.ticks_ms()


# ---------------- icones coloridos e animados ----------------
import math, random

CEU_DIA = (canvas.rgb(20, 60, 140), canvas.rgb(60, 120, 200))      # degrade de cima para baixo
CEU_NOITE = (canvas.rgb(4, 6, 24), canvas.rgb(20, 30, 70))
CEU_CHUVA = (canvas.rgb(30, 36, 52), canvas.rgb(70, 80, 100))
NUV_CLARA = (canvas.rgb(255, 255, 255), canvas.rgb(205, 215, 235), canvas.rgb(150, 165, 195))   # brilho, corpo, sombra
NUV_ESCURA = (canvas.rgb(170, 175, 190), canvas.rgb(110, 115, 135), canvas.rgb(60, 65, 85))
NUV_NOITE = (canvas.rgb(190, 195, 215), canvas.rgb(130, 140, 170), canvas.rgb(70, 80, 110))
SOL_C = canvas.rgb(255, 230, 90)
SOL_B = canvas.rgb(255, 180, 30)
LUA_C = canvas.rgb(240, 240, 220)
RAIO_C = canvas.rgb(255, 255, 160)
_part = {}                      # particulas da animacao (gotas, flocos), por chave


def _mistura(a, b, t):
    """Interpola duas cores RGB (tuplas) e devolve a cor do canvas."""
    return canvas.rgb(int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t), int(a[2] + (b[2] - a[2]) * t))


def ceu(cod, dia):
    """Degrade do fundo conforme o tempo e a hora: 240 linhas, uma cor cada."""
    if cod >= 51 or cod == 3:
        a, b = (30, 36, 52), (70, 80, 100)
    elif dia:
        a, b = (20, 60, 140), (70, 130, 210)
    else:
        a, b = (4, 6, 24), (20, 30, 70)
    for y in range(0, H, 4):
        c.rect(0, y, W, 4, _mistura(a, b, y / H), True)


def sol(x, y, s, f=None):
    """Sol com raios; com f (quadro) os raios giram e o halo pulsa."""
    ang = (f or 0) * 0.15
    halo = s + 3 + (int(2 * math.sin((f or 0) * 0.3)) if f is not None else 0)
    for i in range(8):
        a = ang + i * math.pi / 4
        r1, r2 = s + 4, s + 9 + (3 if i % 2 == 0 else 0)
        c.line(x + int(r1 * math.cos(a)), y + int(r1 * math.sin(a)),
               x + int(r2 * math.cos(a)), y + int(r2 * math.sin(a)), SOL_B)
    c.ellipse(x, y, halo, halo, SOL_B, True)
    c.ellipse(x, y, s, s, SOL_C, True)
    c.ellipse(x - s // 3, y - s // 3, s // 3, s // 3, canvas.rgb(255, 250, 200), True)


def lua(x, y, s, f=None):
    c.ellipse(x, y, s + 2, s + 2, canvas.rgb(90, 95, 120), True)
    c.ellipse(x, y, s, s, LUA_C, True)
    c.ellipse(x + s // 2, y - s // 3, s, s, FUNDO_ATUAL[0], True)
    if f is not None:                                   # estrelinhas piscando
        for i, (sx, sy) in enumerate(((-s - 8, -s), (s + 10, -s // 2), (-s, s + 8), (s + 4, s + 6))):
            if (f // 6 + i) % 3:
                c.pixel(x + sx, y + sy, BRANCO)


def nuvem(x, y, s, tons=NUV_CLARA, dx=0):
    """Nuvem com volume: sombra embaixo, corpo e brilho em cima. dx desloca (animacao)."""
    x += dx
    brilho, corpo, sombra = tons
    for cor, oy in ((sombra, 3), (corpo, 0)):
        c.ellipse(x, y + oy, s, s * 2 // 3, cor, True)
        c.ellipse(x - s * 2 // 3, y + s // 4 + oy, s * 2 // 3, s // 2, cor, True)
        c.ellipse(x + s * 2 // 3, y + s // 4 + oy, s * 2 // 3, s // 2, cor, True)
        c.rect(x - s, y + s // 4 + oy, 2 * s, s // 2 + 1, cor, True)
    c.ellipse(x - s // 4, y - s // 4, s // 2, s // 4, brilho, True)


def chuva(chave, x, y, s, f, n=8, cor=AZUL, forte=False):
    """Gotas caindo embaixo da nuvem: particulas guardadas por chave."""
    if f is None:
        for i in range(3):
            gx = x - s * 2 // 3 + i * (s * 2 // 3)
            c.line(gx, y, gx - s // 5, y + s // 2, cor)
        return
    p = _part.get(chave)
    if p is None:
        p = _part[chave] = [[random.randint(-s, s), random.randint(0, s), random.randint(3, 6)] for _ in range(n)]
    for g in p:
        c.line(x + g[0], y + g[1], x + g[0] - 1, y + g[1] + (6 if forte else 4), cor)
        g[1] += g[2] + (2 if forte else 0)
        if g[1] > s + 6:
            g[0], g[1] = random.randint(-s, s), 0


def neve(chave, x, y, s, f, n=8):
    if f is None:
        for i in range(3):
            gx = x - s * 2 // 3 + i * (s * 2 // 3)
            c.line(gx - 2, y + 3, gx + 2, y + 3, AZULC); c.line(gx, y + 1, gx, y + 5, AZULC)
        return
    p = _part.get(chave)
    if p is None:
        p = _part[chave] = [[random.randint(-s, s), random.randint(0, s), random.random() * 6.28] for _ in range(n)]
    for g in p:
        fx = x + g[0] + int(3 * math.sin(f * 0.2 + g[2]))
        c.rect(fx - 1, y + g[1] - 1, 3, 3, BRANCO, True)
        g[1] += 1
        if g[1] > s + 6:
            g[0], g[1] = random.randint(-s, s), 0


def nevoeiro(x, y, s, f):
    for i in range(4):
        d = int(6 * math.sin((f or 0) * 0.1 + i)) if f is not None else 0
        yy = y - s // 2 + i * (s // 2)
        c.rect(x - s + d, yy, 2 * s, 2, canvas.rgb(170, 175, 190) if i % 2 else canvas.rgb(120, 125, 140), True)


def raio(x, y, s, f):
    if f is not None and (f % 40) >= 6:               # relampago pisca de vez em quando
        return
    pts = [(x + s // 4, y), (x - s // 6, y + s // 2), (x + s // 8, y + s // 2), (x - s // 4, y + s)]
    for i in range(len(pts) - 1):
        c.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], RAIO_C)
        c.line(pts[i][0] + 1, pts[i][1], pts[i + 1][0] + 1, pts[i + 1][1], AMARELO)


FUNDO_ATUAL = [FUNDO]
_cache_txt = {}


def texto_grande(txt, x, y, cor, escala):
    """Como c.text2, mas o texto e desenhado uma vez num buffer pequeno e depois so copiado
    (blit com transparencia), o que deixa a animacao fluida."""
    import framebuf
    chave = (txt, cor, escala)
    fb = _cache_txt.get(chave)
    if fb is None:
        if len(_cache_txt) > 8:
            _cache_txt.clear()
        w, h = len(txt) * 8 * escala, 8 * escala
        fb = framebuf.FrameBuffer(bytearray(w * h * 2), w, h, framebuf.RGB565)
        fb.fill(0)
        mono = framebuf.FrameBuffer(bytearray(len(txt) * 8), len(txt) * 8, 8, framebuf.MONO_HLSB)
        mono.text(txt, 0, 0, 1)
        for yy in range(8):
            for xx in range(len(txt) * 8):
                if mono.pixel(xx, yy):
                    fb.rect(xx * escala, yy * escala, escala, escala, cor, True)
        _cache_txt[chave] = fb
    c.blit(fb, x, y, 0)


_fundo_nuvens = [[random.randint(0, W), random.randint(6, 40), random.randint(8, 14), random.random() * 0.6 + 0.3]
                 for _ in range(4)]


def nuvens_fundo(f, dia, chuva):
    """Nuvens pequenas deslizando pelo ceu, atras do relogio (sempre em movimento)."""
    tons = NUV_ESCURA if chuva else (NUV_CLARA if dia else NUV_NOITE)
    for n in _fundo_nuvens:
        n[0] += n[3]
        if n[0] > W + 30:
            n[0], n[1], n[2] = -30, random.randint(6, 40), random.randint(8, 14)
        nuvem(int(n[0]), n[1], n[2], tons)


def icone(cod, x, y, s, dia=1, f=None):
    """Icone do codigo WMO, centrado em (x, y), tamanho s. f = numero do quadro (None = estatico)."""
    k = 'a%d' % s
    desl = int(6 * math.sin(f * 0.12)) if f is not None else 0          # nuvem balancando
    tons = NUV_CLARA if dia else NUV_NOITE
    if cod in (0, 1):
        (sol if dia else lua)(x, y, s, f)
    elif cod == 2:
        (sol if dia else lua)(x - s // 2, y - s // 2, s * 2 // 3, f)
        nuvem(x + s // 4, y + s // 3, s, tons, desl)
    elif cod == 3:
        nuvem(x - s // 3, y - s // 3, s, NUV_ESCURA, -desl)
        nuvem(x + s // 4, y + s // 3, s, tons, desl)
    elif cod in (45, 48):
        nevoeiro(x, y, s, f)
    elif 51 <= cod <= 67 or 80 <= cod <= 82:
        forte = cod in (65, 67, 82)
        nuvem(x, y - s // 3, s, NUV_ESCURA if cod >= 63 else tons, desl)
        chuva(k, x, y + s // 3, s, f, 10 if forte else 6, AZULC if cod < 61 else AZUL, forte)
    elif 71 <= cod <= 77 or cod in (85, 86):
        nuvem(x, y - s // 3, s, tons, desl)
        neve(k, x, y + s // 3, s, f)
    elif cod >= 95:
        nuvem(x, y - s // 3, s, NUV_ESCURA, desl)
        chuva(k, x, y + s // 3, s, f, 8, AZUL, True)
        raio(x, y + s // 4, s, f)
    else:
        nuvem(x, y, s, tons, desl)


def descricao(cod):
    return {0: 'ceu limpo', 1: 'quase limpo', 2: 'parc. nublado', 3: 'nublado', 45: 'nevoeiro', 48: 'nevoeiro',
            51: 'garoa', 53: 'garoa', 55: 'garoa forte', 61: 'chuva fraca', 63: 'chuva', 65: 'chuva forte',
            71: 'neve', 73: 'neve', 75: 'neve forte', 80: 'pancadas', 81: 'pancadas', 82: 'pancadas fortes',
            95: 'tempestade', 96: 'tempestade', 99: 'tempestade'}.get(cod, 'cod %d' % cod)


def cor_temp(t):
    if t >= 32: return VERM
    if t >= 26: return LARANJA
    if t >= 18: return AMARELO
    if t >= 10: return VERDE
    return AZULC


# ---------------- tela ----------------
_bat = {'pct': None, 'f': -1000}


def bateria_canto(f):
    """Icone de pilha + porcentagem no canto superior direito (le o bateria.py a cada ~30 s)."""
    if f is None or f - _bat['f'] > 300 or _bat['pct'] is None:
        _bat['f'] = f or 0
        try:
            import bateria
            _bat['pct'] = bateria.pct()
        except Exception:
            _bat['pct'] = None
    p = _bat['pct']
    if p is None:
        return
    x, y, w, h = W - 36, 10, 22, 10
    cor = VERDE if p > 40 else (AMARELO if p > 15 else VERM)
    c.rect(x, y, w, h, BRANCO)                         # contorno
    c.rect(x + w, y + 3, 2, h - 6, BRANCO, True)       # polo
    n = (w - 4) * p // 100
    if n > 0:
        c.rect(x + 2, y + 2, n, h - 4, cor, True)
    txt = '%d%%' % p
    c.text(txt, x - len(txt) * 8 - 4, y + 1, BRANCO)


def desenhar(hora_ok, rodape='C cidade  R atualiza  Esc sai', f=None):
    if dados['ok']:
        ceu(dados['cod'], dados['dia'])
        FUNDO_ATUAL[0] = canvas.rgb(30, 36, 52) if (dados['cod'] >= 51 or dados['cod'] == 3) else (canvas.rgb(20, 60, 140) if dados['dia'] else canvas.rgb(4, 6, 24))
    else:
        c.fill(FUNDO)
        FUNDO_ATUAL[0] = FUNDO
    if dados['ok']:
        nuvens_fundo(f, dados['dia'], dados['cod'] >= 51 or dados['cod'] == 3)
    t = time.localtime(time.time() + cfg.get('fuso', -4) * 3600)
    # relogio grande (fonte 8x8 x5 = 40 px) no canto superior esquerdo, em cache
    texto_grande('%02d:%02d' % (t[3], t[4]), 8, 10, BRANCO, 5)
    texto_grande('%02d' % t[5], 215, 34, canvas.rgb(200, 210, 230), 2)
    import relogio
    data = '%s, %d %s %d' % (DIAS[t[6]], t[2], MESES[t[1] - 1], t[0])
    if not (hora_ok or relogio.confiavel()):
        data = data + ' (aprox.)' if relogio.valida() else 'relogio nao acertado (sem rede)'
    c.text(data, 8, 56, canvas.rgb(200, 225, 255))
    c.text(ui.sem_acento(cfg.get('cidade', ''))[:38], 8, 68, canvas.rgb(200, 210, 230))
    c.hline(8, 80, 304, canvas.rgb(120, 140, 180))
    if dados['ok']:
        # tempo agora: icone grande + temperatura + umidade
        icone(dados['cod'], 50, 122, 22, dados['dia'], f)
        texto_grande('%.0f' % dados['temp'], 100, 96, cor_temp(dados['temp']), 4)
        texto_grande('C', 170, 96, cor_temp(dados['temp']), 2)
        c.text(descricao(dados['cod']), 100, 132, BRANCO)
        c.text('sensacao %.0f C' % dados['sens'], 100, 144, canvas.rgb(210, 215, 230))
        c.text('umidade', 215, 96, canvas.rgb(210, 215, 230))
        texto_grande('%d%%' % dados['umid'], 215, 106, AZULC, 2)
        c.text('vento %.0f km/h' % dados['vento'], 215, 132, canvas.rgb(210, 215, 230))
        c.hline(8, 158, 304, canvas.rgb(120, 140, 180))
        # previsao: 4 dias
        for i, (dia, cod, tmax, tmin, prob) in enumerate(dados['dias'][:4]):
            x = 8 + i * 78
            try:
                y_, m_, d_ = (int(v) for v in dia.split('-'))
                wd = time.localtime(time.mktime((y_, m_, d_, 12, 0, 0, 0, 0)))[6]
                rot = 'hoje' if i == 0 else DIAS[wd]
            except Exception:
                rot = dia[5:]
            c.text(rot, x + 4, 165, BRANCO)
            icone(cod, x + 36, 192, 10)
            c.text('%.0f/%.0f' % (tmax, tmin), x + 4, 212, cor_temp(tmax))
            c.text('%d%%' % prob, x + 4, 224, AZULC)
            c.vline(x + 72, 162, 72, canvas.rgb(120, 140, 180))
    else:
        c.text('Sem previsao.', 8, 100, CINZA)
        if dados['erro']:
            c.text(dados['erro'][:38], 8, 112, VERM)
        c.text('R atualiza   C troca a cidade', 8, 136, CINZA)
    c.text(rodape, 8, 232, canvas.rgb(120, 140, 180))
    bateria_canto(f)
    c.show()


def run(protetor=False):
    """protetor=True: aberto pelo menu depois de um tempo sem teclas; qualquer tecla volta."""
    global c
    ler_cfg()
    if 'lat' not in cfg:
        if protetor:
            cfg.update({'cidade': 'Coari, Amazonas', 'lat': -4.085, 'lon': -63.141, 'fuso': -4})
        elif not escolher_cidade():
            return
    import espera
    log = espera.abrir('Tempo', 'Ligando o Wi-Fi')
    rede = conectar(log, silencioso=protetor)
    import relogio
    hora_ok = relogio.confiavel()        # RTC externo ou NTP feito no boot
    if rede:
        log('Acertando o relogio (NTP)...')
        hora_ok = acertar_relogio()
        log('Buscando previsao para ' + cfg['cidade'][:20] + '...')
        buscar()
    c = canvas.Canvas()
    quadro = 0
    try:
        while True:
            if ui.key_available():
                k = ui.getkey()
                if k == 'esc' or protetor:
                    return
                if k in ('c', 'C'):
                    if escolher_cidade():
                        espera.abrir('Tempo', 'Buscando previsao para ' + cfg['cidade'][:20])
                        buscar()
                elif k in ('r', 'R') and rede:
                    m = espera.mini()
                    buscar()
                    m.fim()
            if rede and dados['quando'] is not None and time.ticks_diff(time.ticks_ms(), dados['quando']) > ATUALIZA_MS:
                buscar()
            quadro += 1
            desenhar(hora_ok, 'qualquer tecla volta ao menu' if protetor else 'C cidade  R atualiza  Esc sai', quadro)
            time.sleep_ms(10)
    finally:
        c = None
        ui.flush_keys()