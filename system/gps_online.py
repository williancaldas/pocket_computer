# Mirim - GPS Bike: o que usa rede. Tudo e opcional: sem sinal, o app segue offline.
#
#   rede(cfg)        conecta no hotspot do celular (gps.json) ou, se ele nao estiver por perto, no wifi.json
#   agps(g, cfg)     A-GPS: o fix sai em segundos em vez de minutos.
#                    - com token AssistNow (u-blox, gratis): baixa efemerides/almanaque e manda ao modulo
#                    - sem token ou sem internet: manda so a hora (RTC/NTP) e a posicao aproximada
#   buscar(...)      destino pelo nome: pontos marcados, ruas do mapa (offline) e lugares do OpenStreetMap
#                    (Nominatim, com internet)
#   clima(...)       vento, rajada e chuva das proximas 2 h (Open-Meteo); fica guardado no gps.json
#   elevacao(...)    altitude de ate 100 pontos da rota (Open-Meteo): o perfil de subidas
#   receber(cfg)     liga o servidor web para o celular montar a rota no mapa e mandar para o Mirim;
#                    funciona sem internet (hotspot do celular ou a rede propria "Mirim")
#
# O A-GPS pela UART precisa do fio TX do Mirim -> RX do modulo (Configurar o GPS > Pino TX). No I2C nao.
import time
import struct
import json
import ui

ASSIST = ('online-live1.services.u-blox.com', 'online-live2.services.u-blox.com')
NOMINATIM = 'nominatim.openstreetmap.org'
METEO = 'api.open-meteo.com'
CLIMA_VALE_S = 3 * 3600      # o vento guardado vale por 3 horas
_falhou = [None]             # ticks da ultima vez que nenhuma rede conectou (nao tenta de novo logo em seguida)
GPS_EPOCA = 315964800        # 1980-01-06 em segundos Unix
SALTO = 18                   # segundos de salto GPS - UTC (desde 2017)


# ---------------- rede ----------------
def redes(cfg):
    """Redes a tentar, na ordem: hotspot do celular, depois a do wifi.json."""
    out = []
    if cfg.get('hotspot_ssid'):
        out.append({'ssid': cfg['hotspot_ssid'], 'senha': cfg.get('hotspot_senha', ''), 'celular': True})
    try:
        import relogio
        w = relogio._wifi()
    except Exception:
        w = None
    if w and w.get('ssid') and not any(r['ssid'] == w['ssid'] for r in out):
        out.append({'ssid': w['ssid'], 'senha': w.get('senha', '')})
    return out


def conectado():
    try:
        import network
        sta = network.WLAN(network.STA_IF)
        return sta.active() and sta.isconnected()
    except Exception:
        return False


def rede(cfg, aviso=None, tempo_s=15):
    """Conecta na primeira rede salva que estiver no ar. Devolve '' ou o motivo da falha. Esc cancela."""
    import network
    aviso = aviso or (lambda s: None)
    sta = network.WLAN(network.STA_IF)
    sta.active(True)
    if sta.isconnected():
        return ''
    lista = redes(cfg)
    if not lista:
        return 'nenhuma rede salva (wifi.json ou hotspot)'
    try:
        aviso('procurando redes...')
        vistas = set(r[0].decode('utf-8', 'replace') for r in sta.scan())
    except Exception:
        vistas = None
    import relogio
    erros = []
    for r in lista:
        if vistas is not None and r['ssid'] not in vistas:
            erros.append(r['ssid'][:14] + ' fora do alcance')
            continue
        aviso('conectando em ' + r['ssid'] + (' (celular)' if r.get('celular') else ''))
        e = relogio.conectar_sta(sta, r['ssid'], r['senha'])
        if e:
            erros.append(e[:20])
            continue
        t = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), t) < tempo_s * 1000:
            if sta.isconnected():
                return ''
            time.sleep_ms(250)
            if ui.key_available() and ui.getkey() == 'esc':
                return 'cancelado'
        erros.append(r['ssid'][:14] + ' nao conectou')
    return '; '.join(erros)


def desligar():
    try:
        import network
        network.WLAN(network.STA_IF).active(False)
    except Exception:
        pass


# ---------------- A-GPS ----------------
def _ubx(cls, mid, payload):
    m = bytes((cls, mid, len(payload) & 255, len(payload) >> 8)) + payload
    a = b = 0
    for x in m:
        a = (a + x) & 255
        b = (b + a) & 255
    return b'\xb5\x62' + m + bytes((a, b))


def _dias(a, m, d):
    """Dias desde 1970-01-01 (calendario civil)."""
    a -= m <= 2
    era = (a if a >= 0 else a - 399) // 400
    yoe = a - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    return era * 146097 + yoe * 365 + yoe // 4 - yoe // 100 + doy - 719468


def hora_utc():
    """(ano, mes, dia, h, m, s) UTC se o relogio for confiavel (RTC ou NTP); senao None."""
    try:
        import relogio
        if not relogio.confiavel():
            return None
    except Exception:
        return None
    t = time.gmtime() if hasattr(time, 'gmtime') else time.localtime()
    return t[:6] if t[0] >= 2024 else None


def ini(chip, lat, lon, acc_m, utc):
    """Mensagens de 'partida quente' sem internet: posicao aproximada e hora."""
    lat7, lon7 = int(lat * 1e7), int(lon * 1e7)
    acc = min(int(acc_m * 100), 0xFFFFFFFF)
    if chip == 'u6':                                        # u-blox 6/7: UBX-AID-INI
        flags = 0x01 | 0x20 | 0x40                          # posicao valida, em lat/lon, sem altitude
        wn = tow = 0
        if utc:
            g = _dias(*utc[:3]) * 86400 + utc[3] * 3600 + utc[4] * 60 + utc[5] - GPS_EPOCA + SALTO
            wn, tow = g // 604800, (g % 604800) * 1000
            flags |= 0x02
        p = struct.pack('<iiiIHHIiIIiII', lat7, lon7, 0, acc, 0, wn, tow, 0, 2000, 0, 0, 0, flags)
        return _ubx(0x0B, 0x01, p)
    out = _ubx(0x13, 0x40, struct.pack('<BBxxiiiI', 0x01, 0, lat7, lon7, 0, acc))       # MGA-INI-POS_LLH
    if utc:
        out += _ubx(0x13, 0x40, struct.pack('<BBBbHBBBBBxIHxxI', 0x10, 0, 0, SALTO, utc[0], utc[1], utc[2],
                                            utc[3], utc[4], utc[5], 0, 2, 0))           # MGA-INI-TIME_UTC
    return out


def assistnow(token, chip, lat, lon, acc_m, aviso=None):
    """Baixa os dados do AssistNow Online (mensagens UBX prontas para o modulo)."""
    import mapas
    if chip == 'u6':
        q = 'token=%s;gnss=gps;datatype=eph,alm,aux,pos;format=aid' % token
    else:
        q = 'token=%s;gnss=gps,gal;datatype=eph,alm,aux,pos' % token
    q += ';lat=%.4f;lon=%.4f;pacc=%d' % (lat, lon, max(1000, int(acc_m)))
    erros = []
    for host in ASSIST:
        if aviso:
            aviso('AssistNow: ' + host.split('.')[0])
        try:
            d = mapas.pegar(host, '/GetOnlineData.ashx?' + q, 40000, 15)
        except Exception as e:
            erros.append(str(e)[:24])
            continue
        if d[:2] == b'\xb5\x62':
            return d
        erros.append(d[:40].decode('utf-8', 'replace').strip() or 'resposta vazia')
    raise OSError('; '.join(erros))


def mensagens(d):
    """Corta um fluxo UBX em mensagens inteiras (descarta lixo no meio)."""
    out = []
    i = 0
    while i + 8 <= len(d):
        if d[i] != 0xB5 or d[i + 1] != 0x62:
            i += 1
            continue
        n = d[i + 4] | (d[i + 5] << 8)
        if i + 8 + n > len(d):
            break
        out.append(bytes(d[i:i + 8 + n]))
        i += 8 + n
    return out


def agps(g, cfg, proj=None, aviso=None, usar_rede=True):
    """Prepara o modulo para um fix rapido. Devolve um resumo curto do que foi feito."""
    aviso = aviso or (lambda s: None)
    chip = g.chip(cfg)
    aviso('chip: ' + ('NEO-6 (AID)' if chip == 'u6' else 'M8/M10 (MGA)'))
    pos, acc = cfg.get('ult_pos'), 30000.0
    if pos:
        pos, acc = (pos[0], pos[1]), 5000.0                  # ultimo fix: a bike nao foi longe
    elif proj:
        pos = (proj.lat0, proj.lon0)                         # centro do mapa
    if not pos:
        return 'sem posicao aproximada'
    liguei = False
    if usar_rede and not conectado() and not _recente():
        e = rede(cfg, aviso, 10)
        if e:
            aviso('sem internet: ' + e[:28])
            _falhou[0] = time.ticks_ms()
        else:
            liguei = True
    online = conectado()
    if online:
        try:
            import relogio
            if not relogio.confiavel():
                aviso('acertando a hora (NTP)...')
                relogio.ntp()
        except Exception:
            pass
    utc = hora_utc()
    resumo = []
    dados = b''
    tok = (cfg.get('agps_token') or '').strip()
    if online and tok:
        try:
            dados = assistnow(tok, chip, pos[0], pos[1], acc, aviso)
            resumo.append('AssistNow %d KB' % (len(dados) // 1024 or 1))
        except Exception as e:
            aviso('AssistNow falhou: ' + str(e)[:24])
    if online and cfg.get('vento', True):
        try:
            aviso('vento e chuva (Open-Meteo)...')
            guardar_clima(cfg, clima(pos[0], pos[1]))
        except Exception as e:
            aviso('clima falhou: ' + str(e)[:26])
    if liguei:
        desligar()                                           # economiza bateria no passeio
    msgs = [ini(chip, pos[0], pos[1], acc, utc)] + mensagens(dados)
    aviso('enviando ao modulo (%d mensagens)...' % len(msgs))
    try:
        n = g.enviar(msgs)
    except OSError as e:
        return 'nao enviou: ' + str(e)[:24]
    if not n:
        return 'sem fio TX para o modulo'
    resumo.insert(0, 'posicao' + (' e hora' if utc else ''))
    return ' + '.join(resumo)


# ---------------- vento, chuva e altitude ----------------
def clima(lat, lon):
    """{'v': km/h, 'dir': graus de onde vem, 'raj', 'temp', 'chuva_min': minutos ate chover ou None, 'prob', 't'}"""
    import mapas
    c = ('/v1/forecast?latitude=%.4f&longitude=%.4f&current=wind_speed_10m,wind_direction_10m,wind_gusts_10m,'
         'temperature_2m,precipitation&minutely_15=precipitation&forecast_minutely_15=8'
         '&hourly=precipitation_probability&forecast_hours=3&timezone=UTC') % (lat, lon)
    j = json.loads(mapas.pegar(METEO, c, 16000, 15))
    cu = j['current']
    chuva = None
    for i, mm in enumerate(j.get('minutely_15', {}).get('precipitation') or []):
        if mm is not None and mm >= 0.2:
            chuva = i * 15
            break
    prob = max([p for p in (j.get('hourly', {}).get('precipitation_probability') or [0]) if p is not None] or [0])
    return {'v': round(cu['wind_speed_10m']), 'dir': cu['wind_direction_10m'], 'raj': round(cu.get('wind_gusts_10m') or 0),
            'temp': cu.get('temperature_2m'), 'chuva_min': chuva, 'prob': prob, 't': time.time()}


def _recente():
    return _falhou[0] is not None and time.ticks_diff(time.ticks_ms(), _falhou[0]) < 120000


def atualizar_clima(cfg, pos, aviso=None):
    """Busca o vento se o guardado estiver velho. Conecta so se precisar e desliga depois."""
    aviso = aviso or (lambda s: None)
    if not pos or clima_valido(cfg) or _recente():
        return
    liguei = False
    if not conectado():
        e = rede(cfg, aviso, 10)
        if e:
            aviso('vento: sem internet')
            _falhou[0] = time.ticks_ms()
            return
        liguei = True
    try:
        aviso('vento e chuva (Open-Meteo)...')
        guardar_clima(cfg, clima(pos[0], pos[1]))
    except Exception as ex:
        aviso('clima falhou: ' + str(ex)[:26])
    if liguei:
        desligar()


def guardar_clima(cfg, c):
    import gps
    cfg['clima'] = c
    c2 = gps.ler_cfg()
    c2['clima'] = c
    gps.salvar_cfg(c2)


def clima_valido(cfg):
    c = cfg.get('clima')
    if not c:
        return None
    idade = time.time() - c.get('t', 0)
    return c if 0 <= idade < CLIMA_VALE_S else None


def vento_relativo(c, rumo):
    """('contra' | 'favor' | 'lado', km/h): o vento em relacao a direcao da bike."""
    import math
    comp = c['v'] * math.cos(math.radians(c['dir'] - rumo))      # >0: vem de frente
    if comp > 0.35 * c['v']:
        return 'contra', c['v']
    if comp < -0.35 * c['v']:
        return 'favor', c['v']
    return 'lado', c['v']


def elevacao(pontos):
    """Altitudes (m) de ate 100 pontos [(lat, lon)]."""
    import mapas
    pts = pontos[:100]
    c = '/v1/elevation?latitude=%s&longitude=%s' % (','.join('%.5f' % p[0] for p in pts),
                                                    ','.join('%.5f' % p[1] for p in pts))
    return json.loads(mapas.pegar(METEO, c, 8000, 15))['elevation']


def perfil(rota, n=80):
    """Amostra a rota (dict com 'pontos') a cada trecho igual: (distancias em m, [(lat, lon)])."""
    import math
    p = rota['pontos']
    acc = [0.0]
    for i in range(1, len(p)):
        dy = (p[i][0] - p[i - 1][0]) * 110540
        dx = (p[i][1] - p[i - 1][1]) * 111320 * math.cos(math.radians(p[i][0]))
        acc.append(acc[-1] + math.sqrt(dx * dx + dy * dy))
    total = acc[-1] or 1.0
    n = max(2, min(100, n))
    ds, ll = [], []
    k = 0
    for j in range(n):
        d = total * j / (n - 1)
        while k < len(p) - 2 and acc[k + 1] < d:
            k += 1
        f = (d - acc[k]) / ((acc[k + 1] - acc[k]) or 1.0)
        ds.append(round(d))
        ll.append((p[k][0] + (p[k + 1][0] - p[k][0]) * f, p[k][1] + (p[k + 1][1] - p[k][1]) * f))
    return ds, ll


def subidas(alt_d, alt):
    """(sobe m, desce m, rampa maxima %) com um pouco de suavizacao contra o ruido do modelo de terreno."""
    sobe = desce = 0.0
    rampa = 0.0
    for i in range(1, len(alt)):
        dz = alt[i] - alt[i - 1]
        if dz > 0:
            sobe += dz
        else:
            desce -= dz
        dd = alt_d[i] - alt_d[i - 1]
        if dd >= 40:
            rampa = max(rampa, dz / dd * 100)
    return int(sobe + 0.5), int(desce + 0.5), round(rampa, 1)


# ---------------- busca de destino ----------------
def _caixa(cfg, pasta):
    """(lat_s, lon_o, lat_n, lon_l) do mapa ativo, do .info.json."""
    try:
        with open(pasta + '/' + cfg['mapa'] + '.info.json') as f:
            b = json.load(f).get('bbox')
        return tuple(b) if b and len(b) == 4 else None
    except (OSError, ValueError, KeyError):
        return None


def nominatim(q, caixa, limite=6):
    """Lugares do OpenStreetMap dentro do mapa: [(nome, lat, lon)]."""
    import mapas
    c = '/search?format=jsonv2&accept-language=pt-BR&limit=%d&q=%s' % (limite, mapas._url(q))
    if caixa:
        c += '&bounded=1&viewbox=%.5f,%.5f,%.5f,%.5f' % (caixa[1], caixa[2], caixa[3], caixa[0])
    d = json.loads(mapas.pegar(NOMINATIM, c, 48000, 15))
    out = []
    for r in d:
        nome = r.get('name') or r.get('display_name', '')
        extra = r.get('display_name', '').split(',')
        if len(extra) > 1 and extra[1].strip() and extra[1].strip() != nome:
            nome += ', ' + extra[1].strip()
        out.append((mapas.sem_acento(nome)[:40], float(r['lat']), float(r['lon'])))
    return out


def locais(q, cfg, pasta, perto=None):
    """Busca sem internet: pontos marcados e ruas do mapa. [(tipo, nome, lat, lon)]."""
    import mapas
    import gps
    qq = mapas.sem_acento(q).lower().strip()
    out = []
    for p in gps.ler_pontos():
        if 'lat' in p and qq in mapas.sem_acento(p.get('nome', '')).lower():
            out.append(('ponto', p.get('nome', ''), p['lat'], p['lon']))
    try:
        for nome, la, lo in mapas.ruas(pasta + '/' + cfg['mapa'] + '.map', q, 8, perto):
            out.append(('rua', nome, la, lo))
    except OSError:
        pass
    return out


def buscar(cfg, pasta, mapa, perto_ll=None):
    """Tela de busca. Devolve (nome, lat, lon) ou None."""
    q = ui.prompt('Ir para...', 'Destino: ponto marcado, rua ou lugar', cfg.get('ultima_busca', ''))
    if not q or not q.strip():
        return None
    q = q.strip()
    cfg['ultima_busca'] = q
    perto = mapa.proj.xy(*perto_ll) if (mapa and perto_ll) else None
    res = locais(q, cfg, pasta, perto)
    online_feito = False
    while True:
        import telas as TL
        cores = {'ponto': TL.T_VERDE, 'rua': TL.T_LARANJA, 'web': TL.T_AMARELO}
        itens = []
        for tipo, nome, la, lo in res:
            dist = ''
            if mapa:
                x, y = mapa.proj.xy(la, lo)
                bx, by = perto or (0.0, 0.0)
                m = ((x - bx) ** 2 + (y - by) ** 2) ** 0.5
                dist = '%.1f km' % (m / 1000) if m >= 1000 else '%d m' % m
            seg = [(0, {'ponto': '*', 'rua': '=', 'web': '@'}[tipo], cores[tipo]),
                   (2, TL.txt(nome)[:ui.COLS - 3 - (len(dist) + 1 if dist else 0)], TL.T_BRANCO)]
            if dist:
                seg.append((ui.COLS - 1 - len(dist), dist, TL.T_CINZA))
            itens.append([seg])
        if not online_feito:
            itens.append([[(0, '@', TL.T_AMARELO), (2, 'Buscar "%s" na internet' % q[:18], TL.T_CLARO)]])
        itens.append([[(2, 'Nova busca', TL.T_CLARO)]])
        i = TL.escolher('Destino: ' + q[:24], itens,
                        cab=[('* ponto  = rua do mapa  @ internet', TL.T_CINZA)] if res else
                        [('Nada no mapa com "%s"' % q[:20], TL.T_AMARELO)])
        if i is None:
            return None
        if i == len(itens) - 1:
            return buscar(cfg, pasta, mapa, perto_ll)
        if i < len(res):
            return res[i][1], res[i][2], res[i][3]
        online_feito = True                                 # "buscar na internet"
        import espera
        aviso = espera.abrir('Ir para...', 'Ligando o Wi-Fi', 'Esc cancela a conexao').escreve
        e = rede(cfg, aviso, 10)
        if e:
            TL.erro('Ir para...', 'Sem internet', e, ['Salve o hotspot do celular em "Configurar o GPS".'])
            continue
        aviso('perguntando ao OpenStreetMap')
        try:
            web = nominatim(q, _caixa(cfg, pasta))
        except Exception as ex:
            TL.erro('Ir para...', 'A busca falhou', ex)
            continue
        if not web:
            TL.aviso('Ir para...', [('Nada com "%s"' % q[:24], TL.T_AMARELO),
                                    'dentro do mapa ' + cfg.get('mapa', '') + '.'])
        res = [('web', n, la, lo) for n, la, lo in web] + res


# ---------------- receber rota do celular ----------------
def receber(cfg):
    """Liga o servidor web ate o celular salvar uma rota com "usar no Mirim". Devolve o nome dela ou None."""
    import network
    import asyncio
    import telas as TL
    import espera
    aviso = espera.abrir('Receber rota do celular', 'Ligando o Wi-Fi', 'Esc cancela a conexao').escreve

    import web
    e = rede(cfg, aviso, 12) if redes(cfg) else 'sem rede salva'
    sta = network.WLAN(network.STA_IF)
    if not e and sta.isconnected():
        ip = sta.ifconfig()[0]
        try:
            como = 'a rede ' + sta.config('essid')
        except Exception:
            como = 'a mesma rede Wi-Fi do Mirim'
    else:
        aviso('sem rede: criando a rede propria')
        ip, como = web.conectar(None, True)
        como = 'Wi-Fi "%s" senha %s' % (web.AP_NOME, web.AP_SENHA)
    if not web.app.url_map:
        web.registrar_rotas()
    import web_gps
    recebida = [None]

    def chegou(nome):                        # lista nao tem __setitem__ no MicroPython
        recebida[0] = nome
    web_gps.AO_SALVAR = chegou
    url = 'http://%s/gps/mapa?m=%s' % (ip, cfg.get('mapa', ''))

    def tela():
        ui.screen('Receber rota do celular', 'Esc cancela')
        TL.linha(0, '1. No celular, entre em', TL.T_CINZA)
        TL.linha(1, como, TL.T_BRANCO)
        TL.linha(3, '2. Abra no navegador', TL.T_CINZA)
        TL.linha(4, url[:ui.COLS], TL.T_AMARELO)
        if len(url) > ui.COLS:
            TL.linha(5, url[ui.COLS:], TL.T_AMARELO)
        TL.linha(7, '3. Toque o destino no mapa (ou busque),', TL.T_CINZA)
        TL.linha(8, '   marque "usar no Mirim" e salve.', TL.T_CINZA)
        TL.linha(10, 'A rota abre aqui sozinha.', TL.T_VERDE)
    tela()
    import acesso
    porteiro = acesso.Porteiro(tela)                         # celular novo: o pedido de acesso aparece aqui

    async def vigia():
        while True:
            if recebida[0]:
                await asyncio.sleep_ms(1500)                 # deixa a resposta chegar no celular
                web.app.shutdown()
                return
            if not porteiro.olha() and ui.key_available() and ui.getkey() == 'esc':
                web.app.shutdown()
                return
            await asyncio.sleep_ms(150)

    async def principal():
        t = asyncio.create_task(vigia())
        try:
            await web.app.start_server(port=web.PORTA)
        finally:
            t.cancel()

    try:
        asyncio.run(principal())
    except Exception as ex:
        TL.erro('Receber rota do celular', 'Erro no servidor', ex)
    finally:
        web_gps.AO_SALVAR = None
        try:
            asyncio.new_event_loop()
        except Exception:
            pass
    return recebida[0]
