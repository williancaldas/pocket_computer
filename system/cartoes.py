# cartoes.py — app "Cartoes" (categoria Estudo): cartoes de memoria com repeticao espacada
#
# Cada baralho e um arquivo de texto em /sd/cartoes, que da para editar no Mirim ou no app Web:
#   # titulo: Ingles basico
#   # frente: Ingles
#   # verso: Portugues
#   [Viagem]                                                  tema dos cartoes seguintes
#   airport | aeroporto | The airport is far. | O aeroporto fica longe.
#   frente  | verso (varias respostas: separe com ;) | exemplo | traducao do exemplo      (exemplos opcionais)
# Com "# correcao: exata" maiusculas, tracos e simbolos contam (comandos). Para escrever | use \|
#
# O que voce ja estudou fica em /sd/cartoes/progresso/NOME.txt, uma linha por resposta (a ultima vale):
#   sentido|frente|caixa|dia de rever|acertos|erros|dia em que foi visto      e   *||dia|respostas|certas
# Cada acerto sobe uma caixa e o cartao demora mais a voltar; errar volta para o comeco.

import os, json, time
from random import getrandbits
import ui, storage
import painel as P

PASTA = PROG = CONFIG = TITULO = ''                # run() escolhe: /sd/cartoes ou a pasta de outro app (comandos.py)
DIAS = (0, 1, 3, 7, 15, 30, 60, 120)     # dias ate rever, por caixa
SABE = 4                                 # desta caixa em diante o cartao conta como aprendido
NOVOS = (5, 10, 15, 20, 30)
VOLTA = 4                                # o cartao errado reaparece depois de 4 outros
ARTIGOS = ('to ', 'the ', 'a ', 'an ', 'o ', 'os ', 'as ', 'um ', 'uma ')


# ---------------- baralhos ----------------
def usa_pasta(nome):
    global PASTA, PROG, CONFIG
    PASTA = storage.MOUNT + '/' + nome
    PROG = PASTA + '/progresso'
    CONFIG = PROG + '/config.json'


def arquivos():
    try:
        return sorted(f for f in os.listdir(PASTA) if f.endswith('.txt') and not f.startswith('.'))
    except OSError:
        return []


class Baralho:
    def __init__(self, arq):
        self.nome = arq[:-4]
        self.titulo, self.frente, self.verso = self.nome, 'Frente', 'Verso'
        self.correcao = ''
        self.cartoes = []                                  # (frente, [respostas], exemplo, traducao, tema)
        tema, vistos = '', set()
        with open(PASTA + '/' + arq) as f:
            for ln in f:
                ln = ln.strip()
                if ln.startswith('\ufeff'):
                    ln = ln[1:]                            # marca que o Bloco de Notas poe no comeco
                if ln.startswith('#'):
                    k, _, v = ln[1:].partition(':')
                    k, v = k.strip().lower(), v.strip()
                    if v and k in ('titulo', 'frente', 'verso', 'correcao'):
                        setattr(self, k, v)
                elif ln.startswith('[') and ln.endswith(']'):
                    tema = ln[1:-1].strip()
                elif '|' in ln:
                    p = [x.strip().replace('\x01', '|') for x in ln.replace('\\|', '\x01').split('|')] + ['', '']
                    resp = [x.strip() for x in p[1].split(';') if x.strip()]
                    if p[0] and resp and p[0] not in vistos:
                        vistos.add(p[0])
                        self.cartoes.append((p[0], resp, p[2], p[3], tema))
        self.exata = self.correcao == 'exata'
        self.norma = norma_exata if self.exata else norma
        c = _config().get(self.nome, {})
        self.novos = c.get('novos', 10)
        self.sentido = c.get('sentido', 'f')               # 'f' mostra a frente, 'v' mostra o verso
        self._le_progresso()

    # ---- progresso ----
    def _le_progresso(self):
        self.prog, self.hist = {}, {}
        arq = self.arq = PROG + '/' + self.nome + '.txt'
        linhas, inteiro = 0, True
        nomes = os.listdir(PROG)
        if self.nome + '.txt' not in nomes:
            if self.nome + '.txt.novo' not in nomes:
                return
            os.rename(arq + '.novo', arq)                  # desligou no meio da limpeza do arquivo
        with open(arq) as f:
            for ln in f:
                linhas += 1
                inteiro = ln.endswith('\n')
                if inteiro:
                    self._linha(ln[:-1].split('|'))
        if not inteiro or linhas > 300 + 2 * (len(self.prog) + len(self.hist)):
            self._limpa()

    def _linha(self, p):
        try:
            if p[0] == '*':
                d = int(p[2])
                a, b = self.hist.get(d, (0, 0))
                self.hist[d] = (a + int(p[3]), b + int(p[4]))
            else:
                self.prog[(p[0], p[1])] = tuple([int(x) for x in p[2:7]])
        except (ValueError, IndexError):
            pass

    def _limpa(self):
        """Regrava so a ultima linha de cada cartao."""
        novo = self.arq + '.novo'
        with open(novo, 'w') as f:
            for (s, fr), v in self.prog.items():
                f.write('%s|%s|%d|%d|%d|%d|%d\n' % ((s, fr) + v))
            for d, (n, c) in self.hist.items():
                f.write('*||%d|%d|%d\n' % (d, n, c))
        try:
            os.remove(self.arq)
        except OSError:
            pass
        os.rename(novo, self.arq)

    def responde(self, i, nota, hoje):
        """nota 0 errei, 1 dificil, 2 acertei. Grava na hora e devolve o dia de rever."""
        k = (self.sentido, self.cartoes[i][0])
        cx, _, ac, er, dia0 = self.prog.get(k, (0, 0, 0, 0, hoje))
        cx, dias = proxima(cx, nota)
        v = (cx, hoje + dias, ac + (nota > 0), er + (nota == 0), dia0)
        self.prog[k] = v
        n, c = self.hist.get(hoje, (0, 0))
        self.hist[hoje] = (n + 1, c + (nota > 0))
        with open(self.arq, 'a') as f:
            f.write('%s|%s|%d|%d|%d|%d|%d\n*||%d|1|%d\n' % (k + v + (hoje, nota > 0)))

    # ---- contas ----
    def situacao(self, i):
        return self.prog.get((self.sentido, self.cartoes[i][0]))

    def separa(self, hoje):
        """(para rever, nunca vistos, quantos novos ja entraram hoje)."""
        rever, novos, entrou = [], [], 0
        for i in range(len(self.cartoes)):
            s = self.situacao(i)
            if s is None:
                novos.append(i)
            else:
                if s[1] <= hoje:
                    rever.append(i)
                entrou += s[4] == hoje
        return rever, novos, entrou

    def sequencia(self, hoje):
        """Dias seguidos de estudo, ate hoje ou ontem."""
        d = hoje if hoje in self.hist else hoje - 1
        n = 0
        while d in self.hist:
            n += 1
            d -= 1
        return n

    def pergunta(self, i):
        c = self.cartoes[i]
        return c[0] if self.sentido == 'f' else ', '.join(c[1])

    def resposta(self, i):
        c = self.cartoes[i]
        if self.exata:
            return c[1][0]                                 # um comando so; os outros aparecem na lista
        return ', '.join(c[1]) if self.sentido == 'f' else c[0]

    def confere(self, i, texto):
        """'certo', 'quase' (um erro de digitacao), 'outra' (palavra certa de outro cartao) ou 'errado'."""
        c = self.cartoes[i]
        aceitas = c[1] if self.sentido == 'f' else [c[0]]
        t = self.norma(texto)
        certas = set()
        for a in aceitas:
            certas.add(self.norma(a))
            certas.add(self.norma(sem_parenteses(a)))
        certas.discard('')
        if t in certas:
            return 'certo'
        if self.sentido == 'v':
            meus = set([self.norma(x) for x in c[1]])
            for o in self.cartoes:
                if self.norma(o[0]) == t and any([self.norma(x) in meus for x in o[1]]):
                    return 'outra'
        if any([len(a) >= 5 and perto(a, t) for a in certas]):
            return 'quase'
        return 'errado'


def proxima(cx, nota):
    """(caixa nova, dias ate rever)."""
    if nota == 0:
        return 0, 0
    if nota == 1:
        cx = max(1, cx)
        return cx, max(1, DIAS[cx] // 2)
    cx = min(cx + 1, len(DIAS) - 1)
    return cx, DIAS[cx]


def sem_parenteses(s):
    while '(' in s and ')' in s[s.index('('):]:
        a = s.index('(')
        s = s[:a] + s[s.index(')', a) + 1:]
    return s


def norma(s):
    """Sem acento, maiuscula, pontuacao, artigo nem 'to': so o que importa para comparar."""
    s = ui.sem_acento(s).lower().replace('-', ' ')
    s = ' '.join(''.join([ch for ch in s if ch == ' ' or 'a' <= ch <= 'z' or '0' <= ch <= '9']).split())
    for a in ARTIGOS:
        if s.startswith(a):
            return s[len(a):]
    return s


def norma_exata(s):
    """Para comandos: iguala os espacos, as aspas e a ordem das letras de uma opcao (-la = -al)."""
    s = s.replace("'", '"').replace('>>', ' >> ') if '>>' in s else s.replace("'", '"').replace('>', ' > ')
    ps = s.replace('|', ' | ').replace('&&', ' && ').split()
    return ' '.join(['-' + ''.join(sorted(p[1:])) if p[0] == '-' and p[1:].isalpha() else p for p in ps])


def perto(a, b):
    """True se a e b diferem por uma letra trocada, a mais, a menos ou duas invertidas."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < len(a) and i < len(b) and a[i] == b[i]:
        i += 1
    return a[i + 1:] == b[i + 1:] or a[i:] == b[i + 1:] or a[i + 1:] == b[i:] or \
        (a[i + 2:] == b[i + 2:] and a[i:i + 2] == b[i + 1:i + 2] + b[i:i + 1])


def _config():
    try:
        with open(CONFIG) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _salva_config(b):
    c = _config()
    c[b.nome] = {'novos': b.novos, 'sentido': b.sentido}
    with open(CONFIG, 'w') as f:
        json.dump(c, f)


def dia_de_hoje(b):
    """Numero do dia no fuso local. Sem data certa, o ultimo dia estudado."""
    import relogio, tarefas
    if relogio.valida():
        return int(time.time() + tarefas.fuso() * 3600) // 86400
    return max(b.hist) if b.hist else 0


def embaralha(l):
    for i in range(len(l) - 1, 0, -1):
        j = getrandbits(16) % (i + 1)
        l[i], l[j] = l[j], l[i]
    return l


def em_dias(n):
    return 'ja volta' if n == 0 else 'amanha' if n == 1 else '%d dias' % n


# ---------------- telas ----------------
def apresenta(b, i, estado):
    """Primeira vez do cartao: mostra os dois lados. False = Esc."""
    c = b.cartoes[i]
    while True:
        P.moldura('CARTAO NOVO', estado, rodape='Enter continua  Esc termina')
        P.texto(c[4], 8, 22, P.DIM, 38)
        P.quadro(8, 36, P.W - 16, 92)
        y = P.grande(b.pergunta(i), 50, P.BRANCO)
        P.grande(b.resposta(i), max(y + 6, 88), P.VERDE, 2)
        y = P.paragrafo(c[2], 12, 144, P.TXT, 37, 3, 12)
        P.paragrafo(c[3], 12, y + 4, P.DIM, 37, 3, 12)
        P.mostra()
        k = ui.getkey()
        if k == 'enter':
            return True
        if k == 'esc':
            return False


def pergunta(b, i, estado):
    """Mostra um lado e espera a resposta digitada. Devolve o texto ('' = so virar) ou None (Esc)."""
    c = b.cartoes[i]
    de, para = (b.frente, b.verso) if b.sentido == 'f' else (b.verso, b.frente)
    buf = ''
    while True:
        P.moldura(TITULO, estado, rodape='Enter vira  Esc termina')
        P.texto(c[4], 8, 22, P.DIM, 24)
        P.direita(ui.sem_acento(de).upper()[:12], P.W - 8, 22, P.DIM)
        P.quadro(8, 36, P.W - 16, 92)
        P.grande(b.pergunta(i), 66, P.BRANCO)
        if b.sentido == 'v' and c[3]:
            P.paragrafo(c[3], 12, 136, P.DIM, 37, 2, 12)   # o exemplo ajuda a saber qual palavra e
        P.texto(('%s:' if b.exata else 'EM %s:') % ui.sem_acento(para).upper(), 12, 168, P.DIM, 36)
        P.quadro(8, 180, P.W - 16, 22, False)
        s = buf[-35:]
        P.c.text(s, 14, 187, P.BRANCO)
        P.c.rect(14 + len(s) * 8, 186, 7, 10, P.VERDE, True)
        P.texto('Digite, ou so Enter para ver', 12, 208, P.DIM)
        P.mostra()
        k = ui.getkey()
        if k == 'enter':
            return buf.strip()
        if k == 'esc':
            return None
        if k in ('\x08', '\x7f'):
            buf = buf[:-1]
        elif ui.is_char(k) and len(buf) < 60:
            buf += k


VEREDITO = {'certo': ('CERTO', 2), 'quase': ('QUASE: confira as letras', 1),
            'outra': ('TAMBEM SERVE, mas o cartao e outro', 1), 'errado': ('NAO BATEU', 0)}


def vira(b, i, texto, estado):
    """Mostra a resposta e pergunta como foi. Devolve a nota 0, 1, 2 ou None (Esc)."""
    c = b.cartoes[i]
    v, sel = VEREDITO[b.confere(i, texto)] if texto else ('', 2)
    cor = (P.LARANJA, P.AMARELO, P.VERDE)[sel]
    s = b.situacao(i)
    cx = s[0] if s else 0
    while True:
        P.moldura(TITULO, estado, rodape='1 2 3 ou setas e Enter')
        P.centro(b.pergunta(i), 24, P.DIM)
        P.quadro(8, 38, P.W - 16, 52)
        P.grande(b.resposta(i), 48, P.BRANCO, 2)
        y = 98
        if texto:
            P.texto(v, 12, y, cor, 37)
            P.texto('voce: ' + texto, 12, y + 12, P.TXT, 37)
            y += 28
        y = P.paragrafo(c[2], 12, y, P.TXT, 37, 2, 12)
        P.paragrafo(c[3], 12, y + 2, P.DIM, 37, 2, 12)
        for n, (nome, cn) in enumerate((('Errei', P.LARANJA), ('Dificil', P.AMARELO), ('Acertei', P.VERDE))):
            x = 8 + n * 102
            P.c.rect(x, 182, 100, 36, P.SEL if n == sel else P.FUNDO_Q, True)
            P.c.rect(x, 182, 100, 36, cn if n == sel else P.LINHA)
            P.texto('%d %s' % (n + 1, nome), x + 8, 189, cn if n == sel else P.TXT)
            P.texto(em_dias(proxima(cx, n)[1]), x + 24, 203, P.DIM)
        P.mostra()
        k = ui.getkey()
        if k in ('1', '2', '3'):
            return int(k) - 1
        if k == 'left':
            sel = max(0, sel - 1)
        elif k == 'right':
            sel = min(2, sel + 1)
        elif k == 'enter':
            return sel
        elif k == 'esc':
            return None


def monta_fila(rever, novos):
    """Os vencidos embaralhados, com um novo a cada dois. Novo entra como (i, True): primeiro e apresentado."""
    fila = [(i, False) for i in embaralha(list(rever))]
    for n, i in enumerate(novos):
        fila.insert(min(len(fila), n * 3), (i, True))
    return fila


def estuda(b, rever, novos, hoje):
    fila = monta_fila(rever, novos)
    notas = [0, 0, 0]
    erradas = []
    while fila:
        i, novo = fila.pop(0)
        estado = 'FALTAM %d' % len(set([x[0] for x in fila] + [i]))
        if novo:
            if not apresenta(b, i, estado):
                break
            fila.insert(min(len(fila), 2), (i, False))
            continue
        t = pergunta(b, i, estado)
        if t is None:
            break
        nota = vira(b, i, t, estado)
        if nota is None:
            break
        b.responde(i, nota, hoje)
        notas[nota] += 1
        if nota == 0:
            fila.insert(min(len(fila), VOLTA), (i, False))
            if i not in erradas:
                erradas.append(i)
    if sum(notas):
        resumo(b, notas, erradas, hoje)


def resumo(b, notas, erradas, hoje):
    total = sum(notas)
    amanha = len(b.separa(hoje + 1)[0])
    while True:
        P.moldura('RESUMO', b.titulo.upper()[:20], P.DIM, rodape='Enter continua')
        for x, nome, n, cor in ((8, 'ACERTEI', notas[2], P.VERDE), (112, 'DIFICIL', notas[1], P.BRANCO),
                                (216, 'ERREI', notas[0], P.CINZA)):
            P.texto(nome, x, 26, P.DIM)
            P.digitos('%02d' % n, x, 40, cor, 6)
        P.texto('%d%% de acerto em %d respostas' % (100 * (notas[1] + notas[2]) // total, total), 8, 84, P.TXT)
        P.barra(8, 98, P.W - 16, (notas[1] + notas[2]) / total, P.VERDE, 5)
        P.texto('Amanha: %d para rever' % amanha, 8, 112, P.TXT)
        if erradas:
            P.texto('PARA PRESTAR ATENCAO', 8, 134, P.DIM)
            for n, i in enumerate(erradas[:6]):
                P.texto('%s = %s' % (b.cartoes[i][0], ', '.join(b.cartoes[i][1])), 8, 148 + n * 12, P.TXT, 38)
        P.mostra()
        if ui.getkey() in ('enter', 'esc'):
            return


def lista(b):
    sel = 0
    while True:
        itens = []
        for i, c in enumerate(b.cartoes):
            s = b.situacao(i)
            itens.append(('%s = %s' % (c[0], ', '.join(c[1])),
                          '%s  %s' % (c[4], 'novo' if s is None else 'caixa %d  %d certas %d erradas' % (s[0], s[2], s[3]))))
        sel = P.lista(b.titulo.upper()[:20], itens, sel, rodape='Enter ve o cartao  Esc volta')
        if sel is None:
            return
        c = b.cartoes[sel]
        P.aviso(b.titulo.upper()[:20], [c[0], (' ou ' if b.exata else ', ').join(c[1]), '', c[2], c[3]], P.VERDE)


def tela_baralho(b):
    import relogio
    while True:
        hoje = dia_de_hoje(b)
        rever, novos, entrou = b.separa(hoje)
        cota = min(len(novos), max(0, b.novos - entrou))
        total = len(b.cartoes)
        sabe = sum([(b.situacao(i) or (0,))[0] >= SABE for i in range(total)])
        de, para = (b.frente, b.verso) if b.sentido == 'f' else (b.verso, b.frente)
        P.moldura(b.titulo.upper()[:20], '%d CARTOES' % total, P.DIM, rodape='Enter estuda  Esc volta')
        for x, nome, n, cor in ((8, 'PARA REVER', len(rever), P.VERDE), (112, 'NOVOS HOJE', cota, P.BRANCO),
                                (P.DX, 'SEQUENCIA', b.sequencia(hoje), P.CINZA)):
            P.texto(nome, x, 22, P.DIM)
            P.digitos('%02d' % n, x, 36, cor, 5)
        P.texto('ULTIMOS 14 DIAS', 8, 72, P.DIM)
        P.quadro(8, 84, 194, 74)
        h = [b.hist.get(hoje - 13 + j, (0, 0))[0] for j in range(14)]
        topo = max(max(h), 10)
        for j, n in enumerate(h):
            a = 62 * n // topo
            if n:
                P.c.rect(15 + j * 13, 154 - max(2, a), 9, max(2, a), P.VERDE if j == 13 else P.CINZA, True)
        for n, (nome, q, cor) in enumerate((('SEI', sabe, P.VERDE), ('APRENDENDO', total - len(novos) - sabe, P.AMARELO),
                                            ('POR VER', len(novos), P.CINZA))):
            y = 84 + n * 26
            P.texto(nome, P.DX, y, P.DIM)
            P.direita(str(q), P.W - 8, y, P.TXT)
            P.barra(P.DX, y + 13, P.DL - 2, q / max(1, total), cor)
        op = [('N', '%d novos por dia' % b.novos), ('L', 'Ver os cartoes')]
        if not b.exata:
            op.insert(0, ('S', '%s > %s' % (de, para)))
        for n, (t, s) in enumerate(op):
            P.texto(t, 8, 170 + n * 13, P.VERDE)
            P.texto(s, 26, 170 + n * 13, P.TXT, 34)
        if not relogio.valida():
            P.texto('Sem data: ligue o Wi-Fi', 8, 211, P.LARANJA)
        P.mostra()
        k = ui.getkey()
        if k == 'esc':
            return
        if k in ('s', 'S') and not b.exata:
            b.sentido = 'v' if b.sentido == 'f' else 'f'
            _salva_config(b)
        elif k in ('n', 'N'):
            b.novos = NOVOS[(NOVOS.index(b.novos) + 1) % len(NOVOS)] if b.novos in NOVOS else 10
            _salva_config(b)
        elif k in ('l', 'L'):
            lista(b)
        elif k == 'enter':
            if not rever and not cota:
                if not novos:
                    P.aviso(b.titulo.upper()[:20], ['Tudo em dia!', 'Nenhum cartao para hoje. Volte amanha.'], P.VERDE)
                    continue
                if not ui.confirm(b.titulo, 'Voce ja fez os cartoes de hoje. Ver mais %d novos?' % min(5, len(novos))):
                    continue
                cota = min(5, len(novos))
            estuda(b, rever, novos[:cota], hoje)


def run(pasta='cartoes', titulo='Cartoes'):
    global TITULO
    TITULO = titulo.upper()
    usa_pasta(pasta)
    if not storage.mounted():
        storage.mount()
    if not arquivos():
        ui.message(titulo, ['Nenhum baralho encontrado.', '', 'Copie a pasta sd/%s do' % pasta,
                            'repositorio para /sd/' + pasta, 'no cartao SD.'])
        return
    try:
        try:
            os.mkdir(PROG)
        except OSError:
            pass
        sel = 0
        while True:
            import espera
            espera.abrir(titulo, 'Abrindo os baralhos', atraso=250)
            bs = [Baralho(a) for a in arquivos()]
            itens = []
            for b in bs:
                rever, novos, entrou = b.separa(dia_de_hoje(b))
                itens.append((b.titulo, '%d para rever   %d novos hoje' % (len(rever), min(len(novos), max(0, b.novos - entrou)))))
            sel = P.lista(TITULO, itens, sel, rodape='setas  Enter abre  Esc volta')
            if sel is None:
                return
            if bs[sel].cartoes:
                tela_baralho(bs[sel])
            else:
                P.aviso(TITULO, ['Baralho vazio', 'Cada linha do arquivo e: frente | verso'])
    except OSError as e:
        ui.message('Erro', ['Nao li ou gravei no cartao SD.', str(e), '', 'O que ja foi respondido ficou salvo.'])
    finally:
        P.soltar()
