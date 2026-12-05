# amiitool.py — criptografia de amiibo em MicroPython (porte do algoritmo do amiitool)
# Precisa do arquivo de chaves key_retail.bin (160 bytes: "unfixed infos" + "locked secret").
# Usa hashlib.sha256 e ucryptolib.aes (AES-128 em modo ECB, usado para montar o CTR).

import hashlib

try:
    import ucryptolib as _crypt
except ImportError:          # CPython (testes no PC)
    _crypt = None

SIZE = 540                   # dump de amiibo: 135 paginas de 4 bytes
HMAC_POS_DATA = 0x008
HMAC_POS_TAG = 0x1B4


class MasterKey:
    """80 bytes: hmacKey(16) typeString(14) rfu(1) magicSize(1) magic(16) xorPad(32)"""
    def __init__(self, b):
        self.hmac_key = bytes(b[0:16])
        ts = bytes(b[16:30])
        self.type_string = ts[:ts.index(b'\x00') + 1] if b'\x00' in ts else ts + b'\x00'
        self.magic_size = b[31]
        self.magic = bytes(b[32:32 + self.magic_size])
        self.xor_pad = bytes(b[48:80])


class Keys:
    def __init__(self, blob):
        if len(blob) != 160:
            raise ValueError('key_retail.bin deve ter 160 bytes')
        self.data = MasterKey(blob[0:80])      # unfixed infos
        self.tag = MasterKey(blob[80:160])     # locked secret


# ---------------- primitivas ----------------
def hmac_sha256(key, *parts):
    if len(key) > 64:
        key = hashlib.sha256(key).digest()
    key = key + b'\x00' * (64 - len(key))
    inner = hashlib.sha256(bytes(k ^ 0x36 for k in key))
    for p in parts:
        inner.update(p)
    outer = hashlib.sha256(bytes(k ^ 0x5C for k in key))
    outer.update(inner.digest())
    return outer.digest()


def _aes_ecb_encrypt_block(key, block):
    if _crypt:
        return _crypt.aes(key, 1).encrypt(block)
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes   # so no PC
    enc = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return enc.update(block) + enc.finalize()


def aes_ctr(key, iv, data):
    """AES-128-CTR (encriptar e decriptar sao a mesma operacao)."""
    out = bytearray(len(data))
    ctr = bytearray(iv)
    for off in range(0, len(data), 16):
        ks = _aes_ecb_encrypt_block(key, bytes(ctr))
        n = min(16, len(data) - off)
        for i in range(n):
            out[off + i] = data[off + i] ^ ks[i]
        for j in range(15, -1, -1):           # incrementa o contador (big-endian)
            ctr[j] = (ctr[j] + 1) & 0xFF
            if ctr[j]:
                break
    return bytes(out)


# ---------------- derivacao de chaves ----------------
def _prepare_seed(mk, internal):
    seed = mk.type_string
    seed += bytes(internal[0x029:0x029 + (16 - mk.magic_size)])
    seed += mk.magic
    seed += bytes(internal[0x1D4:0x1DC]) + bytes(internal[0x1D4:0x1DC])
    salt = internal[0x1E8:0x208]
    seed += bytes(salt[i] ^ mk.xor_pad[i] for i in range(32))
    return seed


def _derive(mk, internal):
    """DRBG HMAC-SHA256 -> 48 bytes: aes_key(16) aes_iv(16) hmac_key(16)"""
    seed = _prepare_seed(mk, internal)
    out = b''
    it = 0
    while len(out) < 48:
        out += hmac_sha256(mk.hmac_key, bytes([it >> 8, it & 0xFF]), seed)
        it += 1
    return out[0:16], out[16:32], out[32:48]


# ---------------- layouts ----------------
def tag_to_internal(tag):
    i = bytearray(SIZE)
    i[0x000:0x008] = tag[0x008:0x010]
    i[0x008:0x028] = tag[0x080:0x0A0]
    i[0x028:0x04C] = tag[0x010:0x034]
    i[0x04C:0x1B4] = tag[0x0A0:0x208]
    i[0x1B4:0x1D4] = tag[0x034:0x054]
    i[0x1D4:0x1DC] = tag[0x000:0x008]
    i[0x1DC:0x208] = tag[0x054:0x080]
    i[0x208:SIZE] = tag[0x208:SIZE]
    return i


def internal_to_tag(i):
    tag = bytearray(SIZE)
    tag[0x008:0x010] = i[0x000:0x008]
    tag[0x080:0x0A0] = i[0x008:0x028]
    tag[0x010:0x034] = i[0x028:0x04C]
    tag[0x0A0:0x208] = i[0x04C:0x1B4]
    tag[0x034:0x054] = i[0x1B4:0x1D4]
    tag[0x000:0x008] = i[0x1D4:0x1DC]
    tag[0x054:0x080] = i[0x1DC:0x208]
    tag[0x208:SIZE] = i[0x208:SIZE]
    return tag


# ---------------- pack / unpack ----------------
def unpack(keys, tag):
    """Dump de tag (540 bytes) -> (plain interno, hmacs_ok)."""
    tag = bytes(tag)
    if len(tag) < SIZE:
        tag = tag + b'\x00' * (SIZE - len(tag))
    cipher = tag_to_internal(tag)
    tk_aes, tk_iv, tk_hmac = _derive(keys.tag, cipher)
    dk_aes, dk_iv, dk_hmac = _derive(keys.data, cipher)
    plain = bytearray(cipher)
    plain[0x02C:0x1B4] = aes_ctr(dk_aes, dk_iv, cipher[0x02C:0x1B4])
    tag_hmac = hmac_sha256(tk_hmac, plain[0x1D4:0x208])
    data_hmac = hmac_sha256(dk_hmac, plain[0x029:0x1B4], tag_hmac, plain[0x1D4:0x208])
    ok = (bytes(cipher[HMAC_POS_TAG:HMAC_POS_TAG + 32]) == tag_hmac and
          bytes(cipher[HMAC_POS_DATA:HMAC_POS_DATA + 32]) == data_hmac)
    return plain, ok


def check(keys, tag):
    """(hmac_tag_ok, hmac_dados_ok) de um dump, sem alterar nada."""
    tag = bytes(tag)
    if len(tag) < SIZE:
        tag = tag + b'\x00' * (SIZE - len(tag))
    cipher = tag_to_internal(tag)
    tk_aes, tk_iv, tk_hmac = _derive(keys.tag, cipher)
    dk_aes, dk_iv, dk_hmac = _derive(keys.data, cipher)
    plain = bytearray(cipher)
    plain[0x02C:0x1B4] = aes_ctr(dk_aes, dk_iv, cipher[0x02C:0x1B4])
    tag_hmac = hmac_sha256(tk_hmac, plain[0x1D4:0x208])
    data_hmac = hmac_sha256(dk_hmac, plain[0x029:0x1B4], tag_hmac, plain[0x1D4:0x208])
    return (bytes(cipher[HMAC_POS_TAG:HMAC_POS_TAG + 32]) == tag_hmac,
            bytes(cipher[HMAC_POS_DATA:HMAC_POS_DATA + 32]) == data_hmac)


def selftest(keys, tag):
    """Autoteste: pack(unpack(tag)) deve verificar. Devolve (ok_original, ok_reempacotado, ms)."""
    import time
    t0 = time.ticks_ms() if hasattr(time, 'ticks_ms') else 0
    plain, ok1 = unpack(keys, tag)
    novo = pack(keys, plain)
    ok2 = all(check(keys, novo))
    t = (time.ticks_diff(time.ticks_ms(), t0) if hasattr(time, 'ticks_ms') else 0)
    return ok1, ok2, t


def pack(keys, plain):
    """Plain interno -> dump de tag (540 bytes), com HMACs e criptografia novos."""
    tk_aes, tk_iv, tk_hmac = _derive(keys.tag, plain)
    dk_aes, dk_iv, dk_hmac = _derive(keys.data, plain)
    cipher = bytearray(plain)
    tag_hmac = hmac_sha256(tk_hmac, plain[0x1D4:0x208])
    cipher[HMAC_POS_TAG:HMAC_POS_TAG + 32] = tag_hmac
    cipher[HMAC_POS_DATA:HMAC_POS_DATA + 32] = hmac_sha256(dk_hmac, plain[0x029:0x1B4], tag_hmac, plain[0x1D4:0x208])
    cipher[0x02C:0x1B4] = aes_ctr(dk_aes, dk_iv, plain[0x02C:0x1B4])
    return internal_to_tag(cipher)


# ---------------- utilidades de amiibo / NTAG215 ----------------
def uid_from_tag(tag):
    """UID de 7 bytes a partir das paginas 0-1 (que incluem o BCC0 no byte 3)."""
    return bytes(tag[0:3]) + bytes(tag[4:8])


def pages01_from_uid(uid):
    bcc0 = 0x88 ^ uid[0] ^ uid[1] ^ uid[2]
    bcc1 = uid[3] ^ uid[4] ^ uid[5] ^ uid[6]
    return bytes([uid[0], uid[1], uid[2], bcc0, uid[3], uid[4], uid[5], uid[6]]), bcc1


def password(uid):
    """Senha PWD_AUTH que o amiibo usa, derivada do UID (e PACK fixo 80 80)."""
    pwd = bytes([uid[1] ^ uid[3] ^ 0xAA, uid[2] ^ uid[4] ^ 0x55,
                 uid[3] ^ uid[5] ^ 0xAA, uid[4] ^ uid[6] ^ 0x55])
    return pwd, b'\x80\x80'


def amiibo_id(tag):
    """8 bytes de identificacao (personagem, variacao, tipo, serie) nas paginas 21-22."""
    return bytes(tag[0x54:0x5C])


def retarget(keys, tag, new_uid):
    """Reempacota um dump para outra tag: novo UID + nova senha, HMACs e cifra recalculados."""
    plain, ok = unpack(keys, tag)
    p01, bcc1 = pages01_from_uid(new_uid)
    plain[0x1D4:0x1DC] = p01                   # UID (paginas 0-1) no layout interno
    out = pack(keys, plain)
    out[8] = bcc1                              # pagina 2, byte 0 (BCC1)
    pwd, pack_ = password(new_uid)
    out[0x214:0x218] = pwd                     # pagina 133
    out[0x218:0x21A] = pack_                   # pagina 134 (bytes 0-1)
    return out, ok