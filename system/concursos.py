# concursos.py — app "Concursos" (categoria Estudo): questoes por materia, simulado e revisao dos erros
#
# Cada arquivo .txt de /sd/concursos e uma materia, no formato do quiz.py, com uma linha "# nome: ..." no comeco.
# Arquivos novos entram sozinhos no menu. As questoes sao base de estudo: a lei muda, e vale sempre o edital.
# Em /sd/recordes.json ficam as vistas e os erros; cada questao e reconhecida pela pergunta e pela resposta (crc32).

import os
from binascii import crc32
import ui, storage, quiz
import painel as P

PASTA = storage.MOUNT + '/concursos'
RODADA, SIMULADO = 10, 20


def marca(q):
    return crc32((q[1] + q[2][0]).encode()) & 0xffffffff


def carrega():
    """[(chave, nome, questoes)] de cada materia."""
    fora = []
    for a in sorted(os.listdir(PASTA)):
        if not a.endswith('.txt') or a.startswith('.'):
            continue
        nome = a[:-4]
        with open(PASTA + '/' + a) as f:
            for ln in f:
                if ln.startswith('# nome:'):
                    nome = ln[7:].strip()
                    break
                if ln.startswith('?'):
                    break
        qs = quiz.carrega(PASTA + '/' + a)
        if qs:
            fora.append((a[:-4], nome, qs))
    return fora


def escolhe(qs, vistas, n):
    """n questoes: primeiro as que ainda nao sairam; depois, as que sairam ha mais tempo."""
    novas = quiz.embaralha([q for q in qs if marca(q) not in vistas])
    if len(novas) < n:
        velhas = [q for q in qs if marca(q) in vistas]
        velhas.sort(key=lambda q: vistas.index(marca(q)))
        novas += velhas[:n - len(novas)]
    return quiz.embaralha(novas[:n])


def misturadas(materias, vistas, n):
    """O mesmo numero de questoes de cada materia; a sobra vai para materias sorteadas."""
    ms = quiz.embaralha(list(materias))
    fora = []
    for i, m in enumerate(ms):
        fora += escolhe(m[2], vistas, n // len(ms) + (i < n % len(ms)))
    return quiz.embaralha(fora)


class Caderno:
    """O que ja saiu e o que falta acertar."""

    def __init__(self):
        r = quiz.recordes('concursos')
        self.vistas, self.erros, self.recorde = r.get('vistas', []), r.get('erros', []), r.get('simulado')

    def anota(self, q, ok):
        m = marca(q)
        for l in (self.vistas, self.erros):
            if m in l:
                l.remove(m)
        self.vistas.append(m)
        if not ok:
            self.erros.append(m)

    def salva(self):
        # um "and" pararia na primeira falha
        return all([quiz.poe('concursos', 'vistas', self.vistas), quiz.poe('concursos', 'erros', self.erros)])


def joga(titulo, sorteia, cad, simulado=False):
    while True:
        qs = sorteia()
        if not qs:
            return
        certas, feitas = quiz.rodada(titulo, qs, cad.anota)
        if not feitas:
            return
        ok = cad.salva()
        if simulado and feitas == len(qs):
            antes = cad.recorde
            linha = 'Primeiro simulado completo.' if antes is None else 'Seu melhor: %d de %d.' % (antes, SIMULADO)
            if antes is None or certas > antes:
                cad.recorde = certas
                ok = quiz.poe('concursos', 'simulado', certas) and ok
                if antes is not None:
                    linha = 'Novo recorde! Antes: %d.' % antes
        elif certas < feitas:
            linha = 'As que errou ficam em "Rever erros" ate voce acertar.'
        else:
            linha = 'Nenhum erro nesta rodada.'
        if not ok:
            linha += ' Nao consegui gravar no cartao SD.'
        if not quiz.placar(titulo, certas, feitas, linha):
            return


def run():
    if not storage.mounted():
        storage.mount()
    try:
        materias = carrega()
    except OSError:
        materias = []
    if not materias:
        ui.message('Concursos', ['Questoes nao encontradas.', '', 'Copie a pasta sd/concursos', 'do repositorio para', '/sd/concursos no cartao SD.'])
        return
    todas = []
    for m in materias:
        todas += m[2]
    cad = Caderno()
    sel = 0
    try:
        while True:
            errei = [q for q in todas if marca(q) in cad.erros]
            itens = [('Simulado', '%d questoes misturadas%s' % (min(SIMULADO, len(todas)), '' if cad.recorde is None else '  melhor %d' % cad.recorde)),
                     ('Rever erros', '%d para acertar' % len(errei) if errei else 'nada para rever')]
            for c, nome, qs in materias:
                itens.append((nome, '%d questoes, %d ja vistas' % (len(qs), len([1 for q in qs if marca(q) in cad.vistas]))))
            sel = P.lista('CONCURSOS', itens, sel, sub='Base geral. Confira sempre o edital.')
            if sel is None:
                return
            if sel == 0:
                joga('SIMULADO', lambda: misturadas(materias, cad.vistas, SIMULADO), cad, True)
            elif sel == 1:
                if errei:
                    joga('REVER ERROS', lambda: quiz.embaralha([q for q in todas if marca(q) in cad.erros])[:RODADA], cad)
                else:
                    P.aviso('REVER ERROS', ['Nada para rever', 'As questoes que voce errar aparecem aqui, e saem quando voce acertar.'], P.VERDE)
            else:
                m = materias[sel - 2]
                joga(ui.sem_acento(m[1]).upper().replace('DIR. ', '')[:15], lambda: escolhe(m[2], cad.vistas, RODADA), cad)
    finally:
        P.soltar()
