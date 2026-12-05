# storage.py — cartão microSD no mesmo barramento SPI do display
# Ligação: CS -> D0 (GPIO1), MOSI -> D10, CLK -> D8, MISO -> D9 (GPIO8), 3V3, GND

import os
from machine import Pin
import term as T

SD_CS = 43           # D6  (o D0 ficou com o NTC da bateria; se nao usar o NTC, pode voltar para 1 = D0)
SD_MISO = 8          # D9
SD_BAUD = 4_000_000  # cartão em protoboard não acompanha os 20 MHz do display; 4 MHz é seguro
MOUNT = '/sd'

sd = None            # objeto SDCard quando montado
error = ''           # última mensagem de erro


def mounted():
    return sd is not None


class _SD:
    """Envolve o SDCard trocando o clock do SPI: lento para o cartão, rápido de volta para o display."""
    def __init__(self, card, spi):
        self.card, self.spi = card, spi

    def _slow(self):
        self.spi.init(baudrate=SD_BAUD, polarity=0, phase=0)

    def _fast(self):
        self.spi.init(baudrate=T.LCD_BAUD, polarity=0, phase=0)

    def readblocks(self, n, buf):
        self._slow()
        try:
            return self.card.readblocks(n, buf)
        finally:
            self._fast()

    def writeblocks(self, n, buf):
        self._slow()
        try:
            return self.card.writeblocks(n, buf)
        finally:
            self._fast()

    def ioctl(self, op, arg):
        return self.card.ioctl(op, arg)

    @property
    def sectors(self):
        return self.card.sectors


def mount():
    """Tenta montar o cartão. Devolve True se conseguiu. Nunca levanta exceção."""
    global sd, error
    if sd is not None:
        return True
    try:
        import sdcard
        # o SPI de hardware foi criado sem miso; recria com miso para o cartão poder responder
        from machine import SPI
        T.LCD.spi = SPI(1, baudrate=T.LCD_BAUD, polarity=0, phase=0,
                        sck=Pin(T.LCD_SCK), mosi=Pin(T.LCD_MOSI), miso=Pin(SD_MISO))
        card = sdcard.SDCard(T.LCD.spi, Pin(SD_CS, Pin.OUT, value=1), baudrate=SD_BAUD)
        dev = _SD(card, T.LCD.spi)
        T.LCD.spi.init(baudrate=T.LCD_BAUD, polarity=0, phase=0)
        os.mount(dev, MOUNT)
        sd = dev
        error = ''
        return True
    except Exception as e:
        error = str(e) or type(e).__name__
        sd = None
        try:
            T.LCD.spi.init(baudrate=T.LCD_BAUD, polarity=0, phase=0)
        except Exception:
            pass
        return False


def unmount():
    global sd
    if sd is None:
        return
    try:
        os.umount(MOUNT)
    except Exception:
        pass
    sd = None


def size_mb():
    if sd is None:
        return 0
    return sd.sectors * 512 // (1024 * 1024)


def free_kb():
    try:
        st = os.statvfs(MOUNT)
        return st[0] * st[3] // 1024
    except Exception:
        return 0