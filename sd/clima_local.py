# wifi.py — conecta no Wi-Fi, acerta o relógio pela internet e mostra a previsão do tempo
# Edite SSID e SENHA abaixo. Depois: Executar no menu Arquivos.
# Usa a API gratuita open-meteo.com (sem cadastro) e NTP para a hora.

SSID = 'Name'
SENHA = '*****'
CIDADE = 'Brasilia'
LAT, LON = -15.7939, -47.8828              # troque pela sua cidade (latitude, longitude)
FUSO = -3                         # horas em relação ao UTC

import network, time, ui, term

T = term.LCD
log_linha = [0]


def log(msg):
    ui.text(0, log_linha[0], ui.pad(msg, ui.COLS))
    log_linha[0] += 1


def conectar():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if wlan.isconnected():
        return wlan
    log('Conectando em ' + SSID + '...')
    wlan.connect(SSID, SENHA)
    for i in range(20):                      # até 10 s
        if wlan.isconnected():
            break
        ui.text(0, log_linha[0], '.' * (i + 1))
        time.sleep_ms(500)
    log_linha[0] += 1
    if not wlan.isconnected():
        log('Falhou. Confira SSID/senha.')
        return None
    ip = wlan.ifconfig()[0]
    log('Conectado! IP ' + ip)
    return wlan


def acertar_relogio():
    try:
        import ntptime
        ntptime.settime()
        t = time.localtime(time.time() + FUSO * 3600)
        log('Hora: %02d:%02d  %02d/%02d/%d' % (t[3], t[4], t[2], t[1], t[0]))
    except Exception as e:
        log('NTP falhou: ' + str(e))


def tempo():
    try:
        import urequests as requests
    except ImportError:
        import requests
    url = ('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s'
           '&current=temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code'
           '&daily=temperature_2m_max,temperature_2m_min&timezone=auto&forecast_days=1') % (LAT, LON)
    log('Buscando previsao...')
    try:
        r = requests.get(url)
        j = r.json()
        r.close()
    except Exception as e:
        log('Erro na requisicao: ' + str(e))
        return
    c = j['current']
    dia = j['daily']
    codigos = {0: 'ceu limpo', 1: 'quase limpo', 2: 'parc. nublado', 3: 'nublado',
               45: 'nevoeiro', 51: 'garoa', 61: 'chuva fraca', 63: 'chuva', 65: 'chuva forte',
               80: 'pancadas', 95: 'tempestade'}
    desc = codigos.get(c['weather_code'], 'cod %d' % c['weather_code'])
    log('')
    log(CIDADE + ': ' + desc)
    # temperatura em destaque, fonte dobrada
    T.text(ui.X0, ui.Y0 + log_linha[0] * 8, '%.0f C' % c['temperature_2m'], ui.FG, ui.BG, 2)
    log_linha[0] += 2
    log('Min %.0f  Max %.0f' % (dia['temperature_2m_min'][0], dia['temperature_2m_max'][0]))
    log('Umidade %d%%   Vento %.0f km/h' % (c['relative_humidity_2m'], c['wind_speed_10m']))


ui.screen('Wi-Fi + tempo', 'Enter volta', right='')
wlan = conectar()
if wlan:
    acertar_relogio()
    tempo()
    log('')
    log('Redes proximas:')
    try:
        for rede in sorted(wlan.scan(), key=lambda r: -r[3])[:5]:
            log('  %-20s %d dBm' % (rede[0].decode()[:20], rede[3]))
    except Exception:
        pass

while ui.getkey() not in ('enter', 'esc'):
    pass