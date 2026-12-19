# morse.py — app "Morse" (categoria Estudo): ler o codigo piscando na tela e transmitir com . e -
#
# Comeca com 4 letras; cada rodada com 13 certas em 15 libera mais duas. Tempos do codigo: ponto = 1,
# traco = 3, espaco dentro da letra = 1 (em unidades de `ms`). O ponto e um quadrado e o traco uma barra;
# com a ajuda ligada, os sinais que ja passaram continuam desenhados embaixo.

import time
import ui, storage, tema, quiz
import painel as P

ORDEM = 'ETAINMSORKDGUWHLPVFBCJZXYQ0123456789'          # das mais comuns e curtas para as outras
MORSE = dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789',
                 ('.- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- .--. --.- .-. ... - ..- ...- .-- -..- -.-- --.. '
                  '----- .---- ..--- ...-- ....- ..... -.... --... ---.. ----.').split()))
RITMOS = (('muito lento', 800), ('lento', 500), ('medio', 300), ('rapido', 180), ('muito rapido', 100))
TOTAL, PASSA = 15, 13                                    # letras por rodada e certas para liberar mais


def codigo(cod, y, cor, u=8):
    """Desenha pontos e tracos no centro da tela."""
    x = (P.W - sum([(3 if s == '-' else 1) * u + u for s in cod]) + u) // 2
    for s in cod:
        w = 3 * u if s == '-' else u
        P.c.rect(x, y, w, u, cor, True)
        x += w + u


def espera(ms):
    """Espera `ms`; devolve a tecla, se vier uma antes."""
    fim = time.ticks_add(time.ticks_ms(), ms)
    while True:
        falta = time.ticks_diff(fim, time.ticks_ms())
        if falta <= 0:
            return None
        k = ui.getkey_timeout(falta)
        if k:
            return k


def pisca(cod, ms, ajuda):
    """Pisca a letra, direto no display. Devolve a tecla, se a resposta vier antes do fim."""
    lcd = ui.lcd()
    x = (P.W - sum([48 if s == '-' else 24 for s in cod]) + 12) // 2
    for s in cod:
        w = 168 if s == '-' else 44
        lcd.fill_rect((P.W - w) // 2, 58, w, 44, tema.VERDE)
        k = espera(ms * (3 if s == '-' else 1))
        lcd.fill_rect((P.W - w) // 2, 58, w, 44, tema.PAINEL)
        if ajuda:
            lcd.fill_rect(x, 134, 36 if s == '-' else 12, 12, tema.TXT)
            x += 48 if s == '-' else 24
        k = k or espera(ms)
        if k:
            return k


def sorteia(letras, antes):
    """As quatro mais novas saem mais vezes; nunca a mesma duas vezes seguidas."""
    while True:
        l = letras[quiz.sorteio(0, len(letras) - 1)] if quiz.sorteio(0, 1) else letras[-quiz.sorteio(1, 4)]
        if l != antes:
            return l


def mostra_letras(n):
    """Antes da rodada: as quatro letras mais novas com o codigo. False = Esc."""
    while True:
        P.moldura('RECEBER', rodape='Enter comeca  Esc volta')
        P.texto('Olhe bem estas letras:', 8, 24, P.TXT)
        for i, l in enumerate(ORDEM[n - 4:n]):
            y = 42 + i * 36
            P.c.text2(l, 40, y, P.VERDE, 3)
            x = 100
            for s in MORSE[l]:
                w = 36 if s == '-' else 12
                P.c.rect(x, y + 6, w, 12, P.BRANCO, True)
                x += w + 12
        P.texto('Quadrado = ponto    barra = traco', 8, 192, P.DIM)
        P.texto('Na rodada, setas mudam a velocidade', 8, 206, P.DIM)
        P.mostra()
        k = ui.getkey()
        if k in ('enter', 'esc'):
            return k == 'enter'


def receber(n, ritmo, ajuda):
    """Devolve (certas ou None se saiu com Esc, ritmo)."""
    letras = ORDEM[:n]
    certas, l = 0, ''
    if not mostra_letras(n):
        return None, ritmo
    for r in range(TOTAL):
        l = sorteia(letras, l)
        while True:
            P.moldura('RECEBER', '%d/%d  %d CERTAS' % (r + 1, TOTAL, certas), rodape='Letra responde  Espaco repete')
            P.quadro(8, 24, P.W - 16, 140, False)
            P.centro('Que letra e esta?', 174, P.TXT)
            for i in range(0, n, 18):
                P.centro(' '.join(letras[i:i + 18]), 188 + i // 18 * 11, P.DIM)
            P.centro('setas: %s' % RITMOS[ritmo][0], 212, P.CINZA)
            P.mostra()
            k = espera(900) or pisca(MORSE[l], RITMOS[ritmo][1], ajuda) or ui.getkey()
            if k == 'esc':
                return None, ritmo
            if k in ('left', 'down'):
                ritmo = max(0, ritmo - 1)
            elif k in ('right', 'up'):
                ritmo = min(len(RITMOS) - 1, ritmo + 1)
            elif len(k) == 1 and k.upper() in MORSE:
                break
        k = k.upper()
        ok = k == l
        certas += ok
        while True:
            P.moldura('RECEBER', '%d/%d  %d CERTAS' % (r + 1, TOTAL, certas), rodape='' if ok else 'Enter continua')
            P.quadro(8, 24, P.W - 16, 140, False)
            P.grande(l, 46, P.VERDE if ok else P.BRANCO, 7)
            codigo(MORSE[l], 128, P.VERDE if ok else P.BRANCO, 12)
            if ok:
                P.centro('Certo!', 176, P.VERDE)
            else:
                P.centro('Era %s. Voce disse %s, que e assim:' % (l, k), 174, P.LARANJA)
                codigo(MORSE[k], 194, P.LARANJA, 12)
            P.mostra()
            t = espera(1000) if ok else ui.getkey()
            if t == 'esc':
                return None, ritmo
            if ok or t == 'enter':
                break
    return certas, ritmo


def transmitir(n, total=10):
    letras = ORDEM[:n]
    certas, l = 0, ''
    for r in range(total):
        l = sorteia(letras, l)
        cod, buf = MORSE[l], ''
        while True:
            fim = buf == cod or not cod.startswith(buf)
            ok = buf == cod
            P.moldura('TRANSMITIR', '%d/%d  %d CERTAS' % (r + 1, total, certas), rodape='Enter continua' if fim and not ok else '. ou <  ponto   - ou >  traco')
            P.quadro(8, 28, P.W - 16, 132, False)
            P.grande(l, 48, P.BRANCO, 7)
            if buf:
                codigo(buf, 132, (P.VERDE if ok else P.LARANJA) if fim else P.TXT)
            if fim and not ok:
                P.centro('O certo e', 172, P.DIM)
                codigo(cod, 190, P.VERDE)
            elif not buf:
                P.centro('Seta esquerda = ponto, direita = traco', 180, P.DIM)
            P.mostra()
            if fim:
                break
            k = ui.getkey()
            if k in ('.', 'left'):
                buf += '.'
            elif k in ('-', 'right'):
                buf += '-'
            elif k == 'esc':
                return None
        certas += ok
        if not ok:
            while True:
                k = ui.getkey()
                if k == 'esc':
                    return None
                if k == 'enter':
                    break
        elif espera(700) == 'esc':
            return None
    return certas


def tabela(n):
    while True:
        P.moldura('TABELA', '%d LIBERADAS' % n, rodape='Esc volta')
        for i, l in enumerate(sorted(MORSE)):                 # numeros primeiro
            x, y = 14 + i // 12 * 102, 24 + i % 12 * 16
            cor = P.VERDE if l in ORDEM[:n] else P.CINZA
            P.c.text(l, x, y, cor)
            x += 16
            for s in MORSE[l]:
                w = 12 if s == '-' else 4
                P.c.rect(x, y + 2, w, 4, cor, True)
                x += w + 4
        P.mostra()
        if ui.getkey() in ('esc', 'enter'):
            return


def run():
    if not storage.mounted():
        storage.mount()
    sel = 0
    aj = quiz.recordes('morse')
    n = max(4, min(len(ORDEM), aj.get('letras', 4)))
    ritmo = max(0, min(len(RITMOS) - 1, aj.get('ritmo', 1)))
    ajuda = aj.get('ajuda', True)
    try:
        while True:
            sel = P.lista('MORSE', [('Receber', 'a letra pisca e voce responde'),
                                    ('Transmitir', 'aparece a letra e voce faz o codigo'),
                                    ('Velocidade: ' + RITMOS[ritmo][0], 'Enter muda'),
                                    ('Ajuda: ' + ('ligada' if ajuda else 'desligada'), 'deixa os sinais na tela'),
                                    ('Tabela', 'todas as letras e numeros'),
                                    ('Comecar de novo', 'volta para as 4 primeiras letras')], sel,
                          sub='%d de %d liberadas: %s' % (n, len(ORDEM), ORDEM[:n][-8:]), rodape='setas  Enter  Esc volta')
            if sel is None:
                return
            if sel == 0:
                while True:
                    c, novo = receber(n, ritmo, ajuda)
                    if novo != ritmo:
                        ritmo = novo
                        quiz.poe('morse', 'ritmo', ritmo)
                    if c is None:
                        break
                    txt = 'Com %d certas voce libera mais duas letras.' % PASSA
                    if c >= PASSA and n < len(ORDEM):
                        txt = 'Letras novas: %s' % '  '.join(['%s %s' % (l, MORSE[l]) for l in ORDEM[n:n + 2]])
                        n = min(len(ORDEM), n + 2)
                        quiz.poe('morse', 'letras', n)
                    elif c >= PASSA:
                        txt = 'Voce ja sabe todas! Tente mais rapido, ou sem a ajuda.'
                    if not quiz.placar('RECEBER', c, TOTAL, txt):
                        break
            elif sel == 1:
                while True:
                    c = transmitir(n)
                    if c is None or not quiz.placar('TRANSMITIR', c, 10, 'As letras novas sao liberadas em Receber.'):
                        break
            elif sel == 2:
                ritmo = (ritmo + 1) % len(RITMOS)
                quiz.poe('morse', 'ritmo', ritmo)
            elif sel == 3:
                ajuda = not ajuda
                quiz.poe('morse', 'ajuda', ajuda)
            elif sel == 4:
                tabela(n)
            elif n > 4 and ui.confirm('Morse', 'Voltar para as 4 primeiras letras?'):
                n = 4
                quiz.poe('morse', 'letras', n)
    finally:
        P.soltar()
