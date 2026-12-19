# sql.py — app "SQL" (categoria Estudo): exercicios de SQL num banco pequeno, corrigidos pelo resultado
#
# Em /sd/sql: banco.json (as tabelas) e N_nivel.json (os exercicios: id, titulo, pergunta, tabelas, dica, solucao,
# ordem = true se a ordem das linhas conta). Cada tentativa roda num banco novo, entao nada se estraga.
# A resposta certa de cada exercicio fica em /sd/recordes.json.

import os, json, gc
import ui, storage, quiz
import painel as P
from sqlmini import Banco, SqlErro, mostra

PASTA = storage.MOUNT + '/sql'
COL = 36                                                 # letras por linha no editor


def carrega():
    with open(PASTA + '/banco.json') as f:
        banco = json.load(f)
    niveis = []
    for a in sorted(os.listdir(PASTA)):
        if a.endswith('.json') and '0' <= a[0] <= '9':
            with open(PASTA + '/' + a) as f:
                niveis.append(json.load(f))
    return banco, niveis


# ---------------- correcao ----------------
def roda(banco, sql):
    """(colunas, linhas) do SELECT, ou (None, quantas linhas mudaram)."""
    try:
        r = banco.executa(sql)
    except RuntimeError:
        raise SqlErro('Comando complicado demais para o Mirim')
    return r if isinstance(r, tuple) else (None, r)


def mesmo(a, b):
    """Igual, com folga para as contas com virgula."""
    if isinstance(a, float) or isinstance(b, float):
        return a is not None and b is not None and not isinstance(a, str) and not isinstance(b, str) and \
            abs(a - b) <= 0.0001 * max(1, abs(a), abs(b))
    return a == b


def mesma_linha(a, b):
    return len(a) == len(b) and all([mesmo(x, y) for x, y in zip(a, b)])


def mesmas(a, b, ordem):
    """'' se as linhas batem, ou o que esta diferente."""
    if len(a) != len(b):
        return 'Linhas no seu resultado: %d. Esperadas: %d.' % (len(a), len(b))
    if a and len(a[0]) != len(b[0]):
        return 'Colunas no seu resultado: %d. Esperadas: %d.' % (len(a[0]), len(b[0]))
    if all([mesma_linha(x, y) for x, y in zip(a, b)]):
        return ''
    resto = list(b)
    for x in a:
        for i, y in enumerate(resto):
            if mesma_linha(x, y):
                del resto[i]
                break
        else:
            return 'O numero de linhas esta certo, mas os valores nao.'
    return 'As linhas estao certas, mas em outra ordem.' if ordem else ''


def corrige(dados, ex, sql):
    """(erro ou '', colunas, linhas) do comando do aluno."""
    meu, certo = Banco(dados), Banco(dados)
    cols, linhas = roda(meu, sql)
    ccols, clinhas = roda(certo, ex['solucao'])
    if ccols is not None:
        if cols is None:
            return 'Este exercicio pede um SELECT.', ['resultado'], [['%d linha(s) mudaram' % linhas]]
        return mesmas(linhas, clinhas, ex.get('ordem')), cols, linhas
    t = ex['tabelas'][0]
    if cols is not None:
        return 'Este exercicio pede para mudar a tabela.', cols, linhas
    erro = ''
    for n in sorted(certo.tabs):
        e = mesmas(meu.tabs[n][1], certo.tabs[n][1], False)
        if e:
            erro = 'Tabela %s: %s' % (n, e)
            break
    return erro, meu.tabs[t][0], meu.tabs[t][1]


# ---------------- telas ----------------
def tabela(titulo, recado, cor, cols, linhas, rodape='Setas rolam  Enter continua'):
    """Mostra um resultado; setas rolam. Devolve a tecla que saiu."""
    txt = [[ui.sem_acento(mostra(v)) for v in l] for l in linhas]
    larg = [min(20, max([len(c)] + [len(l[i]) for l in txt])) for i, c in enumerate(cols)]
    top = esq = 0
    while True:
        P.moldura(titulo, '%d LINHAS' % len(linhas), P.DIM, rodape=rodape)
        y = P.paragrafo(recado, 8, 22, cor, 38, 3, 12) + 4
        cabe = (206 - y) // 11
        x = 8
        i = esq
        corta = False
        while i < len(cols) and x < P.W - 16:
            n = min(larg[i], (P.W - 8 - x) // 8)
            corta = n < larg[i]
            P.c.text(cols[i][:n], x, y, P.VERDE)
            for j, l in enumerate(txt[top:top + cabe]):
                P.c.text(l[i][:n], x, y + 14 + j * 11, P.DIM if l[i] == 'NULL' else P.TXT)
            x += (larg[i] + 2) * 8
            i += 1
        P.c.hline(8, y + 10, P.W - 16, P.LINHA)
        mais = (corta or i < len(cols)) and esq < len(cols) - 1
        if mais or esq:
            P.direita('< colunas >', P.W - 8, 214, P.DIM)
        if len(txt) > cabe:
            P.texto('%d a %d' % (top + 1, min(len(txt), top + cabe)), 8, 214, P.DIM)
        P.mostra()
        k = ui.getkey()
        if k == 'down':
            top = max(0, min(top + 1, len(txt) - cabe))
        elif k == 'up':
            top = max(0, top - 1)
        elif k == 'right' and mais:
            esq += 1
        elif k == 'left':
            esq = max(0, esq - 1)
        elif k != 'alarme':
            return k


def ver_tabelas(dados, nomes):
    sel = 0
    while True:
        sel = P.lista('TABELAS', [(n, ', '.join(dados[n]['cols'])) for n in nomes], sel)
        if sel is None:
            return
        tabela(nomes[sel].upper(), 'Tabela ' + nomes[sel], P.TXT, dados[nomes[sel]]['cols'], dados[nomes[sel]]['linhas'])


def editor(titulo, pergunta, sql, recado, dados, nomes):
    """Digita o comando; Enter roda. Devolve (texto, rodar)."""
    pos = len(sql)
    while True:
        P.moldura(titulo, rodape='Enter roda  Tab tabelas  Esc')
        y = P.paragrafo(pergunta, 8, 22, P.TXT, 38, 5, 11) + 4
        if recado:
            y = P.paragrafo(recado, 8, y, P.LARANJA, 38, 3, 11) + 4
        P.quadro(8, y, P.W - 16, 218 - y, False)
        cabe = (212 - y) // 12
        top = max(0, pos // COL - cabe + 1)
        for i in range(top, top + cabe):
            P.c.text(sql[i * COL:(i + 1) * COL], 14, y + 6 + (i - top) * 12, P.BRANCO)
        cx, cy = 14 + pos % COL * 8, y + 6 + (pos // COL - top) * 12
        P.c.rect(cx, cy - 1, 8, 10, P.VERDE, True)
        if pos < len(sql):
            P.c.text(sql[pos], cx, cy, P.FUNDO)
        P.mostra()
        k = ui.getkey()
        if k == 'enter':
            if sql.strip():
                return sql, True
        elif k == 'esc':
            return sql, False
        elif k == '\t':
            ver_tabelas(dados, nomes)
        elif k == 'left':
            pos = max(0, pos - 1)
        elif k == 'right':
            pos = min(len(sql), pos + 1)
        elif k == 'up':
            pos = max(0, pos - COL)
        elif k == 'down':
            pos = min(len(sql), pos + COL)
        elif k in ('\x08', '\x7f'):
            if pos:
                sql = sql[:pos - 1] + sql[pos:]
                pos -= 1
        elif ui.is_char(k) and len(sql) < 400:
            sql = sql[:pos] + k + sql[pos:]
            pos += 1


def resolve(dados, ex, sql):
    """Escreve e testa ate acertar ou sair. Devolve (sql, acertou)."""
    recado = ''
    while True:
        sql, vai = editor(ex['id'] + ' ' + ui.sem_acento(ex['titulo']).upper()[:22], ex['pergunta'], sql, recado, dados, ex['tabelas'])
        if not vai:
            return sql, False
        gc.collect()
        try:
            erro, cols, linhas = corrige(dados, ex, sql)
        except SqlErro as e:
            recado = str(e)
            continue
        recado = erro
        tabela('CERTO' if not erro else 'AINDA NAO', erro or 'Muito bem! O resultado bate.', P.LARANJA if erro else P.VERDE, cols, linhas,
               'Setas rolam  Enter ' + ('corrige' if erro else 'continua'))
        if not erro:
            return sql, True


def exercicio(dados, exs, i, feitos):
    sqls = {}
    while True:
        ex = exs[i]
        eid = ex['id']
        P.moldura('SQL %s' % eid, 'FEITO' if eid in feitos else '%d/%d' % (i + 1, len(exs)), rodape='< > outro exercicio  Esc volta')
        P.texto(ex['titulo'], 8, 24, P.VERDE, 38)
        y = P.paragrafo(ex['pergunta'], 8, 42, P.BRANCO, 38, 7, 12) + 8
        for t in ex['tabelas']:
            y = P.paragrafo('%s (%s)' % (t, ', '.join(dados[t]['cols'])), 8, y, P.DIM, 38, 2, 11) + 2
        for n, (t, s) in enumerate((('Enter', 'escrever'), ('T', 'ver tabelas'), ('D', 'dica'), ('S', 'solucao'))):
            x = 8 + n % 2 * 156
            P.texto(t, x, 190 + n // 2 * 14, P.VERDE)
            P.texto(s, x + (48 if n % 2 == 0 else 16), 190 + n // 2 * 14, P.TXT)
        P.mostra()
        k = ui.getkey()
        if k == 'esc':
            return i
        if k in ('left', 'right'):
            i = (i + (1 if k == 'right' else -1)) % len(exs)
        elif k in ('t', 'T', '\t'):
            ver_tabelas(dados, ex['tabelas'])
        elif k in ('d', 'D'):
            P.aviso('DICA', [ex['titulo'], ex['dica']], P.VERDE)
        elif k in ('s', 'S'):
            if eid in feitos or ui.confirm('SQL', 'Ver a solucao antes de acertar?'):
                P.aviso('SOLUCAO', [ex['titulo'], ex['solucao'], '', 'Pode haver outras: vale o resultado.'], P.VERDE)
        elif k == 'enter':
            sqls[eid], ok = resolve(dados, ex, sqls.get(eid) or feitos.get(eid, ''))
            if ok:
                feitos[eid] = sqls[eid]
                if not quiz.poe('sql', eid, sqls[eid]):
                    P.aviso('SQL', ['Nao gravei no cartao SD', 'O exercicio esta certo, mas o progresso nao foi salvo.'])
                if i + 1 < len(exs):
                    i += 1


def livre(dados):
    """Comandos a vontade, num banco que dura ate sair."""
    b, sql, recado = Banco(dados), '', ''
    while True:
        vivo = dict([(n, {'cols': t[0], 'linhas': t[1]}) for n, t in b.tabs.items()])
        sql, vai = editor('SQL LIVRE', 'Tabelas: ' + ', '.join(sorted(vivo)) + '. As mudancas somem ao sair.', sql, recado, vivo, sorted(vivo))
        if not vai:
            return
        gc.collect()
        recado = ''
        try:
            cols, r = roda(b, sql)
        except SqlErro as e:
            recado = str(e)
            continue
        if cols is None:
            P.aviso('SQL LIVRE', ['%d linha(s) mudaram' % r, 'Use SELECT ou Tab para ver como ficou.'], P.VERDE)
        else:
            tabela('RESULTADO', sql, P.DIM, cols, r, 'Setas rolam  Enter volta')


def run():
    if not storage.mounted():
        storage.mount()
    try:
        dados, niveis = carrega()
    except (OSError, ValueError):
        ui.message('SQL', ['Exercicios nao encontrados.', '', 'Copie a pasta sd/sql do', 'repositorio para /sd/sql', 'no cartao SD.'])
        return
    sel = 0
    feitos = quiz.recordes('sql')
    try:
        while True:
            itens = [('%s   %d de %d' % (n['nivel'], len([e for e in n['exercicios'] if e['id'] in feitos]), len(n['exercicios'])), n['resumo'])
                     for n in niveis]
            sel = P.lista('SQL', itens + [('Livre', 'escreva o comando que quiser')], sel)
            if sel is None:
                return
            if sel == len(niveis):
                livre(dados)
                continue
            exs = niveis[sel]['exercicios']
            i = 0
            while i < len(exs) - 1 and exs[i]['id'] in feitos:
                i += 1
            while i is not None:
                i = P.lista(niveis[sel]['nivel'].upper(), ['%s %s %s' % ('+' if e['id'] in feitos else '-', e['id'], e['titulo']) for e in exs], i,
                            sub='+ feito   - por fazer')
                if i is not None:
                    i = exercicio(dados, exs, i, feitos)
    finally:
        P.soltar()
