# bateria.py — porcentagem da bateria, temperatura e USB
#
# Dois jeitos de ligar (o modulo detecta sozinho qual esta em uso):
#
# A) Pinos analogicos do proprio XIAO (sem modulo extra), com o audio removido:
#    PIN_BAT = 2  (D1):  BAT+ --100k-- D1 --100k-- GND          (tensao da bateria / 2)
#    PIN_NTC = 1  (D0):  fio AMARELO da bateria -> D0, com 10k entre D0 e 3V3
#                        (so se o CS do cartao SD for movido de D0 para D6: storage.SD_CS = 43)
#    PIN_NTC = None quando o D0 continua com o cartao: a temperatura vem do sensor interno do chip.
#
# B) ADS1115 no I2C (endereco 0x48, ADDR no GND): VDD 3V3, SDA D5, SCL D4
#    A0 = divisor da bateria, A1 = NTC com 10k para 3V3, A2 = divisor do pino 5V (detecta USB)
#    Para usar: PIN_BAT = None.
#
# Ajuste as constantes conforme os resistores e o NTC da sua bateria.

import time
import term as T

PIN_BAT = 1               # GPIO do divisor da bateria (D0 = 1, placa face simples); None = usar ADS1115
PIN_NTC = 2               # GPIO do NTC (D1 = 2, placa face simples); None = sem NTC no pino
ADDR = 0x48
DIV = 2.0                 # fator do divisor da bateria (100k/100k = 2)
DIV_USB = 2.0             # fator do divisor do 5V (A2); None = nao ligado
NTC_R25 = 10_000.0        # resistencia do NTC a 25 C (10k e o mais comum; alguns sao 47k/100k)
NTC_B = 3435.0            # constante B do NTC (3380-3950; 3435 e comum em baterias de celular)
R_PULLUP = 10_000.0       # resistor entre A1 e 3V3
VREF = 3.3
NTC_SOLTO_V = 3.05        # acima disso o NTC esta solto (so o pull-up puxa o pino; o 3V3 real fica em ~3,2 V).
                          # Com 10k de pull-up, 3,05 V so aconteceria abaixo de -20 C.
INTERVALO_MS = 10_000     # cache: nao le o ADC mais que uma vez a cada 10 s

# tensao em vazio -> porcentagem (celula Li-ion/Li-Po tipica)
_TABELA = ((4.20, 100), (4.10, 90), (4.00, 78), (3.92, 68), (3.85, 55), (3.79, 42),
           (3.73, 30), (3.68, 20), (3.62, 12), (3.55, 6), (3.45, 2), (3.30, 0))

_cache = {'t': None, 'v': None, 'temp': None, 'usb': None, 'ok': False}
_presente = None


def _i2c():
    return T.KB.i2c


def presente():
    """True se o ADS1115 responde no barramento."""
    global _presente
    if _presente is None:
        T.I2C_LOCK.acquire()
        try:
            _presente = ADDR in _i2c().scan()
        except Exception:
            _presente = False
        finally:
            T.I2C_LOCK.release()
    return _presente


def _ler_canal(canal):
    """Leitura single-ended do canal 0-3, escala +-4.096 V, 128 SPS. Devolve volts."""
    cfg = 0x8383 | ((4 + canal) << 12)        # OS=1, MUX=100+c, PGA=001 (4.096V), modo unico
    i2c = _i2c()
    T.I2C_LOCK.acquire()
    try:
        i2c.writeto_mem(ADDR, 0x01, bytes([cfg >> 8, cfg & 0xFF]))
        time.sleep_ms(10)
        raw = i2c.readfrom_mem(ADDR, 0x00, 2)
    finally:
        T.I2C_LOCK.release()
    val = (raw[0] << 8) | raw[1]
    if val & 0x8000:
        val -= 65536
    return val * 4.096 / 32768


_adc = {}


def _ler_pino(gpio):
    """Media de 16 leituras do ADC interno (atenuacao 11 dB: ate ~3,1 V). Devolve volts."""
    from machine import ADC, Pin
    if gpio not in _adc:
        a = ADC(Pin(gpio))
        a.atten(ADC.ATTN_11DB)
        _adc[gpio] = a
    a = _adc[gpio]
    tot = 0
    for _ in range(16):
        tot += a.read_uv()
    return tot / 16 / 1_000_000


def _atualizar():
    agora = time.ticks_ms()
    if _cache['t'] is not None and time.ticks_diff(agora, _cache['t']) < INTERVALO_MS:
        return
    _cache['t'] = agora
    if PIN_BAT is not None:                      # modo A: pinos do XIAO
        try:
            _cache['v'] = _ler_pino(PIN_BAT) * DIV
            _cache['temp'] = _ntc_para_celsius(_ler_pino(PIN_NTC)) if PIN_NTC is not None else temp_chip()
            _cache['usb'] = None
            _cache['ok'] = True
        except Exception:
            _cache['ok'] = False
            _cache['temp'] = temp_chip()
        return
    if not presente():                           # modo B: ADS1115
        _cache['ok'] = False
        _cache['temp'] = temp_chip()
        return
    try:
        _cache['v'] = _ler_canal(0) * DIV
        vn = _ler_canal(1)
        _cache['temp'] = _ntc_para_celsius(vn)
        if DIV_USB:
            _cache['usb'] = _ler_canal(2) * DIV_USB > 4.0
        _cache['ok'] = True
    except Exception:
        _cache['ok'] = False
        _cache['temp'] = temp_chip()


def _ntc_para_celsius(v):
    """NTC entre A1 e GND, pull-up R_PULLUP para VREF: R = Rp * V / (VREF - V)."""
    import math
    if v <= 0.05 or v >= NTC_SOLTO_V:
        return None                             # fio amarelo nao ligado (ou em curto com o GND)
    r = R_PULLUP * v / (VREF - v)
    t = 1.0 / (1.0 / 298.15 + math.log(r / NTC_R25) / NTC_B) - 273.15
    return round(t, 1)


def temp_chip():
    """Temperatura interna do ESP32-S3 (aproximada), ou None."""
    try:
        import esp32
        return float(esp32.mcu_temperature())
    except Exception:
        return None


def volts():
    _atualizar()
    return _cache['v'] if _cache['ok'] else None


def pct():
    v = volts()
    if v is None:
        return None
    if _cache['usb']:
        v -= 0.05                               # carregando: a tensao sobe um pouco
    if v >= _TABELA[0][0]:
        return 100
    for (v1, p1), (v2, p2) in zip(_TABELA, _TABELA[1:]):
        if v >= v2:
            return int(p2 + (p1 - p2) * (v - v2) / (v1 - v2))
    return 0


def temperatura():
    _atualizar()
    return _cache['temp']


def usb():
    _atualizar()
    return _cache['usb'] if _cache['ok'] else None


def resumo():
    """Texto curto para a barra de titulo: '87% 31C', '87%~' (carregando) ou '' se nao ha ADC."""
    p = pct()
    if p is None:
        return ''
    s = '%d%%' % p
    if usb():
        s += '~'
    t = temperatura()
    if t is not None:
        s += ' %dC' % round(t)
    return s


def linhas():
    """Linhas para a tela Info."""
    v = volts()
    if v is None:
        t = temp_chip()
        return [('Battery', 'sem leitura (ver bateria.py)'), ('Chip temp', ('%.0f C' % t) if t is not None else '?')]
    t = temperatura()
    out = [('Battery', '%d%% (%.2f V)%s' % (pct(), v, ', USB' if usb() else '')),
           ('Batt temp', ('%.1f C' % t) if t is not None else 'NTC nao ligado')]
    tc = temp_chip()
    if tc is not None:
        out.append(('Chip temp', '%.0f C' % tc))
    return out