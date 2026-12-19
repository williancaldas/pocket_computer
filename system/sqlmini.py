# sqlmini.py — um banco SQL pequeno, em memoria, para estudar (usado pelo app SQL)
#
#     b = Banco({'clientes': {'cols': ['id', 'nome'], 'linhas': [[1, 'Ana']]}})
#     cols, linhas = b.executa("SELECT nome FROM clientes WHERE id = 1")
#     b.executa("DELETE FROM clientes")            # devolve quantas linhas mudaram
#
# Entende: SELECT (DISTINCT, JOIN, LEFT JOIN, WHERE, GROUP BY, HAVING, ORDER BY, LIMIT, OFFSET), INSERT, UPDATE e
# DELETE; =, <>, <, >, LIKE, IN, BETWEEN, IS NULL, AND, OR, NOT; + - * / % ||; COUNT, SUM, AVG, MIN, MAX; UPPER,
# LOWER, LENGTH, ROUND, ABS, COALESCE; subconsulta entre parenteses que nao dependa da de fora. Segue o SQLite
# nos detalhes: inteiro dividido por inteiro da inteiro, NULL vem antes na ordem e LIKE ignora maiusculas.

AGREGA = ('COUNT', 'SUM', 'AVG', 'MIN', 'MAX')
FUNCOES = ('UPPER', 'LOWER', 'LENGTH', 'ROUND', 'ABS', 'COALESCE')
RESERVADAS = ('SELECT', 'DISTINCT', 'FROM', 'WHERE', 'GROUP', 'BY', 'HAVING', 'ORDER', 'LIMIT', 'OFFSET', 'JOIN', 'INNER',
              'LEFT', 'OUTER', 'ON', 'AS', 'AND', 'OR', 'NOT', 'IN', 'LIKE', 'BETWEEN', 'IS', 'NULL', 'ASC', 'DESC',
              'INSERT', 'INTO', 'VALUES', 'UPDATE', 'SET', 'DELETE')
FORA = ('CREATE', 'DROP', 'ALTER', 'CASE', 'UNION', 'WITH', 'RIGHT', 'FULL', 'CROSS', 'EXISTS', 'BEGIN', 'COMMIT', 'ROLLBACK')


NIVEL = {'OR': 1, 'AND': 2, '=': 4, '<>': 4, '<': 4, '>': 4, '<=': 4, '>=': 4, 'IS': 4, 'NOT': 4, 'LIKE': 4, 'IN': 4,
         'BETWEEN': 4, '+': 5, '-': 5, '*': 6, '/': 6, '%': 6, '||': 7}


class SqlErro(Exception):
    pass


# ---------------- palavras ----------------
def separa(s):
    """Texto -> [(tipo, valor)]: 'p' palavra, 'n' numero, 't' texto, 's' simbolo e o 'fim'."""
    out, i, n = [], 0, len(s)
    while i < n:
        c = s[i]
        if c in ' \t\r\n':
            i += 1
        elif s[i:i + 2] == '--':
            while i < n and s[i] != '\n':
                i += 1
        elif c == "'":
            t = ''
            i += 1
            while True:
                if i >= n:
                    raise SqlErro("Faltou fechar a aspa simples (')")
                if s[i] == "'":
                    if s[i + 1:i + 2] != "'":
                        break
                    i += 1
                t += s[i]
                i += 1
            i += 1
            out.append(('t', t))
        elif c == '"':
            raise SqlErro("Para texto, use aspas simples: 'assim'")
        elif '0' <= c <= '9' or c == '.' and '0' <= s[i + 1:i + 2] <= '9':
            j = i
            while j < n and ('0' <= s[j] <= '9' or s[j] == '.'):
                j += 1
            try:
                out.append(('n', float(s[i:j]) if '.' in s[i:j] else int(s[i:j])))
            except ValueError:
                raise SqlErro('Numero estranho: ' + s[i:j])
            i = j
        elif c.isalpha() or c == '_':
            j = i
            while j < n and (s[j].isalpha() or s[j] == '_' or '0' <= s[j] <= '9'):
                j += 1
            out.append(('p', s[i:j]))
            i = j
        else:
            d = s[i:i + 2]
            if d in ('<=', '>=', '<>', '!=', '||', '=='):
                out.append(('s', {'!=': '<>', '==': '='}.get(d, d)))
                i += 2
            elif c in '=<>+-*/%(),.;':
                out.append(('s', c))
                i += 1
            else:
                raise SqlErro('Nao conheco o simbolo ' + c)
    out.append(('fim', ''))
    return out


# ---------------- gramatica ----------------
class Leitor:
    def __init__(self, s):
        self.t = separa(s)
        self.i = 0

    def ve(self, *ps):
        """A proxima palavra (ou simbolo) e uma destas?"""
        k, v = self.t[self.i]
        return k == 'p' and v.upper() in ps or k == 's' and v in ps

    def pega(self, *ps):
        if self.ve(*ps):
            self.i += 1
            v = self.t[self.i - 1][1]
            return v.upper()
        return None

    def erro(self, esperava=''):
        k, v = self.t[self.i]
        if k == 'p' and v.upper() in FORA:
            raise SqlErro('Este app nao tem o comando ' + v.upper())
        onde = 'no fim do comando' if k == 'fim' else 'perto de ' + str(v)
        raise SqlErro(('Esperava %s %s' % (esperava, onde)) if esperava else 'Nao entendi ' + onde)

    def exige(self, *ps):
        return self.pega(*ps) or self.erro(' ou '.join(ps))

    def nome(self, oque='um nome'):
        k, v = self.t[self.i]
        if k != 'p' or v.upper() in RESERVADAS or v.upper() in FORA:
            self.erro(oque)
        self.i += 1
        return v.lower()

    # ---- comandos ----
    def comando(self):
        c = self.pega('SELECT', 'INSERT', 'UPDATE', 'DELETE')
        if not c:
            self.erro('' if self.ve(*FORA) else 'SELECT, INSERT, UPDATE ou DELETE')
        r = {'SELECT': self.select, 'INSERT': self.insert, 'UPDATE': self.update, 'DELETE': self.delete}[c]()
        self.pega(';')
        if self.t[self.i][0] != 'fim':
            self.erro()
        return r

    def lista(self, f):
        l = [f()]
        while self.pega(','):
            l.append(f())
        return l

    def select(self):
        q = {'tipo': 'select', 'distinto': bool(self.pega('DISTINCT')), 'de': [], 'onde': None, 'grupo': [], 'tendo': None,
             'ordem': [], 'limite': None, 'pula': None}
        q['itens'] = self.lista(self.item)
        if self.pega('FROM'):
            q['de'].append(('', self.nome('o nome da tabela'), self.apelido(), None))
            while True:
                if self.pega(','):
                    q['de'].append(('INNER', self.nome('o nome da tabela'), self.apelido(), None))
                    continue
                tipo = self.pega('INNER', 'LEFT')
                if tipo == 'LEFT':
                    self.pega('OUTER')
                if not self.pega('JOIN'):
                    if tipo:
                        self.erro('JOIN')
                    break
                t, a = self.nome('o nome da tabela'), self.apelido()
                self.exige('ON')
                q['de'].append((tipo or 'INNER', t, a, self.expr()))
        if self.pega('WHERE'):
            q['onde'] = self.expr()
        if self.pega('GROUP'):
            self.exige('BY')
            q['grupo'] = self.lista(self.expr)
        if self.pega('HAVING'):
            q['tendo'] = self.expr()
        if self.pega('ORDER'):
            self.exige('BY')
            q['ordem'] = self.lista(lambda: (self.expr(), self.pega('ASC', 'DESC') == 'DESC'))
        if self.pega('LIMIT'):
            q['limite'] = self.expr()
            if self.pega('OFFSET'):
                q['pula'] = self.expr()
        return q

    def apelido(self):
        if self.pega('AS'):
            return self.nome('o apelido')
        k, v = self.t[self.i]
        return self.nome() if k == 'p' and v.upper() not in RESERVADAS and v.upper() not in FORA else None

    def item(self):
        if self.pega('*'):
            return ('*', None), None, '*'
        k, v = self.t[self.i]
        if k == 'p' and self.t[self.i + 1] == ('s', '.') and self.t[self.i + 2] == ('s', '*'):
            self.i += 3
            return ('*', v.lower()), None, '*'
        a = self.i
        e = self.expr()
        txt = ''.join([str(v) for _, v in self.t[a:self.i]])
        return e, self.apelido(), e[2] if e[0] == 'col' else txt

    def insert(self):
        self.exige('INTO')
        t, cols = self.nome('o nome da tabela'), None
        if self.pega('('):
            cols = self.lista(self.nome)
            self.exige(')')
        self.exige('VALUES')

        def linha():
            self.exige('(')
            l = self.lista(self.expr)
            self.exige(')')
            return l
        return {'tipo': 'insert', 'tab': t, 'cols': cols, 'linhas': self.lista(linha)}

    def update(self):
        t = self.nome('o nome da tabela')
        self.exige('SET')

        def muda():
            c = self.nome('a coluna')
            self.exige('=')
            return c, self.expr()
        return {'tipo': 'update', 'tab': t, 'muda': self.lista(muda), 'onde': self.expr() if self.pega('WHERE') else None}

    def delete(self):
        self.exige('FROM')
        return {'tipo': 'delete', 'tab': self.nome('o nome da tabela'), 'onde': self.expr() if self.pega('WHERE') else None}

    # ---- expressoes ----
    def nivel(self):
        """Quanto liga o proximo operador (0 = nao e operador). Uma funcao so, em vez de uma por nivel: a pilha
        do ESP32 tem 16 KB e cada chamada conta."""
        k, v = self.t[self.i]
        return NIVEL.get(v.upper(), 0) if k in ('p', 's') else 0

    def expr(self, piso=1):
        a = ('not', self.expr(3)) if self.pega('NOT') else self.valor()
        while True:
            n = self.nivel()
            if not n or n < piso:
                return a
            op = self.t[self.i][1].upper()
            self.i += 1
            if op in ('OR', 'AND'):
                a = (op.lower(), a, self.expr(n + 1))
            elif op == '||':
                a = ('junta', a, self.expr(n + 1))
            elif op in '+-*/%':
                a = ('conta', op, a, self.expr(n + 1))
            elif op in ('=', '<>', '<', '>', '<=', '>='):
                a = ('cmp', op, a, self.expr(n + 1))
            elif op == 'IS':
                nao = self.pega('NOT')
                self.exige('NULL')
                a = ('not', ('nulo', a)) if nao else ('nulo', a)
            else:                                               # [NOT] LIKE, IN ou BETWEEN
                nao = op == 'NOT'
                if nao:
                    op = self.exige('LIKE', 'IN', 'BETWEEN')
                if op == 'LIKE':
                    a = ('like', a, self.expr(5))
                elif op == 'BETWEEN':
                    x = self.expr(5)
                    self.exige('AND')
                    a = ('and', ('cmp', '>=', a, x), ('cmp', '<=', a, self.expr(5)))
                else:
                    self.exige('(')
                    a = ('in', a, self.select() if self.pega('SELECT') else self.lista(self.expr))
                    self.exige(')')
                if nao:
                    a = ('not', a)

    def valor(self):
        if self.pega('-'):
            return ('conta', '-', ('lit', 0), self.valor())
        if self.pega('+'):
            return self.valor()
        if self.pega('('):
            if self.pega('SELECT'):
                a = ('sub', self.select())
            else:
                a = self.expr()
            self.exige(')')
            return a
        k, v = self.t[self.i]
        if k in ('n', 't'):
            self.i += 1
            return ('lit', v)
        if self.pega('NULL'):
            return ('lit', None)
        n = self.nome('um valor ou uma coluna')
        if self.pega('('):
            f = n.upper()
            if f in AGREGA:
                if f == 'COUNT' and self.pega('*'):
                    self.exige(')')
                    return ('agr', f, None, False)
                d = bool(self.pega('DISTINCT'))
                a = self.expr()
                self.exige(')')
                return ('agr', f, a, d)
            if f not in FUNCOES:
                raise SqlErro('Nao conheco a funcao ' + f)
            args = self.lista(self.expr)
            self.exige(')')
            if len(args) > {'ROUND': 2, 'COALESCE': 99}.get(f, 1):
                raise SqlErro('Valores demais em ' + f)
            return ('fun', f, args)
        if self.pega('.'):
            return ('col', n, self.nome('a coluna'))
        return ('col', None, n)


# ---------------- valores ----------------
def chave(v):
    """Ordem entre tipos diferentes: NULL, numeros, textos."""
    return (0, 0) if v is None else (2, v) if isinstance(v, str) else (1, v)


def verdade(v):
    """NULL fica None; texto nao e verdadeiro."""
    return None if v is None else False if isinstance(v, str) else v != 0


def texto(v):
    return v if isinstance(v, str) else mostra(v)


def mostra(v):
    """Como o valor aparece na tela."""
    if v is None:
        return 'NULL'
    if isinstance(v, float):
        s = '%.2f' % v
        return s[:-1] if s.endswith('0') else s
    return str(v)


def parece(s, p):
    """LIKE: % vale qualquer trecho e _ uma letra."""
    if not p:
        return not s
    if p[0] == '%':
        return any([parece(s[i:], p[1:]) for i in range(len(s) + 1)])
    return bool(s) and (p[0] == '_' or p[0] == s[0]) and parece(s[1:], p[1:])


def numero(v):
    if isinstance(v, str):
        raise SqlErro("Nao da para fazer conta com o texto '%s'" % v)
    return v


def tem_agrega(x):
    if not isinstance(x, (tuple, list)):
        return False
    return bool(x) and (x[0] == 'agr' or any([tem_agrega(y) for y in x]))


# ---------------- banco ----------------
class Banco:
    def __init__(self, dados):
        self.tabs = {}
        for n, t in dados.items():
            self.tabs[n] = (list(t['cols']), [list(l) for l in t['linhas']])

    def tabela(self, n):
        if n not in self.tabs:
            raise SqlErro('Nao existe a tabela %s. Ha: %s' % (n, ', '.join(sorted(self.tabs))))
        return self.tabs[n]

    def executa(self, sql):
        q = Leitor(sql).comando()
        if q['tipo'] == 'select':
            return self.consulta(q)
        cols, linhas = self.tabela(q['tab'])
        campos = [(q['tab'], cols)]
        if q['tipo'] == 'insert':
            alvo = q['cols'] or cols
            novas = []
            for c in alvo:
                if c not in cols:
                    raise SqlErro('%s nao tem a coluna %s' % (q['tab'], c))
            for vs in q['linhas']:
                if len(vs) != len(alvo):
                    raise SqlErro('Sao %d colunas e %d valores' % (len(alvo), len(vs)))
                d = dict(zip(alvo, [self.conta(v, ([], []), None) for v in vs]))
                novas.append([d.get(c) for c in cols])
            linhas.extend(novas)
            return len(novas)
        onde = q['onde']
        certas = [l for l in linhas if onde is None or verdade(self.conta(onde, (campos, [l]), None))]
        if q['tipo'] == 'delete':
            linhas[:] = [l for l in linhas if not any([l is c for c in certas])]
        else:
            for c, _ in q['muda']:
                if c not in cols:
                    raise SqlErro('%s nao tem a coluna %s' % (q['tab'], c))
            novos = [[(cols.index(c), self.conta(e, (campos, [l]), None)) for c, e in q['muda']] for l in certas]
            for l, ms in zip(certas, novos):
                for i, v in ms:
                    l[i] = v
        return len(certas)

    def consulta(self, q):
        """Devolve (nomes das colunas, linhas)."""
        campos, linhas = [], [[]]
        for tipo, t, ap, liga in q['de']:
            cols, ls = self.tabela(t)
            if (ap or t) in [c[0] for c in campos]:
                raise SqlErro('A tabela %s aparece duas vezes: use um apelido' % (ap or t))
            campos.append((ap or t, cols))
            novas = []
            for a in linhas:
                achou = False
                for l in ls:
                    b = a + [l]
                    if liga is None or verdade(self.conta(liga, (campos, b), None)):
                        novas.append(b)
                        achou = True
                if not achou and tipo == 'LEFT':
                    novas.append(a + [[None] * len(cols)])
            linhas = novas
        envs = [(campos, l) for l in linhas]
        if q['onde']:
            if tem_agrega(q['onde']):
                raise SqlErro('No WHERE nao vale COUNT, SUM... Use HAVING')
            envs = [e for e in envs if verdade(self.conta(q['onde'], e, None))]
        itens = []
        for e, ap, nome in q['itens']:
            if e[0] == '*':
                if not campos:
                    raise SqlErro('Faltou o FROM')
                alvo = [c for c in campos if e[1] in (None, c[0])]
                if not alvo:
                    raise SqlErro('Nao existe a tabela ' + e[1])
                for t, cols in alvo:
                    itens.extend([(('col', t, c), None, c) for c in cols])
            else:
                itens.append((e, ap, nome))
        apelidos = dict([(ap, e) for e, ap, _ in itens if ap])

        def troca(x):
            """Numero da coluna (ORDER BY 2) ou apelido -> a expressao."""
            if x[0] == 'lit' and isinstance(x[1], int):
                if not 1 <= x[1] <= len(itens):
                    raise SqlErro('Nao ha a coluna numero %d' % x[1])
                return itens[x[1] - 1][0]
            return apelidos[x[2]] if x[0] == 'col' and x[1] is None and x[2] in apelidos else x
        ordem = [(troca(x), d) for x, d in q['ordem']]
        agrupa = q['grupo'] or q['tendo'] or any([tem_agrega(x) for x, _, _ in itens]) or any([tem_agrega(x) for x, _ in ordem])
        if agrupa:
            chaves, grupos = [troca(x) for x in q['grupo']], []
            onde = {}
            for e in envs:
                k = tuple([self.conta(x, e, None) for x in chaves])
                if k not in onde:
                    onde[k] = len(grupos)
                    grupos.append([])
                grupos[onde[k]].append(e)
            if not grupos and not chaves:
                grupos = [[]]
            vazio = (campos, [[None] * len(c) for _, c in campos])
            fontes = [(g[0] if g else vazio, g) for g in grupos]
            if q['tendo']:
                self.apelidos = apelidos
                try:
                    fontes = [(e, g) for e, g in fontes if verdade(self.conta(q['tendo'], e, g))]
                finally:
                    self.apelidos = {}
        else:
            fontes = [(e, None) for e in envs]
        if not envs:                                        # sem linhas, ainda assim confere os nomes
            vazio = (campos, [[None] * len(c) for _, c in campos])
            for x in [i[0] for i in itens] + [x for x, _ in ordem] + ([q['onde']] if q['onde'] else []):
                self.conta(x, vazio, [])
        saida = []
        for e, g in fontes:
            saida.append(([self.conta(x, e, g) for x, _, _ in itens], [self.conta(x, e, g) for x, _ in ordem]))
        if q['distinto']:
            vistos, unica = set(), []
            for s in saida:
                k = tuple(s[0])
                if k not in vistos:
                    vistos.add(k)
                    unica.append(s)
            saida = unica
        for i in range(len(ordem) - 1, -1, -1):             # do ultimo criterio para o primeiro
            saida = ordena(saida, i, ordem[i][1])
        ls = [s[0] for s in saida]
        if q['pula']:
            ls = ls[max(0, numero(self.conta(q['pula'], ([], []), None))):]
        if q['limite']:
            n = numero(self.conta(q['limite'], ([], []), None))
            ls = ls[:n] if n >= 0 else ls
        return [ap or nome for _, ap, nome in itens], ls

    apelidos = {}

    def conta(self, x, env, grupo):
        """Valor da expressao numa linha. `grupo` = linhas do grupo, para COUNT, SUM..."""
        t = x[0]
        if t == 'lit':
            return x[1]
        if t == 'col':
            achou = []
            for (ap, cols), l in zip(*env):
                if x[1] in (None, ap) and x[2] in cols:
                    achou.append(l[cols.index(x[2])])
            if len(achou) > 1:
                raise SqlErro('A coluna %s existe em mais de uma tabela: diga qual' % x[2])
            if achou:
                return achou[0]
            if x[1] is None and x[2] in self.apelidos:
                return self.conta(self.apelidos[x[2]], env, grupo)
            raise SqlErro('Nao existe a coluna ' + (x[1] + '.' if x[1] else '') + x[2])
        if t == 'and' or t == 'or':
            a, b = verdade(self.conta(x[1], env, grupo)), verdade(self.conta(x[2], env, grupo))
            para = t == 'or'
            if a is para or b is para:
                return int(para)
            return None if a is None or b is None else int(not para)
        if t == 'not':
            a = verdade(self.conta(x[1], env, grupo))
            return None if a is None else int(not a)
        if t == 'nulo':
            return int(self.conta(x[1], env, grupo) is None)
        if t == 'cmp':
            a, b = self.conta(x[2], env, grupo), self.conta(x[3], env, grupo)
            if a is None or b is None:
                return None
            a, b, op = chave(a), chave(b), x[1]
            return int(a == b if op == '=' else a != b if op == '<>' else a < b if op == '<' else a > b if op == '>' else
                       a <= b if op == '<=' else a >= b)
        if t == 'conta':
            a, b = numero(self.conta(x[2], env, grupo)), numero(self.conta(x[3], env, grupo))
            if a is None or b is None:
                return None
            op = x[1]
            if op in '/%':
                real = isinstance(a, float) or isinstance(b, float)
                if op == '/' and real:
                    return a / b if b else None
                a, b = int(a), int(b)
                if b == 0:
                    return None
                d = abs(a) // abs(b)
                d = d if (a < 0) == (b < 0) else -d
                return d if op == '/' else float(a - b * d) if real else a - b * d
            return a + b if op == '+' else a - b if op == '-' else a * b
        if t == 'junta':
            a, b = self.conta(x[1], env, grupo), self.conta(x[2], env, grupo)
            return None if a is None or b is None else texto(a) + texto(b)
        if t == 'like':
            a, b = self.conta(x[1], env, grupo), self.conta(x[2], env, grupo)
            return None if a is None or b is None else int(parece(texto(a).lower(), texto(b).lower()))
        if t == 'in':
            a = self.conta(x[1], env, grupo)
            if isinstance(x[2], dict):
                cols, ls = self.consulta(x[2])
                if len(cols) != 1:
                    raise SqlErro('No IN, a subconsulta deve ter uma coluna')
                vs = [l[0] for l in ls]
            else:
                vs = [self.conta(y, env, grupo) for y in x[2]]
            if not vs:
                return 0
            if a is None:
                return None
            if a in vs:
                return 1
            return None if None in vs else 0
        if t == 'sub':
            cols, ls = self.consulta(x[1])
            if len(cols) != 1:
                raise SqlErro('A subconsulta deve ter uma coluna')
            return ls[0][0] if ls else None
        if t == 'fun':
            return funcao(x[1], [self.conta(y, env, grupo) for y in x[2]])
        # agregacao
        if grupo is None:
            raise SqlErro('%s nao pode ficar aqui' % x[1])
        if x[2] is None:
            return len(grupo)
        if tem_agrega(x[2]):
            raise SqlErro('Um %s nao pode ficar dentro de outro' % x[1])
        vs = [v for v in [self.conta(x[2], e, None) for e in grupo] if v is not None]
        if x[3]:
            vs = list(set(vs))
        if x[1] == 'COUNT':
            return len(vs)
        if not vs:
            return None
        if x[1] in ('MIN', 'MAX'):
            vs.sort(key=chave)
            return vs[0 if x[1] == 'MIN' else -1]
        s = sum([numero(v) for v in vs])
        return s if x[1] == 'SUM' else s / len(vs)


def ordena(saida, i, desce):
    """Ordena pelo criterio i sem mexer na ordem dos empates (o sort do MicroPython nao garante isso)."""
    l = [(chave(s[1][i]), -n if desce else n, s) for n, s in enumerate(saida)]
    l.sort(key=lambda t: t[:2], reverse=desce)
    return [t[2] for t in l]


def funcao(f, a):
    if f == 'COALESCE':
        for v in a:
            if v is not None:
                return v
        return None
    v = a[0]
    if v is None:
        return None
    if f == 'UPPER':
        return texto(v).upper()
    if f == 'LOWER':
        return texto(v).lower()
    if f == 'LENGTH':
        return len(texto(v))
    if f == 'ABS':
        return abs(numero(v))
    p = 10 ** (a[1] if len(a) > 1 and a[1] else 0)                  # ROUND, para longe do zero
    n = numero(v) * p
    return (int(n + 0.5) if n >= 0 else -int(0.5 - n)) / p
