# quiz.py — o que os apps de estudo com perguntas usam em comum: sorteio, recordes e multipla escolha
#
# Recordes e ajustes ficam em /sd/recordes.json: {"contas": {"facil": 21}, ...}

import os, json
from random import getrandbits
import storage, ui
import painel as P

ARQ = storage.MOUNT + '/recordes.json'


def sorteio(a, b):
    """Inteiro de a ate b, incluindo os dois."""
    return a + getrandbits(24) % (b - a + 1)


def recordes(app):
    try:
        with open(ARQ) as f:
            return json.load(f).get(app, {})
    except (OSError, ValueError):
        return {}


def poe(app, chave, valor):
    """Grava um valor (recorde ou ajuste do app). Devolve False se o cartao falhar."""
    tudo = {}
    try:
        with open(ARQ) as f:
            tudo = json.load(f)
    except (OSError, ValueError):
        pass
    tudo.setdefault(app, {})[chave] = valor
    try:
        with open(ARQ + '.novo', 'w') as f:
            json.dump(tudo, f)
        try:
            os.remove(ARQ)
        except OSError:
            pass
        os.rename(ARQ + '.novo', ARQ)
    except OSError:
        return False
    return True


def guarda(app, chave, valor):
    """Grava se for o maior ate agora. Devolve (recorde anterior ou None, salvou sem erro)."""
    antes = recordes(app).get(chave)
    return antes, valor <= (antes or 0) or poe(app, chave, valor)


# ---------------- perguntas de multipla escolha ----------------
# Uma pergunta e a tupla (tema, pergunta, [certa, errada, ...], explicacao, desenho): desenho(y) pinta no painel
# e devolve o y de baixo, ou None. Em arquivo de texto:
#   [Tema]
#   ? A pergunta
#   + a resposta certa
#   - uma errada                (repita; em "Certo"/"Errado" a ordem nao muda)
#   = a explicacao

def carrega(arq):
    """Le um arquivo de perguntas do cartao. Ignora as que estiverem incompletas."""
    fora, tema, q = [], '', None

    def fecha():
        if q and q[1] and q[2][0] and len(q[2]) > 1:
            fora.append((q[0], q[1], q[2], q[3], None))
    with open(arq) as f:
        for ln in f:
            ln = ln.strip()
            m, t = ln[:1], ln[1:].strip()
            if m == '[' and ln.endswith(']'):
                tema = ln[1:-1].strip()
            elif m == '?':
                fecha()
                q = [tema, t, [''], '']
            elif q and m == '+':
                q[2][0] = t
            elif q and m == '-':
                q[2].append(t)
            elif q and m == '=':
                q[3] = t
    fecha()
    return fora


def embaralha(l):
    for i in range(len(l) - 1, 0, -1):
        j = getrandbits(16) % (i + 1)
        l[i], l[j] = l[j], l[i]
    return l


def pergunta(titulo, estado, q):
    """Faz uma pergunta e mostra a explicacao. Devolve True, False ou None (Esc)."""
    tema, texto, opcoes, explica, desenho = q
    certa = opcoes[0]
    ops = list(opcoes)
    if set(ops) == {'Certo', 'Errado'}:
        ops = ['Certo', 'Errado']
    else:
        embaralha(ops)
    sel = 0
    while True:
        P.moldura(titulo, estado, rodape='1 a %d, ou setas e Enter' % len(ops))
        P.texto(tema, 8, 20, P.DIM, 38)
        y = P.paragrafo(texto, 8, 34, P.BRANCO, 38, 9, 11) + 4
        if desenho:
            y = desenho(y) + 4
        for i, o in enumerate(ops):
            ls = P.quebrar(o, 33, 2)
            h = 11 * len(ls) + 5
            if i == sel:
                P.c.rect(6, y, P.W - 12, h, P.SEL, True)
                P.c.rect(6, y, 3, h, P.VERDE, True)
            P.c.text(str(i + 1), 14, y + 4, P.VERDE if i == sel else P.DIM)
            for j, ln in enumerate(ls):
                P.c.text(ln, 34, y + 4 + 11 * j, P.VERDE if i == sel else P.TXT)
            y += h + 2
        P.mostra()
        k = ui.getkey()
        if k == 'up':
            sel = (sel - 1) % len(ops)
        elif k == 'down':
            sel = (sel + 1) % len(ops)
        elif k == 'esc':
            return None
        elif k == 'enter' or len(k) == 1 and '1' <= k <= str(len(ops)):
            if k != 'enter':
                sel = int(k) - 1
            break
    ok = ops[sel] == certa
    while True:
        P.moldura(titulo, estado, rodape='Enter continua')
        P.quadro(8, 24, P.W - 16, 194)
        P.grande('CERTO' if ok else 'ERRADO', 36, P.VERDE if ok else P.LARANJA, 2)
        y = 64
        if not ok:
            y = P.paragrafo('Voce: ' + ops[sel], 20, y, P.DIM, 34, 2, 12) + 4
        y = P.paragrafo('Resposta: ' + certa, 20, y, P.BRANCO, 34, 3, 12) + 6
        P.paragrafo(explica, 20, y, P.TXT, 34, (212 - y) // 12, 12)
        P.mostra()
        if ui.getkey() in ('enter', 'esc'):
            return ok


def rodada(titulo, perguntas, anota=None):
    """Faz todas as perguntas. Devolve (certas, respondidas). anota(pergunta, acertou) e chamada a cada resposta."""
    certas = 0
    for n, q in enumerate(perguntas):
        r = pergunta(titulo, '%d/%d  %d CERTAS' % (n + 1, len(perguntas), certas), q)
        if r is None:
            return certas, n
        certas += r
        if anota:
            anota(q, r)
    return certas, len(perguntas)


def placar(titulo, certas, total, linha=''):
    """Resultado da rodada. True = jogar de novo."""
    while True:
        P.moldura(titulo, 'RESULTADO', P.DIM, rodape='Enter de novo  Esc volta')
        P.texto('CERTAS', 8, 30, P.DIM)
        P.digitos('%02d' % certas, 8, 44, P.VERDE, 8)
        P.texto('DE', 112, 30, P.DIM)
        P.digitos('%02d' % total, 112, 44, P.CINZA, 8)
        P.barra(8, 100, P.W - 16, certas / max(1, total), P.VERDE, 5)
        P.paragrafo(linha, 8, 120, P.TXT, 38, 4, 12)
        P.mostra()
        k = ui.getkey()
        if k in ('enter', 'esc'):
            return k == 'enter'
