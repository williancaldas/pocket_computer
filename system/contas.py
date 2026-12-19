# contas.py — app "Contas" (categoria Estudo): matematica rapida contra o relogio, com recorde por nivel
#
# 60 segundos por rodada. A resposta certa passa sozinha para a proxima conta; Enter desiste da conta
# (ou confirma uma errada), mostra o resultado e tira 2 segundos.

import time
import ui, storage, quiz
import painel as P

TEMPO = 60
MULTA = 2
NIVEIS = (('facil', 'Facil', 'ate 20 e tabuada ate 5'),
          ('medio', 'Medio', 'ate 100, tabuada ate 10 e divisao'),
          ('dificil', 'Dificil', 'ate 999, 2 digitos vezes 1 e %'))


def conta(nivel):
    """(texto, resultado): o resultado e sempre um inteiro de zero para cima."""
    r = quiz.sorteio
    op = r(0, 2) if nivel == 'facil' else r(0, 3) if nivel == 'medio' else r(0, 4)
    if op < 2:
        m = {'facil': 10, 'medio': 50, 'dificil': 499}[nivel]
        a, b = r(m // 10, m), r(m // 10, m)
        if op == 0:
            return '%d + %d' % (a, b), a + b
        return '%d - %d' % (a + b, b), a                        # volta da soma: nunca da negativo
    if op == 2:
        a, b = {'facil': (r(1, 5), r(1, 10)), 'medio': (r(2, 10), r(2, 10)), 'dificil': (r(11, 99), r(3, 9))}[nivel]
        return '%d x %d' % (a, b), a * b
    if op == 3:
        a, b = (r(2, 10), r(2, 10)) if nivel == 'medio' else (r(11, 40), r(3, 9))
        return '%d : %d' % (a * b, b), a
    p = (5, 10, 15, 20, 25, 30, 50, 75)[r(0, 7)]
    n = r(1, 20) * 20
    return '%d%% de %d' % (p, n), p * n // 100


def joga(nivel, nome, recorde):
    """Uma rodada. Devolve (acertos, [contas erradas]) ou None (Esc)."""
    certas, erradas, ultima = 0, [], ''
    texto, res = conta(nivel)
    buf, visto = '', None
    fim = time.ticks_add(time.ticks_ms(), TEMPO * 1000)
    while True:
        falta = time.ticks_diff(fim, time.ticks_ms())
        if falta <= 0:
            return certas, erradas
        seg = (falta + 999) // 1000
        if (seg, buf, texto) != visto:
            visto = (seg, buf, texto)
            P.moldura('CONTAS', nome.upper(), P.DIM, rodape='Enter desiste  Esc sai')
            P.texto('TEMPO', 8, 22, P.DIM)
            P.digitos('%02d' % seg, 8, 36, P.LARANJA if seg <= 10 else P.BRANCO, 5)
            P.texto('CERTAS', 112, 22, P.DIM)
            P.digitos('%02d' % certas, 112, 36, P.VERDE, 5)
            P.texto('RECORDE', P.DX, 22, P.DIM)
            P.digitos('%02d' % recorde, P.DX, 36, P.CINZA, 5)
            P.barra(8, 70, P.W - 16, falta / (TEMPO * 1000), P.LARANJA if seg <= 10 else P.VERDE, 5)
            P.quadro(8, 84, P.W - 16, 106)
            P.grande(texto, 98, P.BRANCO, 4)
            P.centro('=', 138, P.DIM)
            P.grande(buf, 152, P.VERDE, 3)
            P.c.rect(160 + len(buf) * 12 + 2 if buf else 148, 174, 24, 3, P.VERDE, True)     # cursor
            P.texto(ultima, 12, 202, P.LARANJA)
            P.mostra()
        t0 = time.ticks_ms()
        k = ui.getkey_timeout(100)
        if k is None:
            continue
        if k == 'alarme':                                       # o tempo parado na janela do alarme nao conta
            fim = time.ticks_add(fim, time.ticks_diff(time.ticks_ms(), t0))
            visto = None
        elif k == 'esc':
            return None
        elif k in ('\x08', '\x7f'):
            buf = buf[:-1]
        elif k == 'enter':
            ultima = 'Era %s = %d   -%d s' % (texto, res, MULTA)
            erradas.append('%s = %d' % (texto, res))
            fim = time.ticks_add(fim, -MULTA * 1000)
            buf = ''
        elif len(k) == 1 and '0' <= k <= '9' and len(buf) < 5:
            buf += k
            if int(buf) == res:
                certas += 1
                buf = ultima = ''
        else:
            continue
        if not buf and (k == 'enter' or len(k) == 1 and '0' <= k <= '9'):
            antes = texto
            while texto == antes:
                texto, res = conta(nivel)


def resultado(nome, certas, erradas, antes, salvou):
    novo = certas > (antes or 0)
    while True:
        P.moldura('CONTAS', nome.upper(), P.DIM, rodape='Enter de novo  Esc volta')
        for x, t, n, cor in ((8, 'CERTAS', certas, P.VERDE), (112, 'ERRADAS', len(erradas), P.CINZA),
                             (216, 'RECORDE', max(certas, antes or 0), P.BRANCO)):
            P.texto(t, x, 26, P.DIM)
            P.digitos('%02d' % n, x, 40, cor, 6)
        if novo:
            P.texto('NOVO RECORDE!' + ('  Antes: %d' % antes if antes else ''), 8, 84, P.VERDE)
        elif antes:
            P.texto('Faltaram %d para bater o recorde' % (antes - certas + 1), 8, 84, P.TXT)
        if not salvou:
            P.texto('Sem cartao SD: o recorde nao foi salvo', 8, 98, P.LARANJA)
        if erradas:
            P.texto('PARA TREINAR', 8, 120, P.DIM)
            for i, e in enumerate(erradas[:14]):
                P.texto(e, 8 + i % 2 * 156, 134 + i // 2 * 12, P.TXT, 19)
        P.mostra()
        k = ui.getkey()
        if k == 'enter':
            return True
        if k == 'esc':
            return False


def run():
    if not storage.mounted():
        storage.mount()
    sel = 0
    try:
        while True:
            rec = quiz.recordes('contas')
            sel = P.lista('CONTAS', [('%s   recorde %d' % (n, rec[c]) if c in rec else n, d) for c, n, d in NIVEIS], sel,
                          sub='%d segundos. Escolha o nivel:' % TEMPO, rodape='setas  Enter comeca  Esc volta')
            if sel is None:
                return
            chave, nome, _ = NIVEIS[sel]
            while True:
                r = joga(chave, nome, quiz.recordes('contas').get(chave, 0))
                if r is None:
                    break
                P.texto('TEMPO!', 136, 202, P.LARANJA)
                P.mostra()
                time.sleep_ms(900)
                ui.flush_keys()                                 # o que ainda estava sendo digitado
                antes, salvou = quiz.guarda('contas', chave, r[0])
                if not resultado(nome, r[0], r[1], antes, salvou):
                    break
    finally:
        P.soltar()
