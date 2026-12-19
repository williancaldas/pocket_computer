# acesso.py — quem pode usar o app Web: cada aparelho novo e aprovado na tela do Mirim
#
# Um aparelho sem acesso cai em /entrar. A pagina pede acesso e mostra um codigo; o mesmo codigo aparece na
# tela do Mirim, com o IP de quem pediu. Enter permite, Esc nega (e aquele IP espera 5 minutos). Quem foi
# aprovado recebe um cookie e nao precisa pedir de novo. Na flash fica so o resumo (SHA-256) de cada cookie.
#
# Nao ha senha para adivinhar: a aprovacao exige estar com o Mirim na mao. A conexao e HTTP, sem cifra:
# quem captura o trafego da rede pode copiar o cookie. Use o app Web so em rede sua.
#
#     acesso.registrar(web)        # liga o porteiro e as rotas /entrar (o web.py chama)
#     acesso.pendente()            # o pedido que espera resposta, ou None
#     acesso.pergunta(p)           # desenha o pedido na tela do Mirim
#     acesso.responde(True)        # a resposta do teclado
#     acesso.esquecer()            # tira o acesso de todos os aparelhos

import os, json, time
import hashlib, binascii

ARQ = '/web_aparelhos.json'
COOKIE = 'mirim'
MAX = 8                          # aparelhos lembrados; o mais antigo sai
VALE_MS = 60_000                 # quanto tempo o pedido espera na tela
CASTIGO_MS = 5 * 60_000          # depois de um "nao", aquele IP nao pede de novo
LIVRES = ('/entrar', '/entrar/pedir', '/entrar/estado', '/estilo.css', '/logo.bmp', '/favicon.ico')

pedido = None                    # {'id', 'codigo', 'ip', 'nome', 't', 'estado': espera/sim/nao/venceu, 'token'}
negados = {}                     # ip -> ate quando (ticks_ms)
_aparelhos = None                # [{'h': resumo do cookie, 'nome', 'ip'}]


def _hex(n):
    return binascii.hexlify(os.urandom(n)).decode()


def _resumo(token):
    return binascii.hexlify(hashlib.sha256(token.encode()).digest()).decode()


def aparelhos():
    global _aparelhos
    if _aparelhos is None:
        try:
            with open(ARQ) as f:
                _aparelhos = [a for a in json.load(f) if isinstance(a, dict) and a.get('h')]
        except (OSError, ValueError):
            _aparelhos = []
    return _aparelhos


def _salva():
    with open(ARQ, 'w') as f:
        json.dump(_aparelhos, f)


def permitido(req):
    t = req.cookies.get(COOKIE)
    if not t or len(t) != 32:
        return False
    h = _resumo(t)
    return any([a['h'] == h for a in aparelhos()])


def esquecer():
    global _aparelhos, pedido
    _aparelhos, pedido = [], None
    _salva()


# ---------------- o pedido ----------------
def pendente():
    p = pedido
    if p and p['estado'] == 'espera':
        if time.ticks_diff(time.ticks_ms(), p['t']) <= VALE_MS:
            return p
        p['estado'] = 'venceu'
    return None


def pedir(ip, nome):
    """(pedido, '') ou (None, por que nao)."""
    global pedido
    agora = time.ticks_ms()
    if ip in negados:
        if time.ticks_diff(negados[ip], agora) > 0:
            return None, 'O pedido deste aparelho foi negado. Espere 5 minutos.'
        del negados[ip]
    p = pendente()
    if p and p['ip'] != ip:
        return None, 'Outro aparelho está pedindo acesso. Tente de novo em um minuto.'
    pedido = {'id': _hex(8), 'codigo': '%04d' % (int.from_bytes(os.urandom(2), 'big') % 10000), 'ip': ip, 'nome': nome,
              't': agora, 'estado': 'espera', 'token': None}
    return pedido, ''


def responde(sim):
    """A resposta dada no teclado do Mirim. Devolve False se nao gravou o aparelho na flash."""
    p = pendente()
    if not p:
        return True
    if not sim:
        if len(negados) > 20:
            negados.clear()
        negados[p['ip']] = time.ticks_add(time.ticks_ms(), CASTIGO_MS)
        p['estado'] = 'nao'
        return True
    p['token'] = _hex(16)
    l = aparelhos()
    l.append({'h': _resumo(p['token']), 'nome': p['nome'], 'ip': p['ip']})
    del l[:-MAX]
    p['estado'] = 'sim'
    try:
        _salva()
    except OSError:
        return False                                   # vale ate desligar
    return True


def estado(ident):
    """(estado, token): o token sai uma vez so, para quem fez o pedido."""
    p = pedido
    if not p or p['id'] != ident:
        return 'venceu', None
    pendente()
    if p['estado'] == 'sim':
        t, p['token'] = p['token'], None
        return ('sim', t) if t else ('venceu', None)
    return p['estado'], None


def pergunta(p):
    """O pedido na tela do Mirim. A resposta e dada no teclado: e isso que prova que e o dono."""
    import ui, tema
    ui.screen('Web', 'Enter permite    Esc nega')
    ui.quadro(2, ui.Y0 + 1, ui.W - 4, ui.Y_FIM - ui.Y0 - 2)
    d = ui.lcd()
    d.text(8, 30, 'Um aparelho pede acesso', tema.BRANCO, tema.PAINEL)
    d.text(8, 48, ('%s  %s' % (p['ip'], p['nome']))[:38], tema.TXT, tema.PAINEL)
    d.text(8, 74, 'CODIGO NA PAGINA', tema.DIM, tema.PAINEL)
    d.text(8, 88, p['codigo'], tema.VERDE, tema.PAINEL, 4)
    for i, s in enumerate(('So permita se voce pediu e o codigo', 'for o mesmo. Quem entra pode trocar', 'os arquivos do Mirim.')):
        d.text(8, 136 + i * 12, s, tema.TXT, tema.PAINEL)


class Porteiro:
    """Para o laco de teclado de quem liga o servidor: mostra o pedido e le a resposta.

        porteiro = acesso.Porteiro(redesenha)      # redesenha() refaz a tela do app quando o pedido acaba
        ...no laco:  if porteiro.olha(): continue  # ha um pedido na tela: as teclas sao dele
    """
    def __init__(self, redesenha, log=None):
        self.redesenha, self.log, self.visto, self.desde = redesenha, log, None, 0

    def olha(self):
        import ui
        p = pendente()
        if p is not self.visto:
            self.visto = p
            if p:
                pergunta(p)
                ui.flush_keys()                        # uma tecla que ja estava a caminho nao responde
                self.desde = time.ticks_ms()
            else:
                self.redesenha()
        if not p:
            return False
        if ui.key_available():
            k = ui.getkey()
            if k == 'alarme':
                pergunta(p)
            elif k in ('enter', 'esc') and time.ticks_diff(time.ticks_ms(), self.desde) > 800:
                ok = responde(k == 'enter')
                if self.log:
                    self.log('acesso: %s %s' % (p['ip'], ('permitido' if ok else 'so ate desligar') if k == 'enter' else 'negado'))
        return True


# ---------------- paginas ----------------
PAGINA = ('<div class="card" style="text-align:center;max-width:460px;margin:24px auto"><h2>Acesso ao Mirim</h2><p id="m"></p>'
          '<p id="c" style="font-size:46px;letter-spacing:10px;color:var(--verde);margin:6px 0"></p><p class="k" id="k"></p>'
          '<button class="p" id="b" hidden>Pedir de novo</button></div>')
JS = '''<script>
const m=document.getElementById('m'),c=document.getElementById('c'),k=document.getElementById('k'),b=document.getElementById('b'),D=%s;
async function pede(){b.hidden=true;c.textContent=k.textContent='';m.innerHTML=ESP+'pedindo acesso';
 let r;try{r=await(await fetch('/entrar/pedir',{method:'POST'})).json()}catch(e){r={erro:'O Mirim não respondeu.'}}
 if(r.erro){m.textContent=r.erro;b.hidden=false;return}
 m.textContent='Na tela do Mirim, confira este código e aperte Enter:';c.textContent=r.codigo;k.textContent='O pedido vale por 1 minuto.';
 const t=setInterval(async()=>{let e;try{e=(await(await fetch('/entrar/estado?id='+r.id)).json()).estado}catch(x){return}
  if(e=='espera')return;clearInterval(t);c.textContent=k.textContent='';
  if(e=='sim'){m.textContent='Acesso liberado.';location.replace(D)}
  else{m.textContent=e=='nao'?'O pedido foi negado no Mirim.':'O pedido venceu sem resposta.';b.hidden=false}},1000)}
b.onclick=pede;pede();
</script>'''


def _destino(d):
    """So caminhos deste site."""
    return d if d.startswith('/') and not d.startswith('//') and '\\' not in d and not d.startswith('/entrar') else '/'


def _nome(req):
    ua = req.headers.get('User-Agent', '')
    for chave, nome in (('iPhone', 'iPhone'), ('iPad', 'iPad'), ('Android', 'Android'), ('Macintosh', 'Mac'), ('Windows', 'Windows'),
                        ('Linux', 'Linux'), ('curl', 'curl'), ('Python', 'Python')):
        if chave in ua:
            return nome
    return 'aparelho'


def registrar(web):
    app = web.app

    @app.before_request
    def porteiro(req):
        if req.path in LIVRES or permitido(req):
            return None
        if req.method != 'GET' or '/api/' in req.path or req.path == '/baixar':
            return {'erro': 'sem acesso', 'entrar': '/entrar'}, 401
        return web.redirect('/entrar?d=' + ''.join([ch if ch.isalpha() or ch.isdigit() or ch in '/-_.' else '' for ch in req.path]))

    @app.route('/entrar')
    def entrar(req):
        d = _destino(req.args.get('d', '/'))
        if permitido(req):
            return web.redirect(d)
        return web.pagina('Entrar', PAGINA, '', JS % json.dumps(d))

    @app.route('/entrar/pedir', methods=['POST'])
    def entrar_pedir(req):
        ip = req.client_addr[0]
        p, porque = pedir(ip if isinstance(ip, str) else '?', _nome(req))
        if p is None:
            return {'erro': porque}
        web.log('acesso: pedido de ' + p['ip'])
        return {'id': p['id'], 'codigo': p['codigo']}

    @app.route('/entrar/estado')
    def entrar_estado(req):
        e, token = estado(req.args.get('id', ''))
        if token is None:
            return {'estado': e}
        return {'estado': e}, 200, {'Set-Cookie': '%s=%s; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict' % (COOKIE, token)}
