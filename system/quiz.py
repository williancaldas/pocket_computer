# quiz.py — o que os apps de estudo com perguntas usam em comum: sorteio e recordes
#
# Os recordes ficam em /sd/recordes.json: {"contas": {"facil": 21}, ...}

import os, json
from random import getrandbits
import storage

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


def guarda(app, chave, valor):
    """Grava se for o maior ate agora. Devolve (recorde anterior ou None, salvou sem erro)."""
    tudo = {}
    try:
        with open(ARQ) as f:
            tudo = json.load(f)
    except (OSError, ValueError):
        pass
    r = tudo.setdefault(app, {})
    antes = r.get(chave)
    if valor <= (antes or 0):
        return antes, True
    r[chave] = valor
    try:
        with open(ARQ + '.novo', 'w') as f:
            json.dump(tudo, f)
        try:
            os.remove(ARQ)
        except OSError:
            pass
        os.rename(ARQ + '.novo', ARQ)
    except OSError:
        return antes, False
    return antes, True
