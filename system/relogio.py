# relogio.py — mantem a data e a hora do Mirim depois de desligar pela chave
#
# Tres fontes, nesta ordem:
#   1. RTC externo PCF8563 (I2C 0x51) alimentado direto pela Li-Po, antes da chave SW1:
#      continua contando com o Mirim desligado (~0,25 uA).
#   2. NTP pela internet, em segundo plano, quando ha wifi.json e a hora nao e confiavel.
#   3. Ultima hora conhecida, gravada na flash (/relogio.json): "hora aproximada".
#
# O relogio interno (machine.RTC) e o PCF8563 ficam sempre em UTC; o fuso e aplicado
# por quem mostra a hora (tarefas.agora(), tempo.py).
#
# Uso: main.py chama iniciar() no boot; shell.py chama salvar_se_preciso() ao voltar ao menu;
# tempo.py e web.py chamam ntp() quando ja estao conectados.

import time, json
import machine
import term as T

RTC_ADDR = 0x51               # PCF8563
ARQUIVO = '/relogio.json'     # ultima hora conhecida (na flash, nao no SD)
SALVAR_S = 10 * 60            # intervalo minimo entre gravacoes na flash (segundos)
ANO_MIN = 2025                # antes disso a hora e considerada invalida
NTP_TIMEOUT_S = 20            # quanto tempo esperar o Wi-Fi no NTP em segundo plano
TIMER_ID = 1                  # Timer(0) = teclado, Timer(2) = alarme das tarefas

estado = 'invalida'           # 'rtc', 'ntp', 'aproximada' ou 'invalida'
tem_rtc = False               # PCF8563 encontrado no barramento
_salvo_em = 0                 # time.time() da ultima gravacao na flash
_pendente = False             # hora mudou (NTP) e ainda nao foi gravada na flash
_timer = None
_sta = None
_espera = 0


# ---------------- PCF8563 ----------------
def _bcd(v):
    return (v >> 4) * 10 + (v & 0x0F)

def _para_bcd(v):
    return ((v // 10) << 4) | (v % 10)

def _i2c():
    return T.KB.i2c if T.KB else None

def _ler_rtc():
    """(ano, mes, dia, hora, min, seg) em UTC, ou None se ausente ou com a hora perdida."""
    i2c = _i2c()
    if i2c is None:
        return None
    T.I2C_LOCK.acquire()
    try:
        r = i2c.readfrom_mem(RTC_ADDR, 0x02, 7)
    except OSError:
        return None
    finally:
        T.I2C_LOCK.release()
    if r[0] & 0x80:           # bit VL: a alimentacao caiu, a hora do chip nao vale
        return None
    ano = 2000 + _bcd(r[6])
    return (ano, _bcd(r[5] & 0x1F), _bcd(r[3] & 0x3F),
            _bcd(r[2] & 0x3F), _bcd(r[1] & 0x7F), _bcd(r[0] & 0x7F))

def _gravar_rtc():
    """Copia a hora do relogio interno (UTC) para o PCF8563 e limpa o bit VL."""
    i2c = _i2c()
    if i2c is None or not tem_rtc:
        return False
    t = time.localtime()
    dados = bytes((_para_bcd(t[5]), _para_bcd(t[4]), _para_bcd(t[3]), _para_bcd(t[2]),
                   (t[6] + 1) % 7, _para_bcd(t[1]), _para_bcd(t[0] % 100)))
    T.I2C_LOCK.acquire()
    try:
        i2c.writeto_mem(RTC_ADDR, 0x00, b'\x00')     # Control_1: relogio rodando (STOP = 0)
        i2c.writeto_mem(RTC_ADDR, 0x02, dados)
        return True
    except OSError:
        return False
    finally:
        T.I2C_LOCK.release()


# ---------------- relogio interno ----------------
def _ajustar(ano, mes, dia, h, mi, s):
    wd = time.localtime(time.mktime((ano, mes, dia, h, mi, s, 0, 0)))[6]
    machine.RTC().datetime((ano, mes, dia, wd, h, mi, s, 0))

def valida():
    return time.localtime()[0] >= ANO_MIN

def confiavel():
    """True se a hora veio do RTC externo ou do NTP (nao e so aproximada)."""
    return estado in ('rtc', 'ntp')


# ---------------- flash ----------------
def salvar():
    global _salvo_em, _pendente
    if not valida():
        return
    try:
        with open(ARQUIVO, 'w') as f:
            json.dump({'t': time.time()}, f)
        _salvo_em = time.time()
        _pendente = False
    except OSError:
        pass

def salvar_se_preciso():
    """Chamado pelo programa principal (nunca por timer): grava a hora na flash de tempos em tempos."""
    if valida() and (_pendente or time.time() - _salvo_em >= SALVAR_S):
        salvar()

def _ler_flash():
    try:
        with open(ARQUIVO) as f:
            return int(json.load(f)['t'])
    except (OSError, ValueError, KeyError):
        return None


# ---------------- NTP ----------------
def ntp():
    """Acerta pela internet (o Wi-Fi ja deve estar conectado). Atualiza o PCF8563."""
    global estado, _pendente
    try:
        import ntptime
        ntptime.settime()
    except Exception:
        return False
    estado = 'ntp'
    _pendente = True
    _gravar_rtc()
    return True

def _tick(t):
    """Timer do NTP em segundo plano: so rede e I2C (nunca SD, display ou flash)."""
    global _espera
    _espera += 1
    if _sta.isconnected() and not T.I2C_LOCK.busy:
        ntp()
        _parar_ntp()
    elif _espera >= NTP_TIMEOUT_S:
        _parar_ntp()

def _parar_ntp():
    global _timer
    if _timer:
        _timer.deinit()
        _timer = None
    import sys
    if 'web' not in sys.modules and 'tempo' not in sys.modules:   # apps que usam a conexao
        try:
            _sta.active(False)
        except Exception:
            pass

def cancelar_ntp():
    """Para o NTP em segundo plano sem mexer no radio: chamado por quem vai conectar no Wi-Fi
    (app Web, Tempo) para os dois nao pedirem connect() ao mesmo tempo."""
    global _timer
    if _timer:
        _timer.deinit()
        _timer = None


def conectar_sta(sta, ssid, senha):
    """sta.connect() tolerante: se o radio estiver ocupado (ex.: NTP do boot conectando),
    desconecta e tenta de novo. Devolve '' ou o texto do erro."""
    cancelar_ntp()
    for tentativa in range(2):
        try:
            sta.connect(ssid, senha)
            return ''
        except OSError as e:
            erro = str(e)
            try:
                sta.disconnect()
            except OSError:
                pass
            time.sleep_ms(300)
    return erro


def _wifi():
    """Le o wifi.json (mesmos lugares que o web.py) sem importar o web.py, que e pesado."""
    import storage
    for p in (storage.MOUNT + '/wifi.json', '/wifi.json'):
        try:
            with open(p) as f:
                c = json.load(f)
            if c.get('ssid'):
                return c
        except (OSError, ValueError):
            pass
    return None

def iniciar_ntp():
    """Liga o Wi-Fi do wifi.json e acerta a hora sem travar o boot."""
    global _timer, _sta, _espera
    if _timer:
        return
    cfg = _wifi()
    if not cfg:
        return
    import network
    _sta = network.WLAN(network.STA_IF)
    _sta.active(True)
    try:
        _sta.connect(cfg['ssid'], cfg.get('senha', ''))
    except OSError:
        return
    _espera = 0
    _timer = machine.Timer(TIMER_ID)
    _timer.init(period=1000, mode=machine.Timer.PERIODIC, callback=_tick)


# ---------------- boot ----------------
def iniciar():
    """Restaura a hora no boot. Devolve o estado ('rtc', 'aproximada' ou 'invalida')."""
    global estado, tem_rtc, _salvo_em
    i2c = _i2c()
    if i2c is not None:
        T.I2C_LOCK.acquire()
        try:
            tem_rtc = RTC_ADDR in i2c.scan()
        except OSError:
            tem_rtc = False
        finally:
            T.I2C_LOCK.release()
    if valida():                      # reset suave: o relogio interno nao perdeu a hora
        estado = 'rtc' if tem_rtc else 'aproximada'
    else:
        t = _ler_rtc() if tem_rtc else None
        if t and t[0] >= ANO_MIN:
            _ajustar(*t)
            estado = 'rtc'
        else:
            s = _ler_flash()
            if s:
                lt = time.localtime(s)
                _ajustar(lt[0], lt[1], lt[2], lt[3], lt[4], lt[5])
                estado = 'aproximada'
            else:
                estado = 'invalida'
    _salvo_em = time.time()
    if not confiavel():
        iniciar_ntp()
    return estado

def descricao():
    """Texto curto para a tela Info."""
    nomes = {'rtc': 'RTC', 'ntp': 'NTP', 'aproximada': 'aprox', 'invalida': 'sem hora'}
    if not valida():
        return nomes['invalida']
    try:
        import tarefas
        t = tarefas.agora()
    except Exception:
        t = time.localtime()
    return '%02d:%02d %02d/%02d %s' % (t[3], t[4], t[2], t[1], nomes.get(estado, estado))   # cabe em 17 colunas
