# Mirim - bussola QMC5883L (0x0D), como a do modulo BZ-251, no I2C do teclado (D5 SDA, D4 SCL).
#
# O GPS so sabe o rumo andando (parado, o rumo dele e ruido). A bussola da o rumo sempre:
# parado no semaforo, o mapa continua virado para onde a bike aponta.
#
# - calibrar(cfg): gire a bike (ou o modulo) uma volta inteira devagar; grava o centro e a escala.
# - o angulo entre o modulo e a bike e aprendido sozinho andando (rumo do GPS acima de 12 km/h),
#   entao nao importa para que lado o modulo foi preso; so de cabeca para baixo precisa marcar "invertida".
import time
import math
import struct
import term as T

END = 0x0D


def _escrever(i2c, reg, v):
    T.I2C_LOCK.acquire()
    try:
        i2c.writeto_mem(END, reg, bytes((v,)))
    finally:
        T.I2C_LOCK.release()


class Bussola:
    def __init__(self, cfg):
        i2c = T.KB.i2c if getattr(T, 'KB', None) else None
        if i2c is None:
            raise OSError('sem I2C')
        T.I2C_LOCK.acquire()
        try:
            achou = END in i2c.scan()
        finally:
            T.I2C_LOCK.release()
        if not achou:
            raise OSError('bussola nao encontrada (0x0D)')
        self.i2c = i2c
        _escrever(i2c, 0x0B, 0x01)              # periodo SET/RESET recomendado
        _escrever(i2c, 0x09, 0x1D)              # continuo, 200 Hz, 8 gauss, OSR 512
        cal = cfg.get('bussola_cal') or [0, 0, 1, 1]
        self.ox, self.oy, self.sx, self.sy = cal
        self.inv = bool(cfg.get('bussola_inv'))
        self.decl = float(cfg.get('declinacao', -22.0))
        self.off = float(cfg.get('bussola_off', 0.0))
        self.aprendeu = 0                        # amostras usadas no ajuste do angulo
        self.rumo = None                         # graus em relacao ao norte verdadeiro
        self._s = self._c = None                 # media do angulo (seno/cosseno)

    def bruto(self):
        T.I2C_LOCK.acquire()
        try:
            d = self.i2c.readfrom_mem(END, 0x00, 6)
        finally:
            T.I2C_LOCK.release()
        return struct.unpack('<hhh', d)

    def ler(self):
        """Atualiza e devolve o rumo (0 = norte, 90 = leste), suavizado."""
        try:
            x, y, _ = self.bruto()
        except OSError:
            return self.rumo
        x, y = (x - self.ox) / self.sx, (y - self.oy) / self.sy
        if self.inv:
            y = -y
        a = math.radians(math.degrees(math.atan2(y, x)) + self.decl + self.off)
        s, c = math.sin(a), math.cos(a)
        if self._s is None:
            self._s, self._c = s, c
        else:                                    # media no circulo: 350 e 10 graus dao 0, nao 180
            self._s += (s - self._s) * 0.3
            self._c += (c - self._c) * 0.3
        self.rumo = math.degrees(math.atan2(self._s, self._c)) % 360
        return self.rumo

    def aprender(self, rumo_gps):
        """Andando reto e rapido, o rumo do GPS e confiavel: puxa o angulo da bussola para ele."""
        if self.rumo is None:
            return
        d = (rumo_gps - self.rumo + 540) % 360 - 180
        passo = 0.2 if self.aprendeu < 30 else 0.03
        self.off = (self.off + d * passo + 180) % 360 - 180
        self.aprendeu += 1


def abrir(cfg):
    if not cfg.get('bussola', True):
        return None
    try:
        return Bussola(cfg)
    except Exception:
        return None


def calibrar(cfg):
    import ui
    import gps
    import telas as TL
    try:
        b = Bussola(cfg)
    except Exception as e:
        TL.erro('Bussola', 'Nao achei a bussola', e, ['Ligue SDA/SCL do modulo em D5/D4 (o mesmo I2C do teclado).'])
        return
    ui.screen('Calibrar a bussola', 'Enter termina   Esc cancela')
    TL.linha(0, 'Gire a bike (ou o modulo) devagar,', TL.T_BRANCO)
    TL.linha(1, 'uma ou duas voltas inteiras, deitado.', TL.T_BRANCO)
    mn, mx = [32767, 32767], [-32768, -32768]
    t0 = time.ticks_ms()
    n = 0
    while True:
        if ui.key_available():
            k = ui.getkey()
            if k == 'esc':
                return
            if k == 'enter':
                break
        try:
            x, y, _ = b.bruto()
        except OSError:
            continue
        n += 1
        for i, v in enumerate((x, y)):
            mn[i], mx[i] = min(mn[i], v), max(mx[i], v)
        seg = time.ticks_diff(time.ticks_ms(), t0) // 1000
        TL.linha(3, 'x %6d .. %6d' % (mn[0], mx[0]), TL.T_AMARELO)
        TL.linha(4, 'y %6d .. %6d' % (mn[1], mx[1]), TL.T_AMARELO)
        TL.linha(6, '%d s, %d leituras' % (seg, n), TL.T_CINZA)
        time.sleep_ms(50)
    ax, ay = (mx[0] - mn[0]) / 2, (mx[1] - mn[1]) / 2
    if ax < 50 or ay < 50:
        TL.aviso('Bussola', [('Pouca variacao.', TL.T_AMARELO), '', 'Gire uma volta inteira e tente de novo.'])
        return
    m = (ax + ay) / 2
    cfg['bussola_cal'] = [(mx[0] + mn[0]) / 2, (mx[1] + mn[1]) / 2, ax / m, ay / m]
    cfg['bussola_off'] = 0.0                      # o angulo com a bike e aprendido de novo andando
    gps.salvar_cfg(cfg)
    TL.aviso('Bussola', [('Calibrada!', TL.T_VERDE), '',
                         'Nos primeiros minutos andando, o Mirim acerta para que lado o modulo esta preso na bike.'])
