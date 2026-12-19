# web_estudo.py — aba "Estudo" do app Web: a categoria Estudo do Mirim no celular ou no PC
#
# Carregado pelo web.py (extensoes(): todo web_*.py da flash com registrar(web)).
# Paginas:  /estudo             os apps da categoria, com o progresso de cada um
#           /estudo/python      exercicios de Python por nivel        /estudo/ver?id=   um exercicio
#           /estudo/baralhos    baralhos de cartoes, comandos ou pentest (?p=)      /estudo/baralho   os cartoes
#           /estudo/concursos   materias, simulado e erros            /estudo/questoes  perguntas para treinar na pagina
#           /estudo/sql         exercicios de SQL                     /estudo/sql/ver?id=
#           /estudo/contas, /estudo/morse, /estudo/circuitos, /estudo/pentest
#
# Da para criar baralhos, cartoes e questoes por aqui. O progresso so muda estudando no Mirim.

import os, json, gc
import storage

# chave: (rota da pagina de cima, nome, pasta no cartao SD)
BARALHOS = {'cartoes': ('/estudo', 'Cartões'), 'comandos': ('/estudo', 'Terminal'), 'pentest': ('/estudo/pentest', 'Comandos de rede')}
CAIXAS = 7                                       # a ultima caixa do cartoes.DIAS

JS_FILTRO = '''<script>
const q=document.getElementById('q'),ct=document.getElementById('ct'),ls=[...document.querySelectorAll('[data-t]')];
const sa=s=>s.normalize('NFD').replace(/[\\u0300-\\u036f]/g,'').toLowerCase();ls.forEach(l=>l.t=sa(l.textContent));
q.oninput=()=>{const v=sa(q.value);let n=0;ls.forEach(l=>{const s=l.t.includes(v);l.hidden=!s;n+=s});ct.textContent=n+' de '+ls.length};
</script>'''
JS_QUIZ = '''<script>
let feitas=0,certas=0;const pl=document.getElementById('pl');
document.querySelectorAll('.qz').forEach(c=>{const bs=[...c.querySelectorAll('button')];bs.forEach(b=>b.onclick=()=>{
 const ok='c' in b.dataset;feitas++;certas+=ok;bs.forEach(x=>{x.disabled=true;if('c' in x.dataset){x.style.opacity=1;x.style.borderColor=COR.verde;x.style.color=COR.verde}});
 if(!ok){b.style.opacity=1;b.style.borderColor=COR.vermelho;b.style.color=COR.vermelho}
 const r=c.querySelector('.r');r.hidden=false;r.firstChild.textContent=ok?'Certo. ':'Errado. ';r.firstChild.style.color=ok?COR.verde:COR.vermelho;
 pl.textContent=certas+' certas de '+feitas+' respondidas'})});
</script>'''


def _q(s):
    return ''.join([chr(c) if c < 128 and (chr(c).isalpha() or chr(c).isdigit() or chr(c) in '-_.') else '%%%02X' % c for c in s.encode()])


def _linha(s):
    """Uma linha so, sem espaco sobrando."""
    return ' '.join((s or '').split())


def _campo(s):
    return _linha(s).replace('|', '\\|')


def _nome_arquivo(titulo):
    import ui
    s = ''.join([c if 'a' <= c <= 'z' or '0' <= c <= '9' else '_' for c in ui.sem_acento(titulo).lower()])
    return '_'.join([p for p in s.split('_') if p])[:32]


def _existe(p):
    try:
        os.stat(p)
        return True
    except OSError:
        return False


def _cria(pasta, nome, texto):
    """Arquivo novo; nunca por cima de outro. Devolve o nome, ou None se ja existe."""
    if not _existe(pasta):
        os.mkdir(pasta)
    if not nome or _existe(pasta + '/' + nome + '.txt'):
        return None
    with open(pasta + '/' + nome + '.txt', 'w') as f:
        f.write(texto)
    return nome + '.txt'


def _ultimo_tema(arq):
    """(o ultimo [Tema] do arquivo, se ele termina em fim de linha)."""
    tema, ln = '', '\n'
    with open(arq) as f:
        for ln in f:
            s = ln.strip()
            if s.startswith('[') and s.endswith(']'):
                tema = s[1:-1].strip()
    return tema, ln.endswith('\n')


def _acrescenta(arq, tema, texto):
    """Poe no fim do arquivo, com o [Tema] antes se for outro."""
    ult, fim = _ultimo_tema(arq)
    with open(arq, 'a') as f:
        f.write(('' if fim else '\n') + ('\n[%s]\n' % tema if tema and tema != ult else '') + texto)


def _nome_materia(arq):
    try:
        with open(storage.MOUNT + '/concursos/' + arq) as f:
            ln = f.readline().replace('\ufeff', '')
    except OSError:
        ln = ''
    return ln[7:].strip() if ln.startswith('# nome:') else arq[:-4]


def _tema(s):
    return _linha(s).replace('[', '').replace(']', '')


def registrar(web):
    app, pagina, esc, msg_html, redirect = web.app, web.pagina, web.esc, web.msg_html, web.redirect

    def pg(titulo, corpo, script='', cima=None):
        topo = ''
        if cima:
            topo = '<p class="crumb">%s / <b>%s</b></p>' % (' / '.join(['<a href="%s">%s</a>' % (h, esc(n)) for h, n in cima]), esc(titulo))
        gc.collect()
        return pagina(titulo, topo + corpo, '/estudo', script)

    ESTUDO = ('/estudo', 'Estudo')

    def falta(titulo, pasta):
        return pg(titulo, msg_html('Nada encontrado. Copie a pasta sd/%s do repositorio para /sd/%s no cartao.' % (pasta, pasta), True), cima=(ESTUDO,))

    def barra(parte, total):
        return '<div class="bar"><i style="width:%d%%"></i></div>' % (100 * parte // max(1, total))

    def numeros(*pares):
        """Quadros com um rotulo e um valor."""
        return '<div class="grid">' + ''.join(['<div class="card" style="margin:0"><span class="k">%s</span><br><b style="font-size:22px">%s</b></div>'
                                               % (esc(r), esc(v)) for r, v in pares]) + '</div>'

    def no_mirim(txt):
        return '<div class="card"><b>No Mirim:</b> %s</div>' % txt

    def marca(ok):
        return '<span class="ok">&#9670;</span>' if ok else '<span class="k">&#9671;</span>'

    def quantos(pasta, fim='.txt'):
        try:
            return len([f for f in os.listdir(storage.MOUNT + '/' + pasta) if f.endswith(fim) and not f.startswith('.')])
        except OSError:
            return 0

    # ---- inicio da aba ----
    @app.route('/estudo')
    def estudo_pg(req):
        if not storage.mounted():
            return pg('Estudo', msg_html('Cartao SD nao montado: os estudos ficam nele.', True))
        import quiz, icons, estudo
        try:
            with open(quiz.ARQ) as f:
                rec = json.load(f)
        except (OSError, ValueError):
            rec = {}
        r = lambda a: rec.get(a, {})
        n = lambda k, um, mais: '%d %s' % (k, um if k == 1 else mais)
        feitos = len([1 for v in estudo.progresso().values() if v])
        contas, conc, pen, circ = r('contas'), r('concursos'), r('pentest'), r('circuitos').get('perguntas')
        apps = (('python', 'python', 'Python', n(feitos, 'exercício feito', 'exercícios feitos')),
                ('baralhos?p=cartoes', 'cartoes', 'Cartões', n(quantos('cartoes'), 'baralho', 'baralhos')),
                ('contas', 'contas', 'Contas', 'recorde %d' % max(contas.values()) if contas else 'contra o relógio'),
                ('baralhos?p=comandos', 'comandos', 'Terminal', n(quantos('comandos'), 'baralho', 'baralhos')),
                ('morse', 'morse', 'Morse', '%d letras liberadas' % max(4, r('morse').get('letras', 4))),
                ('circuitos', 'circuitos', 'Circuitos', 'perguntas' if circ is None else 'recorde %d' % circ),
                ('sql', 'sql', 'SQL', n(len(r('sql')), 'exercício feito', 'exercícios feitos')),
                ('concursos', 'concursos', 'Concursos', n(len(conc.get('erros', [])), 'erro para rever', 'erros para rever')),
                ('pentest', 'pentest', 'Pentest', n(pen.get('lab', 0), 'missão feita', 'missões feitas')))
        corpo = '<div class="grid">'
        for h, ic, nome, leg in apps:
            ic = ic if ic in icons.ICONES else 'estudo'
            corpo += '<a class="tile" href="/estudo/%s"><span class="i"><img src="/icone/%s?v=%s" alt=""></span>%s<br><small>%s</small></a>' % (
                h, ic, web.CSS_VER, nome, leg)
        corpo += '</div><p class="k">O progresso vem do Mirim: ele só muda quando você estuda lá. Por aqui dá para consultar tudo e criar cartões e questões.</p>'
        return pg('Estudo', corpo)

    # ---- Python ----
    @app.route('/estudo/python')
    def estudo_python(req):
        import estudo
        if not estudo.disponivel():
            return falta('Python', 'estudo')
        p = estudo.progresso()
        corpo = no_mirim('<b>Estudo</b> &rarr; <b>Python</b> &rarr; nível &rarr; exercício &rarr; <i>Escrever solucao</i>. '
                         'Depois escolha <i>Testar</i>: quando todos os testes passam, o exercício fica marcado aqui.')
        for nv in estudo.carregar():
            exs = nv['exercicios']
            feitos = len([1 for e in exs if p.get(e['id'])])
            corpo += '<h2>%s &middot; %d/%d</h2><div class="card"><p class="k" style="margin-top:0">%s</p>%s<table style="margin-top:10px">' % (
                esc(nv['nivel']), feitos, len(exs), esc(nv.get('resumo', '')), barra(feitos, len(exs)))
            for e in exs:
                corpo += '<tr><td style="width:28px">%s</td><td class="k" style="width:44px">%s</td><td><a href="/estudo/ver?id=%s">%s</a></td><td class="k">%s()</td></tr>' % (
                    marca(p.get(e['id'])), e['id'], e['id'], esc(e['titulo']), esc(e['funcao']))
            corpo += '</table></div>'
        return pg('Python', corpo, cima=(ESTUDO,))

    def vizinhos(exs, pos, rota, lista):
        nav = []
        if pos > 0:
            nav.append('<a href="%s?id=%s">&larr; anterior</a>' % (rota, exs[pos - 1]['id']))
        nav.append('<a href="%s">todos</a>' % lista)
        if pos < len(exs) - 1:
            nav.append('<a href="%s?id=%s">próximo &rarr;</a>' % (rota, exs[pos + 1]['id']))
        return '<p class="row">%s</p>' % ' &middot; '.join(nav)

    @app.route('/estudo/ver')
    def estudo_ver(req):
        import estudo
        if not estudo.disponivel():
            return redirect('/estudo/python')
        n, e = estudo.achar(estudo.carregar(), req.args.get('id', ''))
        cima = (ESTUDO, ('/estudo/python', 'Python'))
        if e is None:
            return pg('Python', msg_html('Exercicio nao encontrado.', True), cima=cima), 404
        corpo = msg_html('Concluído: todos os testes passaram no Mirim.') if estudo.progresso().get(e['id']) else ''
        corpo += '<div class="card">%s</div>' % '<br>'.join([esc(l) for l in e['descricao'].split('\n')])
        corpo += '<div class="card"><b>Escreva no Mirim</b> <span class="k">(Estudo &rarr; Python &rarr; %s &rarr; %s)</span><pre>%s</pre>' % (
            esc(n['nivel']), e['id'], esc(e['modelo']))
        corpo += '<b>Exemplos (testes)</b><table>'
        for args, r in e['testes']:
            corpo += '<tr><td><code>%s</code></td><td class="k">&rarr;</td><td><code>%s</code></td></tr>' % (
                esc(estudo.chamada(e, args)), esc(estudo.mostrar(r)))
        corpo += '</table></div>'
        cod = estudo.ler_resposta(e['id'])
        if cod:
            corpo += '<div class="card"><b>Sua resposta</b> <span class="k">(%s)</span><pre>%s</pre></div>' % (esc(estudo.resposta(e['id'])), esc(cod))
        corpo += dica_solucao(e) + vizinhos(n['exercicios'], n['exercicios'].index(e), '/estudo/ver', '/estudo/python')
        return pg('%s - %s' % (e['id'], e['titulo']), corpo, cima=cima)

    def dica_solucao(e):
        return ('<details class="card"><summary>Dica</summary><p>%s</p></details>'
                '<details class="card"><summary>Solução (tente antes!)</summary><pre>%s</pre></details>' % (esc(e.get('dica', '')), esc(e.get('solucao', ''))))

    # ---- baralhos de cartoes ----
    def abre_baralhos(p):
        """Prepara o cartoes.py para a pasta pedida. Devolve (modulo, pasta, rota de cima, nome)."""
        import cartoes
        if p not in BARALHOS:
            p = 'cartoes'
        cartoes.usa_pasta(p)
        if cartoes.arquivos() and not _existe(cartoes.PROG):
            os.mkdir(cartoes.PROG)                         # o Baralho procura o progresso nela
        cima, nome = BARALHOS[p]
        return cartoes, p, ((ESTUDO,) if cima == '/estudo' else (ESTUDO, ('/estudo/pentest', 'Pentest'))), nome

    @app.route('/estudo/baralhos', methods=['GET', 'POST'])
    def estudo_baralhos(req):
        if not storage.mounted():
            return redirect('/estudo')
        ca, p, cima, nome = abre_baralhos(req.args.get('p', ''))
        msg = ''
        if req.method == 'POST':
            f = req.form or {}
            t = _linha(f.get('titulo', ''))
            try:
                arq = _cria(ca.PASTA, _nome_arquivo(t), '# titulo: %s\n# frente: %s\n# verso: %s\n%s\n' % (
                    t, _linha(f.get('frente', '')) or 'Frente', _linha(f.get('verso', '')) or 'Verso', '# correcao: exata\n' if f.get('exata') else ''))
                if arq:
                    web.log('baralho ' + arq[:24])
                    return redirect('/estudo/baralho?p=%s&a=%s' % (p, _q(arq)))
                msg = 'Escolha outro titulo: esse esta vazio ou ja existe.'
            except OSError as e:
                msg = 'Nao gravei no cartao: %s' % e
        corpo = msg_html(msg, True)
        tot = ap = rv = 0
        linhas = ''
        for a in ca.arquivos():
            try:
                b = ca.Baralho(a)
            except (OSError, ValueError) as e:
                linhas += '<tr><td>%s</td><td colspan="4" class="k">nao li: %s</td></tr>' % (esc(a), esc(e))
                continue
            rever, novos, _ = b.separa(ca.dia_de_hoje(b))
            sabe = len([1 for i in range(len(b.cartoes)) if (b.situacao(i) or (0,))[0] >= ca.SABE])
            tot, ap, rv = tot + len(b.cartoes), ap + sabe, rv + len(rever)
            linhas += ('<tr><td><a href="/estudo/baralho?p=%s&amp;a=%s">%s</a>%s</td><td>%d</td><td>%d</td><td>%d</td><td>%d</td></tr>' % (
                p, _q(a), esc(b.titulo), barra(sabe, len(b.cartoes)), len(b.cartoes), len(novos), len(rever), sabe))
        corpo += numeros(('cartões', tot), ('para rever', rv), ('aprendidos', ap))
        corpo += '<div class="card"><table style="overflow-wrap:normal"><tr><th>Baralho</th><th>Cartões</th><th>Novos</th><th>Rever</th><th>Sabe</th></tr>%s</table></div>' % (
            linhas or '<tr><td colspan="5" class="k">nenhum baralho em /sd/%s</td></tr>' % p)
        corpo += ('<details class="card"><summary>Criar baralho</summary><form method="post" class="row" style="margin-top:10px">'
                  '<input name="titulo" placeholder="título" maxlength="32" required><input name="frente" placeholder="frente (Inglês)">'
                  '<input name="verso" placeholder="verso (Português)"><label><input type="checkbox" name="exata" value="1"%s> correção exata (comandos)</label>'
                  '<button class="p">Criar</button></form></details>' % ('' if p == 'cartoes' else ' checked'))
        return pg(nome, corpo, cima=cima)

    @app.route('/estudo/baralho', methods=['GET', 'POST'])
    def estudo_baralho(req):
        if not storage.mounted():
            return redirect('/estudo')
        ca, p, cima, nome = abre_baralhos(req.args.get('p', ''))
        cima += (('/estudo/baralhos?p=' + p, nome),)
        a = req.args.get('a', '')
        if a not in ca.arquivos():
            return pg('Baralho', msg_html('Baralho nao encontrado.', True), cima=cima), 404
        b = ca.Baralho(a)
        arq, msg, erro, v = ca.PASTA + '/' + a, 'Cartão criado.' if req.args.get('ok') else '', False, {}
        if req.method == 'POST':
            v = req.form or {}
            fr, vs = _linha(v.get('frente', '')), _linha(v.get('verso', ''))
            erro = True
            if not fr or not vs.replace(';', '').strip():
                msg = 'Preencha a frente e o verso.'
            elif fr[0] in '#[' or '|' in fr:               # o | separa os campos no arquivo de progresso
                msg = 'A frente nao pode ter | nem comecar com # ou [.'
            elif fr in [c[0] for c in b.cartoes]:
                msg = 'Ja existe um cartao com essa frente.'
            else:
                try:
                    cs = [_campo(v.get(k, '')) for k in ('frente', 'verso', 'exemplo', 'traducao')]
                    while not cs[-1]:
                        cs.pop()
                    _acrescenta(arq, _tema(v.get('tema', '')), ' | '.join(cs) + '\n')
                    return redirect('/estudo/baralho?p=%s&a=%s&ok=1' % (p, _q(a)))
                except OSError as e:
                    msg = 'Nao gravei no cartao: %s' % e
        hoje = ca.dia_de_hoje(b)
        rever, novos, _ = b.separa(hoje)
        n = len(b.cartoes)
        corpo = msg_html(msg, erro)
        corpo += numeros(('cartões', n), ('novos', len(novos)), ('para rever', len(rever)), ('dias seguidos', b.sequencia(hoje)))
        c = lambda k, ph, mais='': '<input name="%s" placeholder="%s" value="%s"%s>' % (k, ph, esc(v.get(k, '')), mais)
        corpo += ('<details class="card"%s><summary>Criar cartão</summary><form method="post" class="row" style="margin-top:10px">%s%s%s%s%s'
                  '<button class="p">Criar</button></form><p class="k">Várias respostas: separe com ponto e vírgula. O exemplo e a tradução são opcionais.</p></details>' % (
                      ' open' if erro or req.args.get('ok') or not n else '', c('frente', esc(b.frente), ' required'), c('verso', esc(b.verso), ' required'),
                      c('exemplo', 'exemplo'), c('traducao', 'tradução do exemplo'),
                      '<input name="tema" placeholder="tema" value="%s">' % esc(v.get('tema', _ultimo_tema(arq)[0]))))
        corpo += '<div class="row" style="margin-bottom:10px"><input id="q" placeholder="buscar no baralho"><span class="k" id="ct">%d cartões</span><span style="flex:1"></span><a href="/editar?f=%s">editar o arquivo</a></div>' % (
            n, _q(arq))
        out, tema = [corpo, '<div class="card"><table><tr><th>%s</th><th>%s</th><th>Situação</th></tr>' % (esc(b.frente), esc(b.verso))], None
        for i, (fr, resp, ex, tr, tm) in enumerate(b.cartoes):
            s = b.situacao(i)
            if s is None:
                st = '<span class="k">novo</span>'
            else:
                st = 'rever' if s[1] <= hoje else 'em %d d' % (s[1] - hoje)
                st = '<span style="color:var(--%s)">%s</span>%s' % ('laranja' if s[1] <= hoje else 'txt', st, barra(s[0], CAIXAS))
            if tm != tema:
                tema = tm
                out.append('<tr><td colspan="3" class="k">%s</td></tr>' % esc(tm)) if tm else None
            out.append('<tr data-t><td><b>%s</b></td><td>%s%s</td><td style="min-width:70px">%s</td></tr>' % (
                esc(fr), esc('; '.join(resp)), '<br><span class="k">%s%s</span>' % (esc(ex), ' / ' + esc(tr) if tr else '') if ex else '', st))
        out.append('</table></div>')
        return pg(b.titulo, ''.join(out), JS_FILTRO, cima)

    # ---- perguntas de multipla escolha ----
    def fonte(a):
        """'concursos/1_portugues.txt' -> (arquivo, nome, caminho ate a pagina), ou None se nao for de perguntas."""
        pasta, _, arq = a.partition('/')
        if '/' in arq or '\\' in arq or arq.startswith('.') or not arq.endswith('.txt'):
            return None
        if pasta == 'concursos':
            nome, cima = _nome_materia(arq), (ESTUDO, ('/estudo/concursos', 'Concursos'))
        elif a == 'perguntas/circuitos.txt':
            nome, cima = 'Circuitos', (ESTUDO,)
        elif a == 'perguntas/pentest.txt':
            nome, cima = 'Perguntas', (ESTUDO, ('/estudo/pentest', 'Pentest'))
        else:
            return None
        cam = storage.MOUNT + '/' + a
        return (cam, nome, cima) if _existe(cam) else None

    def treino(qs):
        """As perguntas com botoes: a pagina corrige, mas nao grava nada."""
        import quiz
        out, tema = ['<div class="card"><b id="pl">Toque na resposta</b><br><span class="k">Treino livre: não muda o progresso do Mirim.</span></div>'], None
        for t, perg, ops, expl, _ in qs:
            if t != tema:
                tema = t
                out.append('<h2>%s</h2>' % esc(t))
            bs = ['<button%s>%s</button>' % (' data-c' if i == 0 else '', esc(o)) for i, o in enumerate(ops)]
            if set(ops) == {'Certo', 'Errado'}:
                bs.sort(key=lambda x: x.endswith('>Errado</button>'))
            else:
                quiz.embaralha(bs)
            out.append('<div class="card qz"><b>%s</b><div class="row" style="margin-top:10px;flex-direction:column;align-items:stretch">%s</div>'
                       '<p class="r" hidden style="margin-bottom:0"><b> </b>%s</p></div>' % (esc(perg), ''.join(bs).replace('<button', '<button style="text-align:left"'), esc(expl)))
        return ''.join(out)

    @app.route('/estudo/questoes', methods=['GET', 'POST'])
    def estudo_questoes(req):
        if not storage.mounted():
            return redirect('/estudo')
        import quiz
        a = req.args.get('a', '')
        if a == 'erros':
            import concursos
            cad = concursos.Caderno()
            qs = [q for _, _, l in materias() for q in l if concursos.marca(q) in cad.erros]
            cima = (ESTUDO, ('/estudo/concursos', 'Concursos'))
            if not qs:
                return pg('Rever erros', msg_html('Nada para rever. As questões que você errar no Mirim aparecem aqui.'), cima=cima)
            return pg('Rever erros', treino(qs), JS_QUIZ, cima)
        f = fonte(a)
        if f is None:
            return pg('Perguntas', msg_html('Arquivo de perguntas nao encontrado.', True), cima=(ESTUDO,)), 404
        cam, nome, cima = f
        msg, erro, v = 'Questão criada.' if req.args.get('ok') else '', False, {}
        if req.method == 'POST':
            v = req.form or {}
            perg, certa = _linha(v.get('pergunta', '')), _linha(v.get('certa', ''))
            erradas = [x for x in [_linha(v.get('e%d' % i, '')) for i in (1, 2, 3)] if x]
            erro = True
            if not perg or not certa or not erradas:
                msg = 'Preencha a pergunta, a resposta certa e pelo menos uma errada.'
            elif len(set([certa] + erradas)) <= len(erradas):
                msg = 'Ha respostas repetidas.'
            else:
                try:
                    ex = _linha(v.get('explica', ''))
                    _acrescenta(cam, _tema(v.get('tema', '')), '\n? %s\n+ %s\n%s%s' % (
                        perg, certa, ''.join(['- %s\n' % x for x in erradas]), '= %s\n' % ex if ex else ''))
                    return redirect('/estudo/questoes?a=%s&ok=1' % _q(a))
                except OSError as e:
                    msg = 'Nao gravei no cartao: %s' % e
        qs = quiz.carrega(cam)
        c = lambda k, ph, mais='': '<input name="%s" placeholder="%s" value="%s"%s style="width:100%%">' % (k, ph, esc(v.get(k, '')), mais)
        corpo = msg_html(msg, erro)
        corpo += ('<details class="card"%s><summary>Criar questão</summary><form method="post" class="row" style="margin-top:10px">%s%s%s%s%s%s'
                  '<input name="tema" placeholder="tema" value="%s"><button class="p">Criar</button></form></details>' % (
                      ' open' if erro or not qs else '', c('pergunta', 'pergunta', ' required'), c('certa', 'resposta certa', ' required'),
                      c('e1', 'resposta errada', ' required'), c('e2', 'outra errada (opcional)'), c('e3', 'outra errada (opcional)'),
                      c('explica', 'explicação (opcional)'), esc(v.get('tema', _ultimo_tema(cam)[0]))))
        corpo += '<p class="row"><span class="k">%d perguntas</span><span style="flex:1"></span><a href="/editar?f=%s">editar o arquivo</a></p>' % (len(qs), _q(cam))
        return pg(nome, corpo + treino(qs), JS_QUIZ, cima)

    # ---- concursos ----
    def materias():
        import concursos
        try:
            return concursos.carrega()
        except OSError:
            return []

    @app.route('/estudo/concursos', methods=['GET', 'POST'])
    def estudo_concursos(req):
        if not storage.mounted():
            return redirect('/estudo')
        import concursos
        msg = ''
        if req.method == 'POST':
            t = _linha((req.form or {}).get('nome', ''))
            try:
                arq = _cria(concursos.PASTA, _nome_arquivo(t), '# nome: %s\n' % t)
                if arq:
                    web.log('materia ' + arq[:24])
                    return redirect('/estudo/questoes?a=' + _q('concursos/' + arq))
                msg = 'Escolha outro nome: esse esta vazio ou ja existe.'
            except OSError as e:
                msg = 'Nao gravei no cartao: %s' % e
        ms, cad = materias(), concursos.Caderno()
        vistas, erros = set(cad.vistas), set(cad.erros)
        tot = vt = er = 0
        linhas = ''
        for c, nome, qs in ms:
            mc = [concursos.marca(q) for q in qs]
            v, e = len([1 for m in mc if m in vistas]), len([1 for m in mc if m in erros])
            tot, vt, er = tot + len(qs), vt + v, er + e
            linhas += '<tr><td><a href="/estudo/questoes?a=%s">%s</a>%s</td><td>%d</td><td>%d</td><td%s>%d</td></tr>' % (
                _q('concursos/' + c + '.txt'), esc(nome), barra(v, len(qs)), len(qs), v, ' style="color:var(--laranja)"' if e else '', e)
        for a in sorted(os.listdir(concursos.PASTA)) if _existe(concursos.PASTA) else ():      # as que ainda nao tem questao
            if a.endswith('.txt') and not a.startswith('.') and a[:-4] not in [m[0] for m in ms]:
                linhas += '<tr><td><a href="/estudo/questoes?a=%s">%s</a></td><td>0</td><td>0</td><td>0</td></tr>' % (_q('concursos/' + a), esc(_nome_materia(a)))
        corpo = msg_html(msg, True) + numeros(('questões', tot), ('já vistas', vt), ('para rever', er),
                                              ('melhor simulado', '-' if cad.recorde is None else '%d de %d' % (cad.recorde, concursos.SIMULADO)))
        if er:
            corpo += '<p><a href="/estudo/questoes?a=erros">Rever os erros &rarr;</a></p>'
        corpo += '<div class="card"><table style="overflow-wrap:normal"><tr><th>Matéria</th><th>Questões</th><th>Vistas</th><th>Erros</th></tr>%s</table></div>' % (
            linhas or '<tr><td colspan="4" class="k">nenhuma matéria em /sd/concursos</td></tr>')
        corpo += ('<details class="card"><summary>Criar matéria</summary><form method="post" class="row" style="margin-top:10px">'
                  '<input name="nome" placeholder="nome da matéria" maxlength="32" required><button class="p">Criar</button></form>'
                  '<p class="k">Ela só aparece no Mirim depois de ter uma questão.</p></details>'
                  '<p class="k">Base geral de estudo: a lei muda, e vale sempre o edital.</p>')
        return pg('Concursos', corpo, cima=(ESTUDO,))

    # ---- SQL ----
    def le_sql():
        import sql
        try:
            return sql.carrega()
        except (OSError, ValueError):
            return None, []

    @app.route('/estudo/sql')
    def estudo_sql(req):
        import quiz
        _, niveis = le_sql()
        if not niveis:
            return falta('SQL', 'sql')
        feitos = quiz.recordes('sql')
        corpo = no_mirim('<b>Estudo</b> &rarr; <b>SQL</b> &rarr; nível &rarr; exercício. Escreva a consulta: o Mirim roda e confere o resultado.')
        for nv in niveis:
            exs = nv['exercicios']
            f = len([1 for e in exs if e['id'] in feitos])
            corpo += '<h2>%s &middot; %d/%d</h2><div class="card"><p class="k" style="margin-top:0">%s</p>%s<table style="margin-top:10px">' % (
                esc(nv['nivel']), f, len(exs), esc(nv.get('resumo', '')), barra(f, len(exs)))
            for e in exs:
                corpo += '<tr><td style="width:28px">%s</td><td class="k" style="width:44px">%s</td><td><a href="/estudo/sql/ver?id=%s">%s</a></td></tr>' % (
                    marca(e['id'] in feitos), e['id'], e['id'], esc(e['titulo']))
            corpo += '</table></div>'
        return pg('SQL', corpo, cima=(ESTUDO,))

    @app.route('/estudo/sql/ver')
    def estudo_sql_ver(req):
        import quiz
        banco, niveis = le_sql()
        cima = (ESTUDO, ('/estudo/sql', 'SQL'))
        todos = [e for nv in niveis for e in nv['exercicios']]
        e = None
        for x in todos:
            if x['id'] == req.args.get('id', ''):
                e = x
        if e is None:
            return pg('SQL', msg_html('Exercicio nao encontrado.', True), cima=cima), 404
        meu = quiz.recordes('sql').get(e['id'])
        corpo = msg_html('Concluído no Mirim.') if meu else ''
        corpo += '<div class="card">%s</div>' % esc(e['pergunta'])
        if isinstance(meu, str):
            corpo += '<div class="card"><b>Sua consulta</b><pre>%s</pre></div>' % esc(meu)
        corpo += dica_solucao(e)
        for t in e.get('tabelas', ()):
            d = banco.get(t)
            if d:
                corpo += '<h2>%s</h2><div class="card" style="overflow-x:auto"><table><tr>%s</tr>%s</table></div>' % (
                    esc(t), ''.join(['<th>%s</th>' % esc(x) for x in d['cols']]),
                    ''.join(['<tr>%s</tr>' % ''.join(['<td class="k">NULL</td>' if x is None else '<td>%s</td>' % esc(x) for x in l]) for l in d['linhas']]))
        return pg('%s - %s' % (e['id'], e['titulo']), corpo + vizinhos(todos, todos.index(e), '/estudo/sql/ver', '/estudo/sql'), cima=cima)

    # ---- os que so tem recordes ou tabelas ----
    @app.route('/estudo/contas')
    def estudo_contas(req):
        import contas, quiz
        r = quiz.recordes('contas')
        corpo = numeros(*[('recorde ' + n.lower().replace('facil', 'fácil').replace('medio', 'médio').replace('dificil', 'difícil'), r.get(c, '-')) for c, n, _ in contas.NIVEIS])
        corpo += no_mirim('<b>Estudo</b> &rarr; <b>Contas</b>. São %d segundos por rodada, e desistir de uma conta tira %d segundos.' % (contas.TEMPO, contas.MULTA))
        return pg('Contas', corpo, cima=(ESTUDO,))

    @app.route('/estudo/morse')
    def estudo_morse(req):
        import morse, quiz
        r = quiz.recordes('morse')
        n = max(4, min(len(morse.ORDEM), r.get('letras', 4)))
        corpo = numeros(('letras liberadas', '%d de %d' % (n, len(morse.ORDEM))), ('velocidade', morse.RITMOS[max(0, min(len(morse.RITMOS) - 1, r.get('ritmo', 1)))][0].replace('medio', 'médio').replace('rapido', 'rápido')))
        corpo += no_mirim('<b>Estudo</b> &rarr; <b>Morse</b> &rarr; <i>Receber</i>. Com %d certas em %d você libera mais duas letras.' % (morse.PASSA, morse.TOTAL))
        corpo += '<h2>Tabela, na ordem em que as letras são liberadas</h2><div class="grid" style="grid-template-columns:repeat(auto-fill,minmax(104px,1fr))">'
        for i, l in enumerate(morse.ORDEM):
            corpo += '<div class="card" style="margin:0;%s"><b%s>%s</b> &nbsp;%s</div>' % (
                '' if i < n else 'opacity:.55', ' style="color:var(--verde)"' if i < n else '', l, morse.MORSE[l].replace('.', '&middot;').replace('-', '&ndash;'))
        return pg('Morse', corpo + '</div>', cima=(ESTUDO,))

    @app.route('/estudo/circuitos')
    def estudo_circuitos(req):
        return redirect('/estudo/questoes?a=perguntas/circuitos.txt')

    @app.route('/estudo/pentest')
    def estudo_pentest(req):
        import pentest, quiz
        r = quiz.recordes('pentest')
        try:
            with open(storage.MOUNT + '/perguntas/pentest_lab.json') as f:
                total = ' de %d' % len(json.load(f)['missoes'])
        except (OSError, ValueError, KeyError):
            total = ''
        corpo = numeros(('missões do laboratório', '%d%s' % (r.get('lab', 0), total)), ('recorde nas perguntas', r.get('perguntas', '-')), ('recorde nas portas', r.get('portas', '-')))
        corpo += ('<div class="card"><a href="/estudo/questoes?a=perguntas/pentest.txt">Perguntas &rarr;</a><br><a href="/estudo/baralhos?p=pentest">Comandos de rede &rarr;</a></div>'
                  '<h2>Tabela de portas</h2><div class="card"><table><tr><th>Porta</th><th>Serviço</th><th>O que saber</th></tr>')
        for p, s, t in pentest.PORTAS:
            corpo += '<tr><td><b>%d</b></td><td>%s</td><td class="k">%s</td></tr>' % (p, esc(s), esc(t))
        return pg('Pentest', corpo + '</table></div><p class="k">Só para estudo. Teste real só com autorização por escrito.</p>', cima=(ESTUDO,))
