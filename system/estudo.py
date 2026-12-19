# estudo.py — app "Python" (categoria Estudo): exercicios de Python em niveis, digitados e testados no Mirim
#
# Tudo fica no cartao SD, em /sd/estudo:
#   N_nome.json       um arquivo por nivel: {"nivel", "resumo", "exercicios": [...]}
#                     cada exercicio: id, titulo, funcao, descricao, modelo, testes, dica, solucao
#   respostas/ID.py   o codigo digitado no Mirim (comeca com o enunciado em comentarios)
#   progresso.json    {"i01": true, ...} exercicios concluidos
#
# A descricao completa (com acentos, exemplos, dica e solucao) aparece no app Web, em /estudo.
# No Mirim: escolha o nivel e o exercicio, escreva a funcao no editor e rode os testes.
# Para criar mais exercicios, basta acrescentar itens (ou um novo arquivo N_nome.json) no SD.

import os, json, gc, sys
import ui, storage
import term as T

BASE = storage.MOUNT + '/estudo'     # pasta dos exercicios no cartao SD
RESP = BASE + '/respostas'
PROG = BASE + '/progresso.json'
LARG = ui.COLS - 2                   # largura do texto nos comentarios do enunciado (cabe no editor)


# ---------------- dados (usado tambem pelo web.py) ----------------
def disponivel():
    if not storage.mounted():
        storage.mount()
    try:
        return storage.mounted() and bool(_arquivos())
    except OSError:
        return False


def _arquivos():
    return sorted(f for f in os.listdir(BASE) if f.endswith('.json') and f != 'progresso.json')


def carregar():
    """Lista de niveis: [{'arq', 'nivel', 'resumo', 'exercicios'}, ...]."""
    niveis = []
    for arq in _arquivos():
        try:
            with open(BASE + '/' + arq) as f:
                d = json.load(f)
            d['arq'] = arq
            niveis.append(d)
        except (OSError, ValueError) as e:
            print('estudo: erro em', arq, e)
    gc.collect()
    return niveis


def achar(niveis, ident):
    for n in niveis:
        for e in n['exercicios']:
            if e['id'] == ident:
                return n, e
    return None, None


def progresso():
    try:
        with open(PROG) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def marcar(ident):
    p = progresso()
    if not p.get(ident):
        p[ident] = True
        with open(PROG, 'w') as f:
            json.dump(p, f)


def resposta(ident):
    return RESP + '/' + ident + '.py'


def ler_resposta(ident):
    try:
        with open(resposta(ident)) as f:
            return f.read()
    except OSError:
        return None


def quebrar(texto, n):
    """Quebra o texto em linhas de ate n colunas, respeitando palavras e '\\n'."""
    linhas = []
    for par in texto.split('\n'):
        ln = ''
        for p in par.split(' '):
            while len(p) > n:                       # palavra maior que a linha
                if ln:
                    linhas.append(ln); ln = ''
                linhas.append(p[:n]); p = p[n:]
            if not ln:
                ln = p
            elif len(ln) + 1 + len(p) <= n:
                ln += ' ' + p
            else:
                linhas.append(ln); ln = p
        linhas.append(ln)
    return linhas


def _repr(v):
    if isinstance(v, str):
        return '"%s"' % v
    if isinstance(v, list):
        return '[' + ', '.join(_repr(x) for x in v) + ']'
    if isinstance(v, dict):
        return '{' + ', '.join('%s: %s' % (_repr(k), _repr(x)) for k, x in v.items()) + '}'
    return repr(v)


def chamada(e, args):
    return '%s(%s)' % (e['funcao'], ', '.join(_repr(a) for a in args))


def mostrar(v):
    return _repr(v)


def _igual(a, b):
    if isinstance(a, tuple):
        a = list(a)
    if isinstance(a, float) or isinstance(b, float):
        return isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(a - b) < 1e-4
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_igual(x, y) for x, y in zip(a, b))
    return a == b


def _erro(e):
    """Ultima linha util da excecao (tipo e mensagem, com a linha se houver)."""
    try:
        import io
        buf = io.StringIO()
        sys.print_exception(e, buf)
        linhas = [l.strip() for l in buf.getvalue().split('\n') if l.strip()]
        lin = [l for l in linhas if 'line' in l]
        return (lin[-1] + ': ' if lin else '') + linhas[-1]
    except Exception:
        return '%s: %s' % (type(e).__name__, e)


def testar(e, codigo):
    """Roda os testes do exercicio. Devolve (acertos, total, linhas, saida_do_print)."""
    saida = []

    def _print(*a, **k):                            # print() do aluno nao suja a tela
        saida.append(' '.join(str(x) for x in a))

    ns = {'__name__': 'estudo', 'print': _print}
    linhas = []
    acertos = 0
    total = len(e['testes'])
    if T.KB:
        T.KB.panic_enabled = True                   # Esc 3x interrompe laco infinito
    try:
        try:
            exec(codigo, ns)
        except KeyboardInterrupt:
            return 0, total, ['Interrompido (Esc 3x).'], saida
        except Exception as ex:
            return 0, total, ['O codigo nao roda:', _erro(ex)], saida
        f = ns.get(e['funcao'])
        if not callable(f):
            return 0, total, ['Nao achei a funcao %s().' % e['funcao'],
                              'Confira o nome depois do def.'], saida
        for i, (args, esperado) in enumerate(e['testes']):
            ch = chamada(e, args)
            try:
                r = f(*json.loads(json.dumps(args)))      # copia: a funcao pode alterar a lista
            except KeyboardInterrupt:
                linhas.append('Interrompido (Esc 3x).')
                break
            except Exception as ex:
                linhas.append('%d ERRO %s' % (i + 1, ch))
                linhas.append('  ' + _erro(ex))
                continue
            if _igual(r, esperado):
                acertos += 1
                linhas.append('%d ok   %s -> %s' % (i + 1, ch, mostrar(r)))
            else:
                linhas.append('%d FALHA %s' % (i + 1, ch))
                linhas.append('  deu %s, esperado %s' % (mostrar(r), mostrar(esperado)))
    finally:
        if T.KB:
            T.KB.panic_enabled = False
        ui.flush_keys()
    return acertos, total, linhas, saida


# ---------------- telas do Mirim ----------------
def _criar_resposta(e):
    """Arquivo inicial: enunciado (sem acento) em comentarios + o modelo da funcao."""
    try:
        os.mkdir(RESP)
    except OSError:
        pass
    cab = ['%s - %s' % (e['id'], ui.sem_acento(e['titulo']))]
    cab += quebrar(ui.sem_acento(e['descricao']), LARG)
    a, r = e['testes'][0]
    cab.append('Exemplo: %s -> %s' % (chamada(e, a), mostrar(r)))
    cab.append('Esc S salva   Esc X sai')
    with open(resposta(e['id']), 'w') as f:
        for ln in cab:
            f.write(('# ' + ln).rstrip() + '\n')
        f.write('\n' + e['modelo'])


def _ler(titulo, linhas):
    """Texto longo com rolagem (setas), Enter/Esc volta."""
    import telas as TL
    top = 0
    alt = TL.LINHAS
    ui.screen(titulo, 'Setas rolam   Enter volta')
    while True:
        for i in range(alt):
            n = top + i
            s = linhas[n] if n < len(linhas) else ''
            p = s.split(' ', 2)[1:2]                    # resultado do teste: "3 ok   ..." ou "4 FALHA ..."
            TL.linha(i, s, TL.T_VERDE if p == ['ok'] else TL.T_VERMELHO if p in (['FALHA'], ['ERRO']) else TL.T_CLARO)
        k = ui.getkey()
        if k in ('enter', 'esc'):
            return
        if k == 'down' and top + alt < len(linhas):
            top += 1
        elif k == 'up' and top > 0:
            top -= 1


def _enunciado(n, e):
    ls = ['Nivel: ' + ui.sem_acento(n['nivel']), '']
    ls += quebrar(ui.sem_acento(e['descricao']), ui.COLS)
    ls += ['', 'Exemplos:']
    for a, r in e['testes'][:3]:
        ls += quebrar('  %s -> %s' % (chamada(e, a), mostrar(r)), ui.COLS)
    ls += ['', 'Mais detalhes no app Web > Estudo.']
    _ler(e['id'] + ' ' + ui.sem_acento(e['titulo']), ls)


def _rodar_testes(e):
    cod = ler_resposta(e['id'])
    if cod is None:
        ui.message('Testar', ['Ainda nao ha resposta.', 'Use "Escrever solucao" primeiro.'])
        return
    import espera
    espera.abrir('Testando ' + e['id'], 'Rodando os testes', 'Esc 3x interrompe')
    ok, tot, linhas, saida = testar(e, cod)
    res = []
    for ln in linhas:
        res += quebrar(ln, ui.COLS)
    if saida:
        res += ['', 'Saida do print():'] + [s[:ui.COLS] for s in saida[:5]]
    res.append('')
    if tot and ok == tot:
        marcar(e['id'])
        res.append('%d/%d testes ok. Exercicio concluido!' % (ok, tot))
    else:
        res.append('%d/%d testes ok. Ajuste e teste de novo.' % (ok, tot))
    _ler('Resultado ' + e['id'], res)


def _exercicio(n, e):
    import edit
    sel = 0
    while True:
        feito = progresso().get(e['id'])
        itens = ['Escrever solucao', 'Testar', 'Ler enunciado', 'Dica', 'Recomecar do zero', 'Voltar']
        i = ui.menu(e['id'] + ' ' + ui.sem_acento(e['titulo'])[:24], itens, spacing=2, sel=sel,
                    right='feito' if feito else None,
                    header='Funcao: %s()  Web > Estudo' % e['funcao'])
        if i is None or i == 5:
            return
        sel = i
        if i == 0:
            if ler_resposta(e['id']) is None:
                _criar_resposta(e)
            edit.run(resposta(e['id']))
            if ui.confirm('Testar', 'Rodar os testes agora?'):
                _rodar_testes(e)
        elif i == 1:
            _rodar_testes(e)
        elif i == 2:
            _enunciado(n, e)
        elif i == 3:
            _ler('Dica ' + e['id'], quebrar(ui.sem_acento(e.get('dica') or 'Sem dica.'), ui.COLS))
        elif i == 4:
            if ui.confirm('Recomecar', 'Apagar sua resposta de %s?' % e['id']):
                try:
                    os.remove(resposta(e['id']))
                except OSError:
                    pass


def _lista(n):
    sel = 0
    while True:
        p = progresso()
        exs = n['exercicios']
        itens = ['%s %s %s' % ('[x]' if p.get(e['id']) else '[ ]', e['id'], ui.sem_acento(e['titulo']))
                 for e in exs]
        feitos = sum(1 for e in exs if p.get(e['id']))
        i = ui.menu('Python: ' + ui.sem_acento(n['nivel']), itens, sel=sel,
                    right='%d/%d' % (feitos, len(exs)), header=ui.sem_acento(n.get('resumo', ''))[:ui.COLS])
        if i is None:
            return
        sel = i
        _exercicio(n, exs[i])


def run():
    if not disponivel():
        ui.message('Python', ['Exercicios nao encontrados.', '',
                              'Copie a pasta estudo/ do', 'repositorio (sd/estudo) para', 'a raiz do cartao SD.'])
        return
    niveis = carregar()
    sel = 0
    while True:
        p = progresso()
        itens = []
        for n in niveis:
            feitos = sum(1 for e in n['exercicios'] if p.get(e['id']))
            itens.append(ui.pad(ui.sem_acento(n['nivel']), 20) + '%2d/%d' % (feitos, len(n['exercicios'])))
        i = ui.menu('Python', itens, spacing=2, sel=sel,
                    header='Enunciados completos: app Web > Estudo')
        if i is None:
            return
        sel = i
        _lista(niveis[i])
