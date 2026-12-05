# pn532.py — driver minimo do PN532 por I2C (endereco 0x24) para MicroPython
# Suporta: versao do firmware, SAMConfiguration, deteccao de cartao ISO14443A (UID),
#          MIFARE Classic: autenticacao, leitura e escrita de bloco de 16 bytes.
# Baseado no protocolo descrito no manual do usuario do PN532 (NXP UM0701-02).

import time

ADDR = 0x24
_PREAMBLE = b'\x00\x00\xff'
_HOST2PN = 0xD4
_PN2HOST = 0xD5
_ACK = b'\x00\x00\xff\x00\xff\x00'

CMD_GETFIRMWARE = 0x02
CMD_SAMCONFIG = 0x14
CMD_INLISTPASSIVETARGET = 0x4A
CMD_INDATAEXCHANGE = 0x40
CMD_INCOMMUNICATETHRU = 0x42

NTAG_READ = 0x30
NTAG_WRITE = 0xA2
NTAG_PWD_AUTH = 0x1B

MIFARE_AUTH_A = 0x60
MIFARE_AUTH_B = 0x61
MIFARE_READ = 0x30
MIFARE_WRITE = 0xA0
KEY_DEFAULT = b'\xff\xff\xff\xff\xff\xff'


class PN532Error(Exception):
    pass


class PN532:
    def __init__(self, i2c, lock=None):
        """i2c: machine.I2C ja criado. lock: objeto com .acquire()/.release() opcional
        (usado para o teclado nao usar o barramento no meio de uma transacao)."""
        self.i2c = i2c
        self.lock = lock

    # ---------- transporte ----------
    def _write(self, data):
        self.i2c.writeto(ADDR, data)

    def _read(self, n):
        return self.i2c.readfrom(ADDR, n)

    def _ready(self, timeout_ms):
        t0 = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), t0) < timeout_ms:
            try:
                if self._read(1)[0] & 1:
                    return True
            except OSError:
                pass
            time.sleep_ms(5)
        return False

    def _send(self, cmd, params=b''):
        body = bytes([_HOST2PN, cmd]) + bytes(params)
        n = len(body)
        frame = _PREAMBLE + bytes([n, (-n) & 0xFF]) + body + bytes([(-sum(body)) & 0xFF, 0x00])
        self._write(frame)
        if not self._ready(500):
            raise PN532Error('sem ACK')
        ack = self._read(7)[1:]
        if ack != _ACK:
            raise PN532Error('ACK invalido')

    def _recv(self, timeout_ms=1000):
        if not self._ready(timeout_ms):
            raise PN532Error('sem resposta')
        raw = self._read(64)[1:]                   # tira o byte de status
        i = raw.find(_PREAMBLE)
        if i < 0:
            raise PN532Error('frame invalido')
        n, lcs = raw[i + 3], raw[i + 4]
        if (n + lcs) & 0xFF:
            raise PN532Error('tamanho invalido')
        body = raw[i + 5:i + 5 + n]
        if len(body) < n:
            raise PN532Error('frame curto')
        if ((sum(body) + raw[i + 5 + n]) & 0xFF) or body[0] != _PN2HOST:
            raise PN532Error('checksum')
        return body[1:]                            # [cmd+1, dados...]

    def call(self, cmd, params=b'', timeout_ms=1000):
        if self.lock:
            self.lock.acquire()
        try:
            self._send(cmd, params)
            resp = self._recv(timeout_ms)
        finally:
            if self.lock:
                self.lock.release()
        if resp[0] != cmd + 1:
            raise PN532Error('resposta de outro comando')
        return resp[1:]

    # ---------- comandos ----------
    def firmware(self):
        """(ic, versao, revisao, suporte) — ex.: (0x32, 1, 6, 7) = PN532 v1.6"""
        r = self.call(CMD_GETFIRMWARE)
        return r[0], r[1], r[2], r[3]

    def sam_config(self):
        """Modo normal, sem IRQ. Necessario uma vez apos ligar."""
        self.call(CMD_SAMCONFIG, b'\x01\x14\x01')

    def read_uid(self, timeout_ms=500):
        """Procura um cartao ISO14443A. Devolve (uid: bytes, atqa, sak) ou None."""
        try:
            r = self.call(CMD_INLISTPASSIVETARGET, b'\x01\x00', timeout_ms)
        except PN532Error:
            return None
        if not r or r[0] == 0:
            return None
        # r: [n_alvos, tg, atqa(2), sak, uidlen, uid...]
        atqa = (r[2] << 8) | r[3]
        sak = r[4]
        n = r[5]
        return bytes(r[6:6 + n]), atqa, sak

    def mifare_auth(self, uid, block, key=KEY_DEFAULT, key_type=MIFARE_AUTH_A):
        r = self.call(CMD_INDATAEXCHANGE, bytes([1, key_type, block]) + key + uid)
        return r[0] == 0

    def mifare_read(self, block):
        r = self.call(CMD_INDATAEXCHANGE, bytes([1, MIFARE_READ, block]))
        if r[0] != 0:
            raise PN532Error('erro de leitura 0x%02X' % r[0])
        return bytes(r[1:17])

    def mifare_write(self, block, data16):
        if len(data16) != 16:
            raise ValueError('bloco tem 16 bytes')
        r = self.call(CMD_INDATAEXCHANGE, bytes([1, MIFARE_WRITE, block]) + bytes(data16))
        if r[0] != 0:
            raise PN532Error('erro de escrita 0x%02X' % r[0])


    # ---------- NTAG21x / Ultralight ----------
    def ntag_read(self, page):
        """Le 4 paginas (16 bytes) a partir de `page`."""
        r = self.call(CMD_INDATAEXCHANGE, bytes([1, NTAG_READ, page]))
        if r[0] != 0:
            raise PN532Error('erro de leitura 0x%02X' % r[0])
        return bytes(r[1:17])

    def ntag_write(self, page, data4):
        r = self.call(CMD_INDATAEXCHANGE, bytes([1, NTAG_WRITE, page]) + bytes(data4))
        if r[0] != 0:
            raise PN532Error('erro de escrita 0x%02X na pagina %d' % (r[0], page))

    def ntag_pwd_auth(self, pwd4):
        """PWD_AUTH; devolve o PACK (2 bytes) ou None se a senha foi recusada."""
        try:
            r = self.call(CMD_INCOMMUNICATETHRU, bytes([NTAG_PWD_AUTH]) + bytes(pwd4))
        except PN532Error:
            return None
        if r[0] != 0 or len(r) < 3:
            return None
        return bytes(r[1:3])

    def ntag_get_version(self):
        """GET_VERSION (0x60): 8 bytes de identificacao do chip, ou None se a tag nao responde
        (clones costumam nao responder). NTAG215 original: 00 04 04 02 01 00 11 03."""
        try:
            r = self.call(CMD_INCOMMUNICATETHRU, bytes([0x60]))
        except PN532Error:
            return None
        if r[0] != 0 or len(r) < 9:
            return None
        return bytes(r[1:9])

    def ntag_dump(self, pages=135):
        """Le `pages` paginas (NTAG215 = 135) e devolve os bytes."""
        out = bytearray()
        p = 0
        while p < pages:
            out += self.ntag_read(p)
            p += 4
        return bytes(out[:pages * 4])


def tipo_cartao(sak):
    return {0x08: 'MIFARE Classic 1K', 0x18: 'MIFARE Classic 4K', 0x09: 'MIFARE Mini',
            0x00: 'MIFARE Ultralight/NTAG', 0x20: 'ISO14443-4 (DESFire?)', 0x28: 'Java/Emulado'}.get(sak, 'SAK 0x%02X' % sak)