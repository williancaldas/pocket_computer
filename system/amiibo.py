# amiibo.py — app Amiibo do Mirim: navega /sd/amiibo/<pastas>/*.bin e grava em tags NTAG215
#
# Estrutura no cartao SD:
#   key_retail.bin                     chaves (160 bytes), necessarias para gravar. Pode estar em
#                                      /sd/amiibo, na pasta do .bin, em /sd ou na flash; tambem
#                                      aceita o par unfixed-info.bin + locked-secret.bin
#   /sd/amiibo/Zelda/Link.bin          um .bin (540 bytes) ou .nfc (Flipper) por amiibo, em pastas
#   /sd/amiibo/Mario/Mario.bin
#   /sd/amiibo/backup/                 onde "Salvar tag" guarda as copias lidas
#
# Hardware: PN532 em I2C (SDA D5, SCL D4) + tags NTAG215 em branco.
# Teclas: setas navegam, Enter abre/escolhe, Esc volta.

import os, time
import tema, ui, storage, espera
import term as T
import pn532
import amiitool

GRAVAR_TRAVAS = False         # True = gravar os bytes de trava como num amiibo original (IRREVERSIVEL)
RAIZ = storage.MOUNT + '/amiibo'
CHAVES = RAIZ + '/key_retail.bin'
BACKUP = RAIZ + '/backup'

_leitor = None
_keys = None


def leitor():
    global _leitor
    if _leitor is None:
        r = pn532.PN532(T.KB.i2c, T.I2C_LOCK)
        r.sam_config()
        _leitor = r
    return _leitor


NOMES_CHAVE = ('key_retail.bin', 'keys.bin', 'amiibo_keys.bin')
PAR_CHAVE = ('unfixed-info.bin', 'locked-secret.bin')   # tambem aceita o par separado


motivo_chaves = ''      # explicacao da ultima busca que falhou


def _tenta_ler_chaves(pasta):
    global motivo_chaves
    for n in NOMES_CHAVE:
        try:
            with open(pasta + '/' + n, 'rb') as f:
                blob = f.read()
        except OSError:
            continue
        if len(blob) == 160:
            return blob, pasta + '/' + n
        motivo_chaves = '%s tem %d bytes (precisa 160)' % (n, len(blob))
    try:
        with open(pasta + '/' + PAR_CHAVE[0], 'rb') as a, open(pasta + '/' + PAR_CHAVE[1], 'rb') as b:
            blob = a.read() + b.read()
        if len(blob) == 160:
            return blob, pasta + '/' + PAR_CHAVE[0] + ' + ' + PAR_CHAVE[1]
        motivo_chaves = 'par de chaves soma %d bytes (precisa 160)' % len(blob)
    except OSError:
        pass
    return None, None


def achar_chaves(perto_de=None):
    """Procura as chaves: na pasta do .bin escolhido, nas pastas acima ate /sd/amiibo,
    na raiz do cartao e na flash. Devolve (Keys, caminho) ou levanta OSError."""
    global _keys
    if _keys is not None:
        return _keys, 'cache'
    pastas = []
    if perto_de:
        p = perto_de.rsplit('/', 1)[0]
        while p and p.startswith(RAIZ):
            pastas.append(p)
            p = p.rsplit('/', 1)[0]
    pastas += [RAIZ]
    try:                                   # subpastas de /sd/amiibo (bin, keys, Zelda...)
        for ent in os.ilistdir(RAIZ):
            if ent[1] & 0x4000 and (RAIZ + '/' + ent[0]) not in pastas:
                pastas.append(RAIZ + '/' + ent[0])
    except OSError:
        pass
    pastas += [storage.MOUNT, '']
    global motivo_chaves
    motivo_chaves = ''
    for pasta in pastas:
        blob, onde = _tenta_ler_chaves(pasta if pasta else '')
        if blob:
            _keys = amiitool.Keys(blob)
            return _keys, onde
    if not motivo_chaves:
        motivo_chaves = 'nenhum key_retail.bin em ' + ', '.join(p.replace(storage.MOUNT, '/sd') or '/' for p in pastas[:3])
    raise OSError(motivo_chaves)


def chaves(perto_de=None):
    return achar_chaves(perto_de)[0]


def hexs(b):
    return ' '.join('%02X' % x for x in b)


def ler_nfc(caminho):
    """Le um .nfc do Flipper Zero (texto com 'Page N: xx xx xx xx') e devolve 540 bytes."""
    dump = bytearray(540)
    paginas = 0
    with open(caminho) as f:
        for linha in f:
            linha = linha.strip()
            if linha.startswith('Page '):
                try:
                    cab, val = linha.split(':', 1)
                    n = int(cab[5:].strip())
                    b = bytes(int(h, 16) for h in val.split())
                    if n < 135 and len(b) == 4:
                        dump[n * 4:n * 4 + 4] = b
                        paginas += 1
                except ValueError:
                    continue
    if paginas == 0:
        raise ValueError('nenhuma linha "Page N:" no .nfc')
    return bytes(dump)


def carregar_dump(caminho):
    """.bin (binario) ou .nfc (Flipper); devolve 540 bytes."""
    if caminho.lower().endswith('.nfc'):
        return ler_nfc(caminho)
    with open(caminho, 'rb') as f:
        return f.read()


def salvar_nfc(caminho, dump, uid):
    """Grava um dump no formato .nfc do Flipper Zero."""
    with open(caminho, 'w') as f:
        f.write('Filetype: Flipper NFC device\nVersion: 4\n')
        f.write('# Gerado pelo Mirim pocket computer\n')
        f.write('Device type: NTAG/Ultralight\n')
        f.write('UID: %s\nATQA: 00 44\nSAK: 00\n' % hexs(uid))
        f.write('Data format version: 2\nNTAG/Ultralight type: NTAG215\n')
        f.write('Signature: ' + ' '.join(['00'] * 32) + '\n')
        f.write('Mifare version: 00 04 04 02 01 00 11 03\n')
        for i in range(3):
            f.write('Counter %d: 0\nTearing %d: 00\n' % (i, i))
        f.write('Pages total: 135\nPages read: 135\n')
        for n in range(135):
            f.write('Page %d: %s\n' % (n, hexs(dump[n * 4:n * 4 + 4])))
        f.write('Failed authentication attempts: 0\n')


def is_dir(path):
    try:
        return os.stat(path)[0] & 0x4000 != 0
    except OSError:
        return False


def listar_seguro(pasta):
    """Lista (nome, e_pasta) ignorando nomes que o MicroPython nao decodifica (acentos etc.).
    Devolve tambem quantos foram ignorados."""
    itens, ignorados = [], 0
    for ent in os.ilistdir(pasta):
        try:
            nome = ent[0]
            if isinstance(nome, bytes):
                nome = nome.decode()
            nome.encode()                         # forca a validacao do texto
        except (UnicodeError, ValueError):
            ignorados += 1
            continue
        itens.append((nome, ent[1] & 0x4000 != 0))
    itens.sort()
    return itens, ignorados


# ---------------- navegador de pastas ----------------
def navegar(pasta):
    """Lista subpastas e .bin; devolve o caminho do .bin escolhido ou None."""
    sel = 0
    while True:
        try:
            entradas, ignorados = listar_seguro(pasta)
        except OSError:
            ui.message('Amiibo', ['Pasta nao encontrada:', pasta, '',
                                  'Crie /sd/amiibo com subpastas', 'contendo os arquivos .bin.'])
            return None
        pastas = [n for n, d in entradas if d]
        bins = [n for n, d in entradas if not d and n.lower().endswith(('.bin', '.nfc'))
                and n not in NOMES_CHAVE and n not in PAR_CHAVE]
        itens = ['[' + p + ']' for p in pastas] + [b[:-4] + (' (nfc)' if b.lower().endswith('.nfc') else '') for b in bins]
        titulo = pasta.replace(storage.MOUNT, '')[:20]
        if ignorados:
            ui.message('Amiibo', ['%d nome(s) com acento/simbolo' % ignorados, 'foram ignorados nesta pasta.', '',
                                  'Renomeie usando so letras, numeros,', 'espaco, - e _ (ex.: Pokemon).'])
        if not itens:
            ui.message('Amiibo', ['Pasta vazia: ' + titulo])
            return None
        i = ui.menu(titulo, itens, 'Setas  Enter abre  Esc volta', right='%d' % len(itens), sel=sel)
        if i is None:
            return None
        sel = i
        if i < len(pastas):
            r = navegar(pasta + '/' + pastas[i])
            if r:
                return r
        else:
            return pasta + '/' + bins[i - len(pastas)]


# ---------------- tag ----------------
def esperar_tag(titulo):
    """Espera uma tag ISO14443A; devolve (uid7, sak) ou None (Esc)."""
    ui.screen(titulo, 'Aproxime a tag   Esc cancela')
    ui.text(0, 2, 'Aproxime a tag NTAG215 do leitor...')
    r = leitor()
    fase = 0
    d = T.LCD
    cx, cy = ui.X0 + (ui.COLS * 8) // 2, ui.Y0 + 100
    while True:
        if ui.key_available() and ui.getkey() == 'esc':
            return None
        alvo = r.read_uid(300)
        if alvo:
            uid, atqa, sak = alvo
            return uid, sak
        d.fill_rect(cx - 50, cy - 50, 100, 100, ui.BG)
        for i in range(3):
            raio = 12 + ((fase + i * 4) % 12) * 3
            cor = tema.VERDE if i == 0 else tema.VERDE_ESC
            for dy in range(-raio, raio + 1):
                dx = int((raio * raio - dy * dy) ** 0.5)
                d.fill_rect(cx - dx, cy + dy, 1, 1, cor); d.fill_rect(cx + dx, cy + dy, 1, 1, cor)
        fase += 1


def checar_ntag215(uid, sak):
    if sak != 0x00 or len(uid) != 7:
        ui.message('Amiibo', ['Esta tag nao e NTAG215.', 'Tipo: ' + pn532.tipo_cartao(sak), '',
                              'Amiibo so funciona em NTAG215.'])
        return False
    # tag ja travada ou com senha? (pagina 2 = travas estaticas; 130 = dinamicas; 131 = AUTH0)
    try:
        r = leitor()
        p2 = r.ntag_read(2)
        p130 = r.ntag_read(130)
        travas = p2[2] | p2[3] | p130[0] | p130[1]
        auth0 = p130[7]                     # pagina 131, byte 3
        if travas:
            ui.message('Amiibo', ['Esta tag JA esta travada', '(ja foi selada antes).',
                                  '', 'Travas: %02X %02X / %02X %02X  AUTH0: %02X' % (p2[2], p2[3], p130[0], p130[1], auth0),
                                  '', 'Nao da para regravar. Use uma', 'NTAG215 nova.'])
            return False
    except pn532.PN532Error:
        pass                                # se nao conseguiu ler, deixa seguir
    return True


def nome_chip(ver):
    """Traduz os 8 bytes do GET_VERSION. None = nao respondeu (clone)."""
    if ver is None:
        return None
    if ver[1] == 0x04 and ver[2] == 0x04 and ver[3] == 0x02:
        return {0x0F: 'NTAG213', 0x11: 'NTAG215', 0x13: 'NTAG216'}.get(ver[6], 'NTAG? %02X' % ver[6])
    if ver[1] == 0x04 and ver[2] == 0x03:
        return 'Ultralight EV1'
    return 'chip %s' % hexs(ver)


def diagnostico():
    """Examina uma tag sem alterar nada: identificacao do chip, paginas legiveis, CC, travas e
    configuracao. Depois, opcionalmente, testa a escrita regravando cada pagina de dados com o
    mesmo conteudo que ja tem (inofensivo), para descobrir quais paginas o chip recusa."""
    alvo = esperar_tag('Diagnostico da tag')
    if not alvo:
        return
    uid, sak = alvo
    r = leitor()
    ui.screen('Diagnostico', 'aguarde...')
    espera.mini()
    ui.text(0, 0, 'UID:  ' + hexs(uid))
    ui.text(0, 1, 'SAK: %02X  UID de %d bytes' % (sak, len(uid)))
    ver = r.ntag_get_version()
    chip = nome_chip(ver)
    if chip:
        ui.text(0, 2, 'GET_VERSION: ' + chip + ' (NXP)')
    else:
        ui.text(0, 2, 'GET_VERSION: sem resposta -> CLONE', tema.LARANJA, ui.BG)
    # quantas paginas o chip realmente tem (le uma a uma ate ser recusado)
    ultima = -1
    falha_leitura = []
    paginas = {}
    for p in range(0, 136, 4):
        bloco = None
        for _ in range(2):
            try:
                bloco = r.ntag_read(p)
                break
            except pn532.PN532Error:
                _reselecionar(r)
        if bloco is None:
            # bloco de 4 recusado: tenta pagina a pagina para achar o fim exato
            for q in range(p, min(p + 4, 136)):
                try:
                    paginas[q] = r.ntag_read(q)[:4]
                    ultima = q
                except pn532.PN532Error:
                    falha_leitura.append(q)
            if falha_leitura:
                break
        else:
            for i in range(4):
                if p + i < 135:
                    paginas[p + i] = bloco[i * 4:i * 4 + 4]
            ultima = min(p + 3, 134)
        ui.text(0, 3, 'Lendo pagina %d...' % p, ui.DIM, ui.BG)
    n_pag = ultima + 1
    ui.text(0, 3, ui.pad('Paginas legiveis: %d (NTAG215 = 135)' % n_pag, ui.COLS))
    def pg(n):
        return paginas.get(n)
    if pg(3):
        cc = pg(3)
        ui.text(0, 5, 'CC (pag 3):  %s %s' % (hexs(cc), 'amiibo' if cc == b'\xf1\x10\xff\xee' else
                                               ('NDEF/em branco' if cc[0] in (0xE1, 0x00) else '?')))
    if pg(2):
        ui.text(0, 6, 'Travas estaticas: %02X %02X %s' % (pg(2)[2], pg(2)[3], '(livre)' if not (pg(2)[2] | pg(2)[3]) else 'TRAVADA'))
    if pg(130):
        d = pg(130)
        ui.text(0, 7, 'Travas dinamicas: %s %s' % (hexs(d[:3]), '(livre)' if not (d[0] | d[1]) else 'TRAVADA'))
    if pg(131) and pg(132):
        ui.text(0, 8, 'CFG0: %s  AUTH0=%02X %s' % (hexs(pg(131)), pg(131)[3], '(sem senha)' if pg(131)[3] >= 0x87 else 'c/ senha'))
        ui.text(0, 9, 'CFG1: %s' % hexs(pg(132)))
    if pg(133) is not None:
        ui.text(0, 10, 'PWD/PACK legiveis: %s / %s' % (hexs(pg(133)), hexs(pg(134) or b'')), ui.DIM, ui.BG)
    # veredito
    if n_pag < 135:
        ui.text(0, 12, 'Memoria menor que uma NTAG215:')
        ui.text(0, 13, 'NAO serve para amiibo (faltam %d pag.).' % (135 - n_pag))
    elif chip == 'NTAG215':
        ui.text(0, 12, 'NTAG215 original: boa para amiibo.')
    elif chip is None:
        ui.text(0, 12, 'Clone de NTAG215 com 135 paginas.')
        ui.text(0, 13, 'Pode funcionar; teste a escrita abaixo.')
    else:
        ui.text(0, 12, chip + ': nao e NTAG215.')
    ui.footer('Enter testa escrita   Esc volta')
    while True:
        k = ui.getkey()
        if k == 'esc':
            return
        if k == 'enter':
            break
    # teste de escrita inofensivo: regrava as paginas 4..129 com o conteudo que ja tem
    ui.footer('Nao afaste a tag!   Esc cancela')
    espera.mini()
    ui.text(0, 15, 'Teste de escrita (mesmo conteudo)...')
    recusadas = []
    erro = ''
    ok = 0
    try:
        for p in range(4, min(130, n_pag)):
            if ui.key_available() and ui.getkey() == 'esc':
                break
            atual = pg(p)
            if atual is None:
                continue
            feito = False
            for _ in range(3):
                try:
                    r.ntag_write(p, atual)
                    feito = True
                    break
                except pn532.PN532Error as e:
                    erro = str(e)
                    _reselecionar(r)
            if feito:
                ok += 1
            else:
                recusadas.append(p)
            if p % 8 == 0:
                progresso(p - 4, 126, 'Testando')
        progresso(126, 126, 'Testando')
    except Cancelado:
        pass
    ui.text(0, 19, ui.pad('Aceitas: %d   Recusadas: %d' % (ok, len(recusadas)), ui.COLS))
    if recusadas:
        ui.text(0, 20, ui.pad('Recusam escrita: ' + ' '.join(str(x) for x in recusadas[:11]), ui.COLS))
        ui.text(0, 21, ui.pad('Ultimo erro: ' + erro, ui.COLS), ui.DIM, ui.BG)
        ui.text(0, 22, 'Esta tag nao grava amiibo inteiro.')
    else:
        ui.text(0, 20, 'Todas as paginas de dados aceitam escrita.')
    ui.footer('Enter volta')
    while ui.getkey() not in ('enter', 'esc'):
        pass


def progresso(r, total, texto):
    ui.barra(ui.X0, ui.Y0 + 120, ui.COLS * 8, r / total, h=10)
    ui.text(0, 17, ui.pad('%s %d/%d' % (texto, r, total), ui.COLS))


def gravar(caminho):
    nome = caminho.rsplit('/', 1)[-1][:-4]
    try:
        dump = carregar_dump(caminho)
    except (OSError, ValueError) as e:
        ui.message('Amiibo', ['Nao consegui ler o arquivo:', str(e)])
        return
    if len(dump) < 520:
        ui.message('Amiibo', ['Arquivo invalido (%d bytes).' % len(dump), 'Um amiibo tem 540 bytes.'])
        return
    try:
        k, onde = achar_chaves(caminho)
    except (OSError, ValueError):
        k = None
    if k is None:
        i = ui.menu('Sem chaves: ' + nome[:14],
                    ['Gravar os dados (qualquer NTAG215)', 'Copia exata (tag UID gravavel)', 'Cancelar'],
                    'Setas  Enter  Esc', spacing=2,
                    header=('chaves: ' + motivo_chaves)[:ui.COLS])
        if i == 0:
            gravar_so_dados(dump, nome)
        elif i == 1:
            gravar_copia_exata(caminho, dump, nome)
        return
    # --- conferencias ANTES de qualquer contato com a tag ---
    t_ok, d_ok = amiitool.check(k, dump)
    if not (t_ok and d_ok):
        ui.message('Nao vou gravar', ['A assinatura do arquivo NAO confere', 'com as chaves (tag: %s, dados: %s).'
                                       % ('ok' if t_ok else 'FALHA', 'ok' if d_ok else 'FALHA'), '',
                                       'Chaves erradas ou arquivo invalido.', 'Nenhuma tag foi tocada.'])
        return
    # ensaio da recriptografia com um UID de teste: o resultado tem de verificar
    teste, _ = amiitool.retarget(k, dump, b'\x04\x11\x22\x33\x44\x55\x66')
    if not all(amiitool.check(k, teste)):
        ui.message('Nao vou gravar', ['Falha interna na recriptografia.', 'Nenhuma tag foi tocada.'])
        return
    if not ui.confirm('Gravar ' + nome[:20], 'Chaves ok. Gravar numa NTAG215?'):
        return
    alvo = esperar_tag('Gravar: ' + nome[:18])
    if not alvo:
        return
    uid, sak = alvo
    if not checar_ntag215(uid, sak):
        return
    r = leitor()
    ui.screen('Gravando ' + nome[:16], 'Nao afaste a tag!  Esc cancela')
    espera.mini()
    ui.text(0, 1, 'UID da tag: ' + hexs(uid))
    chip = nome_chip(r.ntag_get_version())
    ui.text(0, 2, 'Chip: ' + (chip + ' (NXP)' if chip else 'clone (sem GET_VERSION)'), ui.DIM, ui.BG)
    try:
        novo, hmac_ok = amiitool.retarget(k, dump, uid)
        if not all(amiitool.check(k, novo)):            # nunca deve acontecer; se acontecer, nao grava
            raise pn532.PN532Error('recriptografia nao verificou; nada gravado')
        ui.text(0, 6, 'Dados recriptografados p/ este UID')
        log('gravar %s em UID %s chip %s' % (nome, hexs(uid), chip))
        pwd, _ = amiitool.password(uid)
        pwd_usar = None
        if precisa_senha(r):                     # tag ja gravada antes (sem travas): autentica
            if r.ntag_pwd_auth(pwd):
                ui.text(0, 7, 'Tag ja tinha senha: autenticada.', ui.DIM, ui.BG)
                pwd_usar = pwd
            else:
                _reselecionar(r)
                raise pn532.PN532Error('tag com senha de outro UID; nao da para regravar')
        else:
            ui.text(0, 7, 'Tag sem senha (em branco).', ui.DIM, ui.BG)
        # 1) paginas de dados 3..129, conferidas uma a uma
        falhas = gravar_paginas(r, novo, range(3, 130), pwd_usar)
        if falhas:
            ui.text(0, 8, ui.pad('%d paginas nao conferiram: %s' % (len(falhas), ' '.join(str(x) for x in falhas[:8])), ui.COLS))
            ui.text(0, 9, 'Travas NAO gravadas; tente de novo.')
            raise pn532.PN532Error('dados incompletos')
        # 2) senha e PACK
        escrever_com_retry(r, 133, novo[0x214:0x218])
        escrever_com_retry(r, 134, novo[0x218:0x21C])
        # 3) configuracao: CFG1 primeiro e CFG0 (AUTH0) por ultimo, porque assim que o AUTH0
        #    e gravado a protecao por senha passa a valer para as paginas seguintes
        escrever_com_retry(r, 132, novo[0x210:0x214])
        escrever_com_retry(r, 131, novo[0x20C:0x210], pwd=pwd)
        # 4) travas: so se o usuario pedir (irreversivel). Sem elas a tag continua regravavel.
        if GRAVAR_TRAVAS:
            escrever_com_retry(r, 130, novo[0x208:0x20C])
            escrever_com_retry(r, 2, b'\x00\x00' + novo[10:12])
        else:
            ui.text(0, 9, 'Travas NAO gravadas (tag regravavel).', ui.DIM, ui.BG)
        progresso(134, 134, 'Pagina')
        # verificacao final: le a tag inteira e confere as duas assinaturas (como o Switch faz)
        ui.text(0, 18, 'Gravacao concluida. Verificando...')
        try:
            _reselecionar(r)
            lido = r.ntag_dump(135)
            vt, vd = amiitool.check(k, lido)
            log('verificacao final: tag %s dados %s' % (vt, vd))
            if vt and vd:
                ui.text(0, 19, 'Verificacao: OK, amiibo valido na tag!')
            else:
                ui.text(0, 19, 'Assinatura na tag: tag %s / dados %s' % ('ok' if vt else 'FALHA', 'ok' if vd else 'FALHA'))
                ui.text(0, 20, 'Grave de novo (tag continua regravavel).')
        except pn532.PN532Error:
            ui.text(0, 19, 'Gravado; tag saiu do alcance na releitura.')
            ui.text(0, 20, 'Confira depois em "Ler tag".')
    except Cancelado:
        ui.text(0, 19, 'Cancelado pelo usuario. Sem travas: pode gravar de novo.')
    except pn532.PN532Error as e:
        ui.text(0, 19, ui.pad('Erro: ' + str(e), ui.COLS))
        ui.text(0, 20, 'Sem travas: basta gravar de novo.')
    ui.footer('Enter volta')
    while ui.getkey() not in ('enter', 'esc'):
        pass


LOG = RAIZ + '/log.txt'


def log(msg):
    """Registra uma linha em /sd/amiibo/log.txt (para diagnostico). Nunca interrompe a gravacao."""
    try:
        t = time.localtime()
        with open(LOG, 'a') as f:
            f.write('%02d:%02d:%02d %s\n' % (t[3], t[4], t[5], msg))
    except OSError:
        pass


def precisa_senha(r):
    """True se a tag tem protecao por senha nas paginas de dados (AUTH0 em CFG0 <= 129).
    Numa NTAG215 em branco AUTH0 = FF: nao ha senha, e mandar PWD_AUTH so atrapalha
    (a recusa derruba a tag para o estado inativo)."""
    try:
        cfg = r.ntag_read(131)
        return cfg[3] <= 129
    except pn532.PN532Error:
        return False


def _reselecionar(r, pwd=None):
    """Re-seleciona a tag (InListPassiveTarget) e, so se houver senha, autentica de novo."""
    for _ in range(3):
        if r.read_uid(300):
            if pwd:
                r.ntag_pwd_auth(pwd)
            return True
        time.sleep_ms(100)
    return False


class Cancelado(Exception):
    pass


def gravar_paginas(r, dados, paginas, pwd=None, passes=4, texto='Pagina'):
    """Escreve as paginas listadas a partir de `dados` (dump 540 B), relendo e repetindo
    o que nao conferiu. Devolve a lista das paginas que nao foi possivel gravar.
    Esc cancela (levanta Cancelado). Se mais da metade falhar numa passada, para e informa."""
    pendentes = list(paginas)
    total = len(pendentes)
    ultimo_erro = ''
    log('gravar_paginas: %d paginas, senha %s' % (total, 'sim' if pwd else 'nao'))
    for passe in range(passes):
        if not pendentes:
            break
        if passe:
            _reselecionar(r, pwd)
            ui.text(0, 16, ui.pad('Passada %d: %d pendentes: %s' % (passe + 1, len(pendentes),
                                  ' '.join(str(x) for x in pendentes[:9])), ui.COLS), ui.DIM, ui.BG)
            log('passada %d: pendentes %s' % (passe + 1, ' '.join(str(x) for x in pendentes)))
        erros = 0
        for n, p in enumerate(pendentes):
            if ui.key_available() and ui.getkey() == 'esc':
                raise Cancelado()
            try:
                r.ntag_write(p, dados[p * 4:p * 4 + 4])
            except pn532.PN532Error as e:
                erros += 1
                ultimo_erro = str(e)
                ui.text(0, 15, ui.pad('pag %d: %s' % (p, ultimo_erro), ui.COLS), ui.DIM, ui.BG)
                log('escrita pag %d: %s' % (p, ultimo_erro))
                _reselecionar(r, pwd)
                if erros > len(pendentes) // 2 and erros >= 8:
                    ui.text(0, 16, ui.pad('Muitas falhas (%d). Ultimo erro: %s' % (erros, ultimo_erro), ui.COLS))
                    log('abortado: muitas falhas (%d)' % erros)
                    return pendentes[n:]
            if n % 8 == 0:
                progresso(total - len(pendentes) + n, total, texto)
        # confere lendo 4 paginas por vez
        _reselecionar(r, pwd)
        lidos = {}
        restantes = []
        for p in pendentes:
            base = p - (p % 4)
            if base not in lidos:
                bloco = None
                for _ in range(3):
                    try:
                        bloco = r.ntag_read(base)
                        break
                    except pn532.PN532Error as e:
                        ultimo_erro = str(e)
                        log('leitura pag %d: %s' % (base, ultimo_erro))
                        _reselecionar(r, pwd)
                lidos[base] = bloco
            bloco = lidos[base]
            off = (p - base) * 4
            esperado = bytes(dados[p * 4:p * 4 + 4])
            if bloco is None:
                restantes.append(p)
            elif bloco[off:off + 4] != esperado:
                restantes.append(p)
                log('pag %d nao confere: lido %s esperado %s' % (p, hexs(bloco[off:off + 4]), hexs(esperado)))
                ui.text(0, 15, ui.pad('pag %d lido %s != %s' % (p, hexs(bloco[off:off + 4]), hexs(esperado)), ui.COLS), ui.DIM, ui.BG)
        pendentes = restantes
        progresso(total - len(pendentes), total, texto)
    if pendentes:
        ui.text(0, 16, ui.pad('Nao conferiram: ' + ' '.join(str(x) for x in pendentes[:10]), ui.COLS))
        log('FIM com pendentes: ' + ' '.join(str(x) for x in pendentes))
    else:
        log('FIM: todas conferiram')
    return pendentes


def ler_com_retry(r, page, tentativas=4):
    ultimo = None
    for t in range(tentativas):
        try:
            return r.ntag_read(page)
        except pn532.PN532Error as e:
            ultimo = e
            time.sleep_ms(80)
            r.read_uid(300)
    raise ultimo


def escrever_com_retry(r, page, data, tentativas=3, pwd=None):
    """Escreve uma pagina; em timeout (0x01) ou perda da tag, re-seleciona (e re-autentica,
    se houver senha) e tenta de novo."""
    ultimo = None
    for t in range(tentativas):
        try:
            r.ntag_write(page, data)
            return
        except pn532.PN532Error as e:
            ultimo = e
            log('escrita pag %d: %s' % (page, str(e)))
            time.sleep_ms(50)
            _reselecionar(r, pwd)
    raise ultimo


def reaproximar(r, texto_linha):
    """Espera a tag sumir e voltar (necessario em tags magic que trocam o UID na hora)."""
    ui.text(0, texto_linha, ui.pad('Afaste a tag e aproxime de novo...', ui.COLS))
    t0 = time.ticks_ms()
    while r.read_uid(200) and time.ticks_diff(time.ticks_ms(), t0) < 8000:
        pass
    while True:
        a = r.read_uid(300)
        if a:
            ui.text(0, texto_linha, ' ' * ui.COLS)
            return a
        if ui.key_available() and ui.getkey() == 'esc':
            raise pn532.PN532Error('cancelado')


def gravar_copia_exata(caminho, dump, nome):
    """Modo sem chaves: escreve o dump como esta, inclusive o UID (paginas 0-2).
    Funciona apenas em NTAG215 com UID gravavel ("magic"); numa tag comum a escrita
    da pagina 0 e recusada e o processo para antes de alterar o resto."""
    alvo = esperar_tag('Copia exata: ' + nome[:14])
    if not alvo:
        return
    uid, sak = alvo
    if not checar_ntag215(uid, sak):
        return
    r = leitor()
    ui.screen('Gravando ' + nome[:16], 'Nao afaste a tag!')
    espera.mini()
    ui.text(0, 1, 'UID da tag:  ' + hexs(uid))
    ui.text(0, 2, 'UID do .bin: ' + hexs(amiitool.uid_from_tag(dump)))
    try:
        # 1) UID (paginas 0-2): so tags magic aceitam
        try:
            for p in (0, 1, 2):
                try:
                    escrever_com_retry(r, p, dump[p * 4:p * 4 + 4])
                except pn532.PN532Error:
                    if p == 0:
                        raise
                    # pagina 0 foi aceita; a tag pode ter trocado o UID e sumido: reaproximar
                    reaproximar(r, 6)
                    escrever_com_retry(r, p, dump[p * 4:p * 4 + 4])
        except pn532.PN532Error:
            ui.text(0, 4, 'A tag nao aceitou gravar o UID (nao e magic).')
            ui.footer('Enter grava so os dados   Esc cancela')
            while True:
                k = ui.getkey()
                if k == 'esc':
                    raise pn532.PN532Error('cancelado, nada alterado')
                if k == 'enter':
                    break
            ui.footer('Nao afaste a tag!')
            espera.mini()
            ui.text(0, 5, 'Gravando so as paginas de dados...')
            falhas = gravar_paginas(r, dump, range(3, 130))
            if falhas:
                ui.text(0, 8, ui.pad('Nao conferiram: %s' % ' '.join(str(x) for x in falhas[:10]), ui.COLS))
            ui.text(0, 18, 'Gravacao concluida. Verificando...')
            try:
                lido = ler_com_retry(r, 21)
                ok = lido[0:8] == amiitool.amiibo_id(dump)
                ui.text(0, 19, 'Verificacao: ' + ('dados gravados e relidos OK' if ok else 'releitura diferente'))
            except pn532.PN532Error:
                ui.text(0, 19, 'Gravado; tag saiu do alcance na releitura.')
            ui.text(0, 20, 'UID original mantido; sem travas.', ui.DIM, ui.BG)
            raise pn532.PN532Error('')
        # confere se o UID realmente mudou (algumas magic so mostram apos reaproximar)
        novo = r.read_uid(500)
        if not novo or novo[0] != amiitool.uid_from_tag(dump):
            novo = reaproximar(r, 6)
        if not novo or novo[0] != amiitool.uid_from_tag(dump):
            ui.text(0, 4, 'UID nao mudou: tag nao e magic.')
            raise pn532.PN532Error('UID fixo')
        ui.text(0, 4, 'UID gravado: tag magic confirmada')
        # 2) dados 3..129
        for p in range(3, 130):
            escrever_com_retry(r, p, dump[p * 4:p * 4 + 4])
            if p % 8 == 0:
                progresso(p, 134, 'Pagina')
        # 3) senha/PACK do UID original (o dump costuma vir com zeros)
        pwd, pack_ = amiitool.password(amiitool.uid_from_tag(dump))
        escrever_com_retry(r, 133, pwd)
        escrever_com_retry(r, 134, pack_ + b'\x00\x00')
        # 4) configuracao e travas
        escrever_com_retry(r, 131, dump[0x20C:0x210])
        escrever_com_retry(r, 132, dump[0x210:0x214])
        escrever_com_retry(r, 130, dump[0x208:0x20C])
        escrever_com_retry(r, 2, dump[8:12])
        progresso(134, 134, 'Pagina')
        ui.text(0, 18, 'Gravacao concluida. Verificando...')
        try:
            lido = ler_com_retry(r, 21)
            ok = lido[0:8] == amiitool.amiibo_id(dump)
            ui.text(0, 19, 'Verificacao: ' + ('OK, amiibo gravado!' if ok else 'ID diferente'))
        except pn532.PN532Error:
            ui.text(0, 19, 'Gravado; tag saiu do alcance na releitura.')
    except Cancelado:
        ui.text(0, 19, 'Cancelado pelo usuario.')
    except pn532.PN532Error as e:
        ui.text(0, 19, ui.pad('Parado: ' + str(e), ui.COLS))
    ui.footer('Enter volta')
    while ui.getkey() not in ('enter', 'esc'):
        pass


def gravar_so_dados(dump, nome):
    """Escreve apenas as paginas de dados (3..129) do dump numa NTAG215, sem UID, senha,
    configuracao nem travas. A tag continua regravavel. O Switch tende a rejeitar
    (a assinatura do .bin pertence ao UID original), mas serve para testar o fluxo."""
    if not ui.confirm('So os dados', 'Switch pode rejeitar (UID diferente). Gravar?'):
        return
    alvo = esperar_tag('Dados: ' + nome[:18])
    if not alvo:
        return
    uid, sak = alvo
    if not checar_ntag215(uid, sak):
        return
    r = leitor()
    ui.screen('Gravando ' + nome[:16], 'Nao afaste a tag!')
    espera.mini()
    ui.text(0, 1, 'UID da tag:  ' + hexs(uid))
    ui.text(0, 2, 'Modo: so dados, tag fica regravavel')
    try:
        pwd, _ = amiitool.password(uid)
        pwd_usar = None
        if precisa_senha(r):                      # caso a tag ja tenha senha de uma tentativa anterior
            if r.ntag_pwd_auth(pwd):
                pwd_usar = pwd
            else:
                _reselecionar(r)
        falhas = gravar_paginas(r, dump, range(3, 130), pwd_usar)
        if falhas:
            ui.text(0, 8, ui.pad('Nao conferiram: %s' % ' '.join(str(x) for x in falhas[:10]), ui.COLS))
        ui.text(0, 18, 'Gravacao concluida. Verificando...')
        try:
            lido = ler_com_retry(r, 21)
            ok = lido[0:8] == amiitool.amiibo_id(dump)
            ui.text(0, 19, 'Verificacao: ' + ('dados gravados e relidos OK' if ok else 'releitura diferente'))
        except pn532.PN532Error:
            ui.text(0, 19, 'Gravado; tag saiu do alcance na releitura.')
        ui.text(0, 20, 'Sem travas: pode regravar depois.', ui.DIM, ui.BG)
    except Cancelado:
        ui.text(0, 19, 'Cancelado pelo usuario.')
    except pn532.PN532Error as e:
        if str(e):
            ui.text(0, 19, ui.pad('Parado: ' + str(e), ui.COLS))
    ui.footer('Enter volta')
    while ui.getkey() not in ('enter', 'esc'):
        pass


def ler_tag():
    alvo = esperar_tag('Ler tag')
    if not alvo:
        return
    uid, sak = alvo
    ui.screen('Tag lida', 'S salva .bin   N salva .nfc   Enter volta')
    ui.text(0, 1, 'UID:  ' + hexs(uid))
    ui.text(0, 2, 'Tipo: ' + pn532.tipo_cartao(sak))
    r = leitor()
    dump = None
    if sak == 0x00:
        try:
            dump = r.ntag_dump(135)
            aid = amiitool.amiibo_id(dump)
            ui.text(0, 4, 'Amiibo ID: ' + hexs(aid))
            ui.text(0, 5, 'Personagem: %02X%02X  Serie: %02X' % (aid[0], aid[1], aid[6]))
            try:
                t_ok, d_ok = amiitool.check(chaves(), dump)
                ui.text(0, 7, 'Assinatura tag:   ' + ('ok' if t_ok else 'FALHA'))
                ui.text(0, 8, 'Assinatura dados: ' + ('ok' if d_ok else 'FALHA'))
                if dump[0x54:0x5C] == b'\x00' * 8:
                    ui.text(0, 9, '(tag parece em branco)', ui.DIM, ui.BG)
            except (OSError, ValueError):
                ui.text(0, 7, 'Sem key_retail.bin: nao verificado', ui.DIM, ui.BG)
        except pn532.PN532Error as e:
            ui.text(0, 4, 'Leitura parcial: ' + str(e))
    else:
        ui.text(0, 4, 'Nao e NTAG215; nada a ler.')
    while True:
        k = ui.getkey()
        if k in ('enter', 'esc'):
            return
        if k in ('s', 'S', 'n', 'N') and dump:
            try:
                try:
                    os.mkdir(BACKUP)
                except OSError:
                    pass
                base = BACKUP + '/' + ''.join('%02X' % x for x in uid)
                if k in ('n', 'N'):
                    nome = base + '.nfc'
                    salvar_nfc(nome, dump, uid)
                else:
                    nome = base + '.bin'
                    with open(nome, 'wb') as f:
                        f.write(dump)
                ui.text(0, 9, ui.pad('Salvo em ' + nome.replace(storage.MOUNT, ''), ui.COLS))
            except OSError as e:
                ui.text(0, 9, 'Erro ao salvar: ' + str(e))


def verificar(caminho=None):
    """Abre um .bin e confere a assinatura com as chaves: o teste definitivo de chaves + arquivo."""
    if caminho is None:
        caminho = navegar(RAIZ)
    if not caminho:
        return
    nome = caminho.rsplit('/', 1)[-1][:-4]
    try:
        dump = carregar_dump(caminho)
        try:
            k, onde = achar_chaves(caminho)
            plain, ok = amiitool.unpack(k, dump)
        except (OSError, ValueError):
            k, onde, ok = None, 'nenhuma', None
        aid = amiitool.amiibo_id(dump)
        parece = len(dump) in (540, 572) and dump[0] == 0x04 and dump[12:16] == b'\xf1\x10\xff\xee'
        ui.message('Verificar: ' + nome[:18], [
            'Tamanho: %d bytes %s' % (len(dump), '(ok)' if len(dump) in (540, 572) else '(esperado 540)'),
            'Formato: ' + ('dump NTAG215 ok' if parece else 'NAO parece dump NTAG215!'),
            'Inicio: ' + hexs(dump[:8]),
            'UID original: ' + hexs(amiitool.uid_from_tag(dump)),
            'Amiibo ID: ' + hexs(aid),
            'Chaves: ' + onde.replace(storage.MOUNT, '')[:30],
            '',
            'Assinatura: ' + ('nao verificada (sem chaves)' if ok is None else
                              ('VALIDA - chaves e arquivo ok' if ok else 'INVALIDA')),
            '' if ok or ok is None else 'Chaves erradas ou arquivo alterado.',
        ])
    except (OSError, ValueError) as e:
        ui.message('Verificar', ['Nao foi possivel verificar:', str(e)])


def autoteste():
    """Testa a criptografia no proprio ESP32 com um .bin, sem usar tag."""
    caminho = navegar(RAIZ)
    if not caminho:
        return
    try:
        dump = carregar_dump(caminho)
        k, onde = achar_chaves(caminho)
        espera.abrir('Autoteste', 'Calculando no ESP32')
        ok1, ok2, ms = amiitool.selftest(k, dump)
        t_ok, d_ok = amiitool.check(k, dump)
        linhas = [
            'Arquivo: ' + caminho.rsplit('/', 1)[-1][:28],
            'Chaves: ' + onde.replace(storage.MOUNT, '')[:28],
            '',
            'Original - tag: %s  dados: %s' % ('ok' if t_ok else 'FALHA', 'ok' if d_ok else 'FALHA'),
            'Reempacotado: ' + ('ok' if ok2 else 'FALHA'),
            'Tempo: %d ms' % ms,
            '',
        ]
        if ok2 and t_ok and d_ok:
            linhas += ['RESULTADO: TUDO OK.', 'Chaves, arquivo e criptografia certos.', 'Pode gravar numa tag nova.']
        elif ok2:
            linhas += ['RESULTADO: chaves nao batem com', 'este arquivo (ou arquivo invalido).']
        else:
            linhas += ['RESULTADO: erro na criptografia', 'do Mirim. Avise o desenvolvedor.']
        ui.message('Autoteste', linhas)
    except (OSError, ValueError) as e:
        ui.message('Autoteste', ['Nao foi possivel:', str(e)])


def reparar():
    """Tenta recuperar uma tag ja gravada: autentica com a senha derivada do UID e regrava
    tudo com os dados certos. Paginas travadas (OTP) sao puladas e contadas."""
    caminho = navegar(RAIZ)
    if not caminho:
        return
    nome = caminho.rsplit('/', 1)[-1][:-4]
    try:
        dump = carregar_dump(caminho)
        k, onde = achar_chaves(caminho)
    except (OSError, ValueError) as e:
        ui.message('Reparar', ['Preciso do .bin e das chaves:', str(e)])
        return
    alvo = esperar_tag('Reparar: ' + nome[:16])
    if not alvo:
        return
    uid, sak = alvo
    if sak != 0x00 or len(uid) != 7:
        ui.message('Reparar', ['Nao e NTAG215.'])
        return
    r = leitor()
    ui.screen('Reparando ' + nome[:14], 'Nao afaste a tag!')
    espera.mini()
    ui.text(0, 1, 'UID: ' + hexs(uid))
    try:
        novo, ok = amiitool.retarget(k, dump, uid)
        pwd, pack_ = amiitool.password(uid)
        pwd_usar = None
        if precisa_senha(r):
            pk = r.ntag_pwd_auth(pwd)
            if pk:
                pwd_usar = pwd
            else:
                _reselecionar(r)
            ui.text(0, 2, 'Senha: ' + ('aceita (PACK %s)' % hexs(pk) if pk else 'recusada, seguindo'))
        else:
            ui.text(0, 2, 'Senha: tag sem senha')
        falhas = gravar_paginas(r, novo, range(3, 130), pwd_usar)
        # senha/PACK de novo (caso a tag esteja sem) — sem mexer em travas nem CFG
        for p, d in ((133, novo[0x214:0x218]), (134, novo[0x218:0x21C])):
            try:
                r.ntag_write(p, d)
            except pn532.PN532Error:
                pass
        lido = r.ntag_dump(135)
        t_ok, d_ok = amiitool.check(k, lido)
        ui.text(0, 17, 'Paginas recusadas: %d' % len(falhas))
        if falhas:
            ui.text(0, 18, ui.pad('travadas: ' + ' '.join(str(x) for x in falhas[:12]) + ('...' if len(falhas) > 12 else ''), ui.COLS))
        ui.text(0, 19, 'Assinatura tag: %s   dados: %s' % ('ok' if t_ok else 'FALHA', 'ok' if d_ok else 'FALHA'))
        ui.text(0, 20, 'Tag recuperada!' if (t_ok and d_ok) else 'Nao deu: paginas travadas com dados errados.')
    except Cancelado:
        ui.text(0, 19, 'Cancelado pelo usuario.')
    except pn532.PN532Error as e:
        ui.text(0, 19, ui.pad('Parado: ' + str(e), ui.COLS))
    ui.footer('Enter volta')
    while ui.getkey() not in ('enter', 'esc'):
        pass


def selar():
    """Grava os bytes de trava numa tag ja gravada como amiibo (torna-a identica a uma original).
    IRREVERSIVEL: depois disso a tag nunca mais pode ser regravada."""
    if not ui.confirm('Selar tag', 'IRREVERSIVEL. A tag nunca mais sera regravada.'):
        return
    if not ui.confirm('Selar tag', 'Tem certeza? Enter = sim, Esc = nao'):
        return
    alvo = esperar_tag('Selar tag')
    if not alvo:
        return
    uid, sak = alvo
    r = leitor()
    ui.screen('Selar tag', 'aguarde...')
    espera.mini()
    ui.text(0, 1, 'UID: ' + hexs(uid))
    try:
        # 1) a tag precisa estar inteira e valida ANTES de qualquer trava
        p130 = r.ntag_read(130)
        if p130[7] >= 0x87:
            ui.message('Selar', ['Esta tag nao tem configuracao de amiibo', '(AUTH0). Grave um amiibo nela antes.'])
            return
        if p130[0] | p130[1] | p130[2]:
            ui.message('Selar', ['Esta tag ja esta selada.'])
            return
        ui.text(0, 2, 'Lendo a tag inteira...')
        lido = r.ntag_dump(135)
        if lido[12:16] != b'\xf1\x10\xff\xee':
            ui.message('Selar', ['CC errado (%s).' % hexs(lido[12:16]), 'Nao vou selar.'])
            return
        try:
            k = chaves()
        except (OSError, ValueError):
            ui.message('Selar', ['Preciso das chaves para conferir a', 'assinatura antes de selar. Nao vou selar.'])
            return
        t_ok, d_ok = amiitool.check(k, lido)
        if not (t_ok and d_ok):
            ui.message('Selar', ['Assinatura na tag: tag %s / dados %s' % ('ok' if t_ok else 'FALHA', 'ok' if d_ok else 'FALHA'),
                                 '', 'Nao vou selar uma tag com dados errados.', 'Grave o amiibo de novo primeiro.'])
            return
        pwd, pack_ = amiitool.password(uid)
        if r.ntag_pwd_auth(pwd) != pack_:
            _reselecionar(r)
            ui.message('Selar', ['Senha/PACK da tag nao conferem com o UID.', 'Nao vou selar. Grave de novo.'])
            return
        ui.text(0, 3, 'Assinaturas ok, senha ok. Selando...')
        log('selar UID %s' % hexs(uid))
        # 2) travas dinamicas (pagina 130) e estaticas (pagina 2, preservando os 2 primeiros bytes)
        escrever_com_retry(r, 130, b'\x01\x00\x0f' + lido[0x20B:0x20C], pwd=pwd)
        p2 = lido[8:12]
        escrever_com_retry(r, 2, bytes([p2[0], p2[1], 0x0F, 0xE0]), pwd=pwd)
        p2n = r.ntag_read(0)[8:12]
        p130n = r.ntag_read(128)[8:12]
        log('selado: pag2 %s pag130 %s' % (hexs(p2n), hexs(p130n)))
        ui.message('Selar', ['Travas gravadas.', 'Pag 2:   ' + hexs(p2n), 'Pag 130: ' + hexs(p130n), '',
                             'Tag identica a um amiibo original.', 'Pode usar no Switch.'])
    except pn532.PN532Error as e:
        ui.message('Selar', ['Erro: ' + str(e)])


def excluir(caminho):
    nome = caminho.rsplit('/', 1)[-1]
    if not ui.confirm('Excluir', 'Apagar %s? Nao da para desfazer.' % nome[:24]):
        return False
    try:
        os.remove(caminho)
        ui.message('Excluir', ['Apagado: ' + nome])
        return True
    except OSError as e:
        ui.message('Excluir', ['Nao foi possivel apagar:', str(e)])
        return False


def acoes_arquivo(caminho):
    """Submenu de um .bin/.nfc escolhido no navegador."""
    nome = caminho.rsplit('/', 1)[-1]
    sel = 0
    while True:
        i = ui.menu(nome[:24], ['Gravar na tag', 'Verificar', 'Excluir arquivo', 'Voltar'],
                    'Setas  Enter  Esc volta', sel=sel, spacing=2)
        if i is None or i == 3:
            return
        sel = i
        if i == 0:
            gravar(caminho)
        elif i == 1:
            verificar(caminho)
        elif i == 2:
            if excluir(caminho):
                return


def run():
    if not storage.mounted():
        ui.message('Amiibo', ['Cartao SD nao montado.'])
        return
    try:
        ic, v, rv, _ = leitor().firmware()
        versao = 'PN532 v%d.%d' % (v, rv)
    except Exception as e:
        ui.message('Amiibo', ['Leitor PN532 nao encontrado.', '', 'Confira SDA->D5, SCL->D4, 3V3, GND',
                              'e as chaves DIP em I2C (SW1 ON, SW2 OFF).', '', 'Erro: ' + str(e)])
        return
    try:
        achar_chaves()
        cab = 'chaves: ok'
    except (OSError, ValueError) as e:
        cab = 'chaves: ' + str(e)
    sel = 0
    while True:
        i = ui.menu('Amiibo', ['Arquivos (gravar/verificar/excluir)', 'Ler tag', 'Diagnostico da tag',
                               'Autoteste da criptografia', 'Tentar reparar tag',
                               'Selar tag (travas, irreversivel)', 'Voltar'],
                    right=versao, sel=sel, spacing=2,
                    header=cab[:ui.COLS])
        if i is None or i == 6:
            return
        sel = i
        if i == 0:
            while True:
                caminho = navegar(RAIZ)
                if not caminho:
                    break
                acoes_arquivo(caminho)
        elif i == 1:
            ler_tag()
        elif i == 2:
            diagnostico()
        elif i == 3:
            autoteste()
        elif i == 4:
            reparar()
        else:
            selar()