# web.py — app "Web" do Mirim: servidor HTTP (Microdot, estilo Flask) com interface para celular/PC
#
# Paginas:  /            inicio, com a logo e os cartoes dos apps
#           /arquivos    navegador de pastas (flash e cartao SD): criar pasta, enviar arquivos
#                        (arrastar e soltar), baixar, renomear, apagar, editar
#           /editar      editor de texto (.py .txt .json .nfc .csv .md)
#           /tarefas     calendario do mes + lista de tarefas, agendar/concluir/apagar
#           /estudo      exercicios de Python por nivel: enunciado, exemplos, dica, solucao e
#                        a resposta digitada no Mirim (os dados ficam em /sd/estudo)
#           /tela        escrever na tela do Mirim e limpar
#           /config      rede Wi-Fi, cidade do app Tempo, LED, reiniciar
#           /info        dados da placa, bateria, cartao
#           /api/...     JSON (info, tarefas, upload, listar)
#           extras       todo web_*.py da flash e carregado e ganha a chance de criar abas (registrar(web))
#
# Wi-Fi: ssid/senha em /sd/wifi.json (ou /wifi.json). Ao abrir o app da para escolher entre
#        conectar na rede salva ou o modo offline, em que o Mirim cria a rede propria "Mirim"
#        (IP 192.168.4.1). Se a rede salva nao conectar, tambem cai na rede propria.
# Esc na tela do Mirim desliga o servidor. Precisa de microdot.py na placa.

import os, gc, time, json
import network, asyncio
import ui, storage
import term as T
from microdot import Microdot, Response, Request
redirect = Response.redirect
Request.max_content_length = 1024 * 1024     # arquivos grandes no editor/upload (padrao: 16 KB)
Request.max_body_length = 1024 * 1024
Request.max_readline = 16 * 1024

AP_NOME, AP_SENHA = 'Mirim', 'mirim1234'
PORTA = 80
LED = 21
EDITAVEIS = ('.py', '.txt', '.json', '.nfc', '.csv', '.md', '.html', '.log')
_LOG = []
app = Microdot()
Response.default_content_type = 'text/html; charset=utf-8'


# ---------------- tela do Mirim ----------------
MAX_LOG = 60
monitor = None                               # painel ao vivo (monitor.py) enquanto o servidor esta no ar


def log(msg):
    """Guarda a mensagem no registro e mostra na tela."""
    _LOG.append(msg)
    if len(_LOG) > MAX_LOG:
        del _LOG[0]
    if ui.lcd().anima:                       # ainda conectando: a tela e a de espera
        ui.lcd().anima(msg)
    elif monitor:
        monitor.registro()


# ---------------- wifi ----------------
def ler_config():
    for p in (storage.MOUNT + '/wifi.json', '/wifi.json'):
        try:
            with open(p) as f:
                c = json.load(f)
            if c.get('ssid'):
                return c
        except (OSError, ValueError):
            pass
    return None


def salvar_config(ssid, senha):
    c = {'ssid': ssid, 'senha': senha}
    p = (storage.MOUNT if storage.mounted() else '') + '/wifi.json'
    with open(p, 'w') as f:
        json.dump(c, f)
    return c


def editar_wifi(atual=None):
    ssid = ui.prompt('Wi-Fi', 'Nome da rede (ssid):', (atual or {}).get('ssid', ''))
    if not ssid:
        return None
    senha = ui.prompt('Wi-Fi', 'Senha:', (atual or {}).get('senha', ''))
    if senha is None:
        return None
    try:
        return salvar_config(ssid, senha)
    except OSError as e:
        ui.message('Wi-Fi', ['Nao consegui salvar wifi.json:', str(e)])
        return {'ssid': ssid, 'senha': senha}


def config_wifi():
    return ler_config() or editar_wifi()


def diagnostico_wifi(sta, ssid):
    """Motivo da falha (status do ESP32) e se a rede aparece no scan, com canal e sinal."""
    linhas = []
    motivos = {}
    for nome, txt in (('STAT_WRONG_PASSWORD', 'senha errada'), ('STAT_NO_AP_FOUND', 'rede nao encontrada'),
                      ('STAT_ASSOC_FAIL', 'roteador recusou'), ('STAT_HANDSHAKE_TIMEOUT', 'sem resposta (senha?)'),
                      ('STAT_BEACON_TIMEOUT', 'sinal perdido'), ('STAT_CONNECTING', 'ainda conectando'),
                      ('STAT_IDLE', 'parado')):
        v = getattr(network, nome, None)
        if v is not None:
            motivos[v] = txt
    try:
        st = sta.status()
        linhas.append('Motivo: %s (%s)' % (motivos.get(st, '?'), st))
    except Exception:
        pass
    try:
        achou = [r for r in sta.scan() if r[0].decode('utf-8', 'replace') == ssid]
        if achou:
            r = max(achou, key=lambda x: x[3])
            linhas.append('Rede vista: canal %d, sinal %d dBm' % (r[2], r[3]))
        else:
            linhas.append('Rede "%s" nao aparece no scan' % ssid[:14])
    except Exception as e:
        linhas.append('Scan falhou: %s' % str(e)[:20])
    return linhas


def conectar(cfg, offline=False):
    """Tenta a rede do wifi.json; se falhar (ou offline=True), sobe o ponto de acesso. Devolve (ip, modo)."""
    sta = network.WLAN(network.STA_IF)
    if cfg and not offline:
        sta.active(True)
        try:
            sta.config(pm=network.WLAN.PM_NONE)      # sem economia de energia: respostas rapidas
        except Exception:
            pass
        if not sta.isconnected():
            log('Conectando em ' + cfg['ssid'] + '...')
            import relogio
            erro = relogio.conectar_sta(sta, cfg['ssid'], cfg.get('senha', ''))
            if erro:
                log('Erro no Wi-Fi: ' + erro[:24])
            for i in range(0 if erro else 40):
                if sta.isconnected():
                    break
                time.sleep_ms(500)
                if ui.key_available() and ui.getkey() == 'esc':
                    break
        if sta.isconnected():
            network.WLAN(network.AP_IF).active(False)   # sai do modo offline, se estava nele
            import relogio
            if relogio.ntp():                  # tambem atualiza o RTC PCF8563
                log('Relogio acertado (NTP).')
            return sta.ifconfig()[0], 'rede ' + cfg['ssid']
        for ln in diagnostico_wifi(sta, cfg['ssid']):
            log(ln)
        log('Nao conectou; criando rede propria.')
    elif offline:
        log('Modo offline: criando rede propria.')
    sta.active(False)
    ap = network.WLAN(network.AP_IF)
    ap.active(True)
    try:
        ap.config(essid=AP_NOME, password=AP_SENHA, authmode=3)
    except Exception:
        ap.config(essid=AP_NOME)
    try:
        ap.config(pm=network.WLAN.PM_NONE)
    except Exception:
        pass
    for _ in range(20):
        if ap.active():
            break
        time.sleep_ms(100)
    return ap.ifconfig()[0], 'rede propria %s / %s' % (AP_NOME, AP_SENHA)


# ---------------- layout ----------------
def _cores():
    """As cores do tema.py (RGB565) em #rrggbb: {'verde': '#52f3ad', ...}. A pagina muda junto com as telas."""
    import tema
    out = {}
    for n in ('FUNDO', 'PAINEL', 'GRADE', 'SEL', 'LINHA', 'BRANCO', 'TXT', 'DIM', 'CINZA', 'VERDE', 'VERDE_ESC', 'LARANJA',
              'AMARELO', 'VERMELHO', 'AZUL', 'ROXO'):
        c = getattr(tema, n)
        r, g, b = c >> 11, (c >> 5) & 63, c & 31
        out[n.lower()] = '#%02x%02x%02x' % (r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2)
    return out


COR = _cores()                 # no CSS: var(--verde); no JavaScript (canvas): COR.verde
CSS = ':root{--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;' + ''.join(['--%s:%s;' % x for x in COR.items()]) + """color-scheme:dark}
*{box-sizing:border-box}body{margin:0;background:var(--fundo);color:var(--txt);font:14px/1.55 var(--mono);min-height:100vh;display:flex;flex-direction:column}
a{color:var(--verde);text-decoration:none}a:hover{text-decoration:underline}:focus-visible{outline:1px solid var(--verde);outline-offset:1px}
header{background:var(--fundo);border-bottom:1px solid var(--linha);position:sticky;top:0;z-index:9}
.topo{display:flex;align-items:center;gap:10px;max-width:1000px;margin:0 auto;padding:10px 16px 6px}.topo img{height:26px;image-rendering:pixelated}
.topo a{color:var(--dim);letter-spacing:2px;white-space:nowrap}.topo a:hover{text-decoration:none;color:var(--verde)}
h1{flex:1;min-width:0;font-size:15px;font-weight:600;margin:0;color:var(--branco);letter-spacing:2px;text-transform:uppercase;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.bat{color:var(--verde);white-space:nowrap}.bat i{display:inline-block;width:22px;height:11px;border:1px solid;padding:1px;margin-left:6px;vertical-align:-1px}.bat b{display:block;height:100%;background:currentColor}
nav{display:flex;max-width:1000px;margin:0 auto;padding:0 12px;overflow-x:auto;scrollbar-width:none}nav::-webkit-scrollbar{display:none}
nav a{padding:6px 10px;color:var(--dim);white-space:nowrap;border-bottom:2px solid transparent}nav a:hover{color:var(--branco);text-decoration:none}
nav a.on{color:var(--verde);background:var(--sel);border-color:var(--verde)}
main{width:100%;max-width:1000px;margin:0 auto;padding:16px;flex:1}
footer{border-top:1px solid var(--linha);color:var(--dim);font-size:12px}footer div{max-width:1000px;margin:0 auto;padding:8px 16px;display:flex;gap:12px;justify-content:space-between;flex-wrap:wrap}
h2{font-size:12px;font-weight:500;color:var(--dim);margin:20px 0 8px;text-transform:uppercase;letter-spacing:2px}.card>h2:first-child{margin-top:0}
.card{background:var(--painel);border:1px solid var(--linha);padding:14px;margin-bottom:12px;overflow-wrap:anywhere}b{color:var(--branco);font-weight:600}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin-bottom:12px}
.tile{display:block;background:var(--painel) radial-gradient(var(--grade) 1px,transparent 1px) 0 0/14px 14px;border:1px solid var(--linha);padding:18px 10px 14px;color:var(--branco);text-align:center}
.tile:hover{border-color:var(--verde);background:var(--sel);text-decoration:none}.tile .i{display:block;height:48px;margin-bottom:10px;font-size:34px;line-height:48px;color:var(--verde)}.tile .i img{width:48px;height:48px}.tile small{color:var(--dim);font-size:12px}
input,select,textarea,button{font:inherit;color:var(--branco);background:var(--painel);border:1px solid var(--linha);border-radius:0;padding:8px 10px;max-width:100%}::placeholder{color:var(--cinza)}
input:focus,select:focus,textarea:focus{outline:none;border-color:var(--verde)}input[type=checkbox],input[type=range]{accent-color:var(--verde)}
button{cursor:pointer;color:var(--txt)}button:hover{border-color:var(--verde);background:var(--sel)}input::file-selector-button{font:inherit;font-size:12px;color:var(--txt);background:var(--sel);border:1px solid var(--linha);padding:4px 8px;margin-right:10px;cursor:pointer}button:disabled{opacity:.5;cursor:default}
button.p{background:var(--verde);color:var(--fundo);border-color:var(--verde);font-weight:600}button.p:hover{background:var(--branco);border-color:var(--branco)}
button.d{color:var(--vermelho)}button.d:hover{border-color:var(--vermelho);background:var(--painel)}button.s{padding:4px 8px;font-size:12px}
textarea{width:100%;min-height:62vh;font:14px/1.5 var(--mono);white-space:pre;tab-size:4}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.row>*{margin:0}
table{width:100%;border-collapse:collapse}td,th{padding:8px 6px;border-bottom:1px solid var(--linha);text-align:left;vertical-align:middle}th{color:var(--dim);font-weight:500;font-size:12px}tr:last-child td{border-bottom:0}
.crumb{margin:0 0 12px}.crumb a{color:var(--dim)}.drop{border:1px dashed var(--cinza);padding:18px;text-align:center;color:var(--dim);background:var(--painel) radial-gradient(var(--grade) 1px,transparent 1px) 0 0/14px 14px}.drop.over{border-color:var(--verde);color:var(--verde)}
.msg{padding:10px 12px;background:var(--sel);border-left:3px solid var(--verde);color:var(--branco);margin-bottom:12px}.msg.e{background:var(--painel);border-color:var(--vermelho);color:var(--vermelho)}
.cal{display:grid;grid-template-columns:repeat(7,1fr);gap:3px;margin-top:10px}.cal>div{background:var(--fundo);border:1px solid var(--grade);min-height:52px;padding:4px;font-size:13px;position:relative}
.cal>.h,.cal>.n{background:none;border:0;color:var(--dim)}.cal>.h{min-height:0;text-align:center}.cal>.sel{background:var(--sel);color:var(--branco)}.cal>.hoje{border-color:var(--verde);color:var(--verde)}.cal .d{position:absolute;bottom:6px;left:5px;display:flex;gap:4px}
.dot{width:7px;height:7px;transform:rotate(45deg)}.dot.pend{background:var(--azul)}.dot.feita{background:var(--verde)}.dot.atr{background:var(--laranja)}
li.t{display:flex;gap:10px;align-items:center;padding:8px 0;border-bottom:1px solid var(--linha)}li.t .hora{color:var(--azul);font-weight:600;min-width:50px}
li.t.feita .hora{color:var(--verde)}li.t.atr .hora{color:var(--laranja)}li.t.feita span.tt{text-decoration:line-through;color:var(--dim)}ul{list-style:none;padding:0;margin:0}
pre{background:var(--fundo);border:1px solid var(--linha);padding:10px;overflow-x:auto;font:13px/1.5 var(--mono)}code{font-family:var(--mono)}summary{cursor:pointer;color:var(--branco)}
.k{color:var(--dim)}.v{color:var(--branco)}.ok{color:var(--verde)}.bar{height:8px;background:var(--grade)}.bar i{display:block;height:100%;background:var(--verde)}
.esp{display:inline-flex;gap:7px;margin-right:10px;vertical-align:1px}.esp i{width:8px;height:8px;background:var(--grade);transform:rotate(45deg);animation:esp 1s infinite}.esp i:nth-child(2){animation-delay:.15s}.esp i:nth-child(3){animation-delay:.3s}
@keyframes esp{0%,60%,to{background:var(--grade)}20%{background:var(--verde)}40%{background:var(--verde_esc)}}
@media(max-width:600px){.topo{padding:8px 10px 4px}nav{padding:0 4px}main{padding:10px}.card{padding:10px}.grid{grid-template-columns:repeat(2,1fr)}input,select,textarea{font-size:16px}footer div{padding:8px 10px}.arqs td:nth-child(2){white-space:nowrap}.arqs td.row{flex-wrap:nowrap}.arqs tr{display:flex;flex-wrap:wrap;justify-content:space-between;border-bottom:1px solid var(--linha)}.arqs td{border:0}.arqs td.row{width:100%;padding-top:0}.arqs th{display:none}}
"""
CSS_VER = '5'
TILES_EXTRA = []      # cartoes da pagina inicial acrescentados pelos web_*.py: (href, icone do icons.py, nome, legenda)
NAV = (('/', 'Inicio'), ('/arquivos', 'Arquivos'), ('/tarefas', 'Tarefas'), ('/estudo', 'Estudo'), ('/tela', 'Tela'), ('/config', 'Config'), ('/info', 'Info'))


def esc(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def _bateria():
    try:
        import bateria
        p = bateria.pct()
    except Exception:
        p = None
    if p is None:
        return ''
    return '<span class="bat"%s>%d%%<i><b style="width:%d%%"></b></i></span>' % (
        ' style="color:var(--vermelho)"' if p < 15 else '', p, p)


def pagina(titulo, corpo, ativo='/', script=''):
    nav = ''.join('<a href="%s"%s>%s</a>' % (h, ' class="on"' if h == ativo else '', n) for h, n in NAV)
    return ('<!doctype html><html lang="pt-br"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Mirim - %s</title><link rel="stylesheet" href="/estilo.css?v=%s"><link rel="icon" href="/logo.bmp"><script>const COR=%s,ESP=\'<span class="esp"><i></i><i></i><i></i></span>\'</script></head>'
            '<body><header><div class="topo"><a href="/">MIRIM /</a><h1>%s</h1>%s</div><nav>%s</nav></header>'
            '<main>%s</main><footer><div><span>Mirim pocket computer</span><span>%s</span></div></footer>'
            "<script>{const a=document.querySelector('nav .on');if(a)a.parentNode.scrollLeft=a.offsetLeft-60}</script>%s</body></html>"
            % (esc(titulo), CSS_VER, json.dumps(COR), esc(titulo), _bateria(), nav, corpo, esc(modo_rede[0]), script))


def icone_svg(nome):
    """Icone de icons.py (24x24, 1 bit) em SVG, na cor do tema: um retangulo por trecho aceso de cada linha."""
    import icons
    d = icons.ICONES.get(nome)
    if d is None:
        return None
    out = []
    for y in range(24):
        v = int.from_bytes(d[y * 3:y * 3 + 3], 'big')
        x = 0
        while x < 24:
            x0 = x
            while x < 24 and v & (0x800000 >> x):
                x += 1
            if x > x0:
                out.append('M%d %dh%dv1h-%dz' % (x0, y, x - x0, x - x0))
            x += 1
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" shape-rendering="crispEdges"><path fill="%s" d="%s"/></svg>'
            % (COR['verde'], ''.join(out)))


def msg_html(m, erro=False):
    return '<div class="msg%s">%s</div>' % (' e' if erro else '', esc(m)) if m else ''


_logo_bmp = None


def _bgr(c):
    return bytes([int(c[5:7], 16), int(c[3:5], 16), int(c[1:3], 16), 0])


def logo_bmp():
    """Converte logo.DATA (1 bpp, MONO_HLSB) num BMP de 1 bit, uma vez."""
    global _logo_bmp
    if _logo_bmp is None:
        import logo
        w, h = logo.W, logo.H
        bpr = (w + 7) // 8
        stride = (bpr + 3) // 4 * 4
        pix = bytearray()
        for y in range(h - 1, -1, -1):                          # BMP e de baixo para cima
            linha = logo.DATA[y * bpr:(y + 1) * bpr]
            pix += linha + b'\x00' * (stride - bpr)
        off = 14 + 40 + 8
        tam = off + len(pix)
        cab = (b'BM' + tam.to_bytes(4, 'little') + b'\x00\x00\x00\x00' + off.to_bytes(4, 'little') +
               (40).to_bytes(4, 'little') + w.to_bytes(4, 'little') + h.to_bytes(4, 'little') +
               (1).to_bytes(2, 'little') + (1).to_bytes(2, 'little') + b'\x00' * 4 + len(pix).to_bytes(4, 'little') +
               b'\x00' * 16 + _bgr(COR['fundo']) + _bgr(COR['verde']))
        _logo_bmp = bytes(cab + pix)
    return _logo_bmp


# ---------------- arquivos ----------------
def norm(p):
    """Caminho absoluto, sem '..' nem barra dupla."""
    partes = [x for x in (p or '/').split('/') if x and x != '.']
    if '..' in partes:
        raise ValueError('caminho invalido')
    return '/' + '/'.join(partes)


def e_pasta(p):
    try:
        return os.stat(p)[0] & 0x4000 != 0
    except OSError:
        return False


def listar(p):
    pastas, arqs = [], []
    for ent in os.ilistdir(p):
        nome = ent[0]
        if isinstance(nome, bytes):
            nome = nome.decode('utf-8', 'replace')
        if ent[1] & 0x4000:
            pastas.append(nome)
        else:
            try:
                tam = ent[3] if len(ent) > 3 else os.stat(p.rstrip('/') + '/' + nome)[6]
            except OSError:
                tam = 0
            arqs.append((nome, tam))
    return sorted(pastas), sorted(arqs)


def tamanho(n):
    return '%d B' % n if n < 1024 else ('%.1f KB' % (n / 1024) if n < 1048576 else '%.1f MB' % (n / 1048576))


def crumb(p):
    partes = [x for x in p.split('/') if x]
    html = '<a href="/arquivos?p=/">/</a>'
    acum = ''
    for i, x in enumerate(partes):
        acum += '/' + x
        html += ' / ' + ('<b>%s</b>' % esc(x) if i == len(partes) - 1 else '<a href="/arquivos?p=%s">%s</a>' % (acum, esc(x)))
    return '<div class="crumb">%s</div>' % html


JS_UPLOAD = '''<script>
const z=document.getElementById('drop'),inp=document.getElementById('arq'),st=document.getElementById('st');
function envia(files){let n=0;const tot=files.length;st.innerHTML=ESP+'enviando 0/'+tot;
 (async()=>{for(const f of files){const r=await fetch('/api/upload?p='+encodeURIComponent(P)+'&name='+encodeURIComponent(f.name),{method:'PUT',body:f});
   n++;st.innerHTML=n<tot?ESP:'';st.append((r.ok?'enviado ':'ERRO em ')+f.name+' ('+n+'/'+tot+')');if(!r.ok){st.append(': '+await r.text());await new Promise(r=>setTimeout(r,1500));}}
  location.reload();})();}
z.ondragover=e=>{e.preventDefault();z.classList.add('over')};z.ondragleave=()=>z.classList.remove('over');
z.ondrop=e=>{e.preventDefault();z.classList.remove('over');envia(e.dataTransfer.files)};inp.onchange=()=>envia(inp.files);
</script>'''


def registrar_rotas():
    @app.route('/logo.bmp')
    @app.route('/favicon.ico')
    def logo_rota(req):
        return Response(body=logo_bmp(), headers={'Content-Type': 'image/bmp', 'Cache-Control': 'max-age=86400'})

    @app.route('/estilo.css')
    def estilo(req):
        return Response(body=CSS, headers={'Content-Type': 'text/css', 'Cache-Control': 'max-age=86400'})

    @app.route('/icone/<nome>')
    def icone(req, nome):
        svg = icone_svg(nome)
        if svg is None:
            return 'sem icone', 404
        return Response(body=svg, headers={'Content-Type': 'image/svg+xml', 'Cache-Control': 'max-age=86400'})

    # ---- inicio ----
    @app.route('/')
    def inicio(req):
        import icons
        try:
            import tarefas
            hoje = tarefas.do_dia()
            pend = [t for t in hoje if not t['feita']]
            res = '%d tarefa(s) hoje, %d pendente(s)' % (len(hoje), len(pend))
        except Exception:
            res = ''
        sd = ('%d MB, %s livres' % (storage.size_mb(), tamanho(storage.free_kb() * 1024))) if storage.mounted() else 'nao montado'
        tiles = (('/arquivos', 'arquivos', 'Arquivos', 'flash e cartao SD'), ('/tarefas', 'tarefas', 'Tarefas', res or 'agenda e alarmes'),
                 ('/estudo', 'estudo', 'Estudo', 'exercicios de Python')) + tuple(TILES_EXTRA) + (
                 ('/tela', 'terminal', 'Tela', 'escrever no display'), ('/config', 'config', 'Config', 'Wi-Fi, cidade, LED'),
                 ('/info', 'info', 'Info', 'RAM %dK, SD %s' % (gc.mem_free() // 1024, sd.split(',')[0])))
        corpo = '<div class="grid">' + ''.join('<a class="tile" href="%s"><span class="i">%s</span>%s<br><small>%s</small></a>' % (
            t[0], '<img src="/icone/%s?v=%s" alt="">' % (t[1], CSS_VER) if t[1] in icons.ICONES else t[1], t[2], t[3]) for t in tiles) + '</div>'
        return pagina('Inicio', corpo, '/')

    # ---- arquivos ----
    @app.route('/arquivos', methods=['GET', 'POST'])
    def arquivos(req):
        msg, erro = '', False
        try:
            p = norm(req.args.get('p', '/'))
        except ValueError:
            return redirect('/arquivos?p=/')
        if req.method == 'POST':
            form = req.form or {}
            acao = form.get('acao', '')
            try:
                if acao == 'pasta':
                    nome = form.get('nome', '').strip().replace('/', '')
                    os.mkdir(p.rstrip('/') + '/' + nome)
                    msg = 'Pasta criada: ' + nome
                elif acao == 'arquivo':
                    nome = form.get('nome', '').strip().replace('/', '')
                    cam = p.rstrip('/') + '/' + nome
                    try:
                        os.stat(cam)
                        msg, erro = 'Ja existe: ' + nome, True
                    except OSError:
                        with open(cam, 'w') as f:
                            f.write('')
                        return redirect('/editar?f=' + cam)
                elif acao == 'apagar':
                    alvo = norm(form.get('alvo', ''))
                    if e_pasta(alvo):
                        os.rmdir(alvo)
                    else:
                        os.remove(alvo)
                    msg = 'Apagado: ' + alvo.rsplit('/', 1)[-1]
                elif acao == 'renomear':
                    alvo = norm(form.get('alvo', ''))
                    novo = form.get('novo', '').strip().replace('/', '')
                    os.rename(alvo, alvo.rsplit('/', 1)[0] + '/' + novo)
                    msg = 'Renomeado para ' + novo
                log(msg[:36])
            except (OSError, ValueError) as e:
                msg, erro = 'Erro: %s' % e, True
        if not e_pasta(p):
            return pagina('Arquivos', msg_html('Pasta nao encontrada: ' + p, True), '/arquivos')
        pastas, arqs = listar(p)
        linhas = []
        if p != '/':
            linhas.append('<tr><td colspan="3"><a href="/arquivos?p=%s">.. pasta acima</a></td></tr>' % (p.rsplit('/', 1)[0] or '/'))
        for d in pastas:
            cam = p.rstrip('/') + '/' + d
            if cam in ('/sd',) and not storage.mounted():
                continue
            linhas.append('<tr><td><span class="ok">&#9670;</span> <a href="/arquivos?p=%s"><b>%s/</b></a></td><td></td><td class="row">%s</td></tr>'
                          % (cam, esc(d), botoes(cam, True)))
        for n, tam in arqs:
            cam = p.rstrip('/') + '/' + n
            link = ('<a href="/editar?f=%s">%s</a>' % (cam, esc(n))) if n.lower().endswith(EDITAVEIS) else esc(n)
            linhas.append('<tr><td><span class="k">&#9671;</span> %s</td><td class="k">%s</td><td class="row">%s</td></tr>' % (link, tamanho(tam), botoes(cam, False)))
        corpo = msg_html(msg, erro) + crumb(p)
        corpo += ('<div class="card"><div class="row"><form method="post" class="row"><input type="hidden" name="acao" value="pasta">'
                  '<input name="nome" placeholder="nova pasta" required><button class="p">Criar pasta</button></form>'
                  '<form method="post" class="row"><input type="hidden" name="acao" value="arquivo">'
                  '<input name="nome" placeholder="novo.py" required><button>Novo arquivo</button></form></div></div>')
        corpo += ('<div class="drop" id="drop">Arraste arquivos aqui para enviar para <b>%s</b><br><small>ou</small> '
                  '<input type="file" id="arq" multiple><div id="st"></div></div>' % esc(p))
        corpo += '<div class="card" style="margin-top:12px"><table class="arqs"><tr><th>Nome</th><th>Tamanho</th><th></th></tr>%s</table></div>' % ''.join(linhas)
        return pagina('Arquivos', corpo, '/arquivos', '<script>const P=%s;</script>' % json.dumps(p) + JS_UPLOAD)

    def botoes(cam, pasta):
        b = ''
        if not pasta:
            b += '<a class="s" href="/baixar?f=%s">&#8595; baixar</a> ' % cam
        b += ('<form method="post" class="row" onsubmit="const n=prompt(\'Novo nome:\',%s);if(!n)return false;this.novo.value=n">'
              '<input type="hidden" name="acao" value="renomear"><input type="hidden" name="alvo" value="%s"><input type="hidden" name="novo">'
              '<button class="s">renomear</button></form>' % (json.dumps(cam.rsplit('/', 1)[-1]), esc(cam)))
        b += ('<form method="post" onsubmit="return confirm(\'Apagar %s?\')"><input type="hidden" name="acao" value="apagar">'
              '<input type="hidden" name="alvo" value="%s"><button class="s d">apagar</button></form>' % (esc(cam.rsplit('/', 1)[-1]), esc(cam)))
        return b

    @app.route('/baixar')
    def baixar(req):
        try:
            f = norm(req.args.get('f', ''))
            with open(f, 'rb') as fh:
                dados = fh.read()
        except (OSError, ValueError):
            return pagina('Erro', msg_html('Arquivo nao encontrado.', True)), 404
        return Response(body=dados, headers={'Content-Type': 'application/octet-stream',
                                             'Content-Disposition': 'attachment; filename="%s"' % f.rsplit('/', 1)[-1]})

    @app.route('/api/upload', methods=['PUT', 'POST'])
    def upload(req):
        try:
            p = norm(req.args.get('p', '/'))
            nome = req.args.get('name', '').replace('/', '').strip()
            if not nome or not e_pasta(p):
                return 'pasta ou nome invalido', 400
            dados = req.body
            if dados is None:
                return 'arquivo grande demais (limite %d KB)' % (Request.max_body_length // 1024), 413
            with open(p.rstrip('/') + '/' + nome, 'wb') as f:
                f.write(dados)
            log('upload %s (%d B)' % (nome[:20], len(dados)))
            return {'ok': True, 'nome': nome, 'bytes': len(dados)}
        except (OSError, ValueError) as e:
            return 'erro: %s' % e, 500

    @app.route('/api/listar')
    def api_listar(req):
        try:
            p = norm(req.args.get('p', '/'))
            pastas, arqs = listar(p)
            return {'pasta': p, 'pastas': pastas, 'arquivos': [{'nome': n, 'bytes': t} for n, t in arqs]}
        except (OSError, ValueError) as e:
            return {'erro': str(e)}, 400

    # ---- editor ----
    @app.route('/editar')
    def editar(req):
        try:
            f = norm(req.args.get('f', ''))
            with open(f) as fh:
                txt = fh.read()
        except (OSError, ValueError):
            return pagina('Erro', msg_html('Arquivo nao encontrado: ' + req.args.get('f', ''), True), '/arquivos'), 404
        pasta = f.rsplit('/', 1)[0] or '/'
        corpo = ('<form method="post" action="/salvar"><input type="hidden" name="f" value="%s">'
                 '<div class="row" style="margin-bottom:8px"><span class="k">%s</span><span style="flex:1"></span>'
                 '<a href="/arquivos?p=%s">voltar</a><button class="p">Salvar (Ctrl+S)</button></div>'
                 '<textarea name="t" id="t" spellcheck="false">%s</textarea></form>' % (esc(f), esc(f), pasta, esc(txt)))
        js = ('<script>const t=document.getElementById("t");t.onkeydown=e=>{if(e.key=="Tab"){e.preventDefault();const s=t.selectionStart;'
              't.setRangeText("    ",s,t.selectionEnd,"end")}if((e.ctrlKey||e.metaKey)&&e.key=="s"){e.preventDefault();t.form.submit()}};</script>')
        return pagina(f.rsplit('/', 1)[-1], corpo, '/arquivos', js)

    @app.route('/salvar', methods=['POST'])
    def salvar(req):
        form = req.form
        if not form:
            return pagina('Erro', msg_html('Formulario vazio ou grande demais (limite %d KB).' % (Request.max_content_length // 1024), True)), 413
        f = form.get('f', '')
        t = form.get('t', '').replace('\r\n', '\n')
        try:
            with open(f, 'w') as fh:
                fh.write(t)
        except (OSError, MemoryError) as e:
            return pagina('Erro', msg_html('Nao salvou: %s' % e, True)), 500
        log('salvo %s (%d B)' % (f.rsplit('/', 1)[-1][:20], len(t)))
        t = None
        gc.collect()
        return redirect('/editar?f=' + f)

    # ---- tarefas ----
    @app.route('/tarefas', methods=['GET', 'POST'])
    def tarefas_pg(req):
        import tarefas
        msg, erro = '', False
        if req.method == 'POST':
            form = req.form or {}
            acao = form.get('acao', 'nova')
            try:
                if acao == 'nova':
                    d, h = tarefas.validar(form.get('data', ''), form.get('hora', ''))
                    if not form.get('titulo', '').strip() or not d:
                        msg, erro = 'Preencha descricao, data e hora.', True
                    else:
                        tarefas.adicionar(form['titulo'], d, h)
                        msg = 'Agendada: ' + form['titulo'][:30]
                        log('tarefa: ' + form['titulo'][:24])
                elif acao == 'feita':
                    tarefas.marcar(int(form['id']), True)
                elif acao == 'pendente':
                    tarefas.marcar(int(form['id']), False)
                elif acao == 'apagar':
                    tarefas.apagar(int(form['id']))
            except (ValueError, KeyError) as e:
                msg, erro = 'Erro: %s' % e, True
        a = tarefas.agora()
        hoje = tarefas.hoje_str()
        if not tarefas.relogio_ok():
            msg, erro = 'Relogio do Mirim nao acertado (sem NTP): os alarmes so disparam depois de conectar na internet.', True
        corpo = msg_html(msg, erro)
        corpo += ('<div class="card"><form method="post" class="row"><input type="hidden" name="acao" value="nova">'
                  '<input name="titulo" placeholder="nova tarefa" maxlength="40" required style="flex:1;min-width:160px">'
                  '<input name="data" type="date" value="%s" required><input name="hora" type="time" value="%02d:00" required>'
                  '<button class="p">Agendar</button></form><small class="k">Agora no Mirim: %02d/%02d/%04d %02d:%02d</small></div>'
                  % (hoje, (a[3] + 1) % 24, a[2], a[1], a[0], a[3], a[4]))
        corpo += '<div class="card"><div class="row"><button class="s" id="ant">&#9664;</button><b id="mes" style="flex:1;text-align:center"></b><button class="s" id="prox">&#9654;</button></div><div class="cal" id="cal"></div></div>'
        corpo += '<h2 id="tit">Hoje</h2><ul id="lista"></ul>'
        js = '''<script>
const T=%s,HOJE=%s,AG=%s;let ano=+HOJE.slice(0,4),mes=+HOJE.slice(5,7),sel=HOJE;
const M=['Janeiro','Fevereiro','Marco','Abril','Maio','Junho','Julho','Agosto','Setembro','Outubro','Novembro','Dezembro'];
function cls(t){return t.feita?'feita':((t.data+' '+t.hora)<AG?'atr':'pend')}
function cal(){const g=document.getElementById('cal');g.innerHTML='';document.getElementById('mes').textContent=M[mes-1]+' '+ano;
 for(const d of ['S','T','Q','Q','S','S','D'])g.insertAdjacentHTML('beforeend','<div class="h">'+d+'</div>');
 const p=(new Date(ano,mes-1,1).getDay()+6)%%7,n=new Date(ano,mes,0).getDate();for(let i=0;i<p;i++)g.insertAdjacentHTML('beforeend','<div class="n"></div>');
 for(let d=1;d<=n;d++){const ds=ano+'-'+String(mes).padStart(2,'0')+'-'+String(d).padStart(2,'0'),ts=T.filter(t=>t.data==ds);
  g.insertAdjacentHTML('beforeend','<div class="'+(ds==HOJE?'hoje':'')+(ds==sel?' sel':'')+'" data-d="'+ds+'" style="cursor:pointer">'+d+'<div class="d">'+ts.slice(0,5).map(t=>'<i class="dot '+cls(t)+'"></i>').join('')+'</div></div>')}
 g.querySelectorAll('[data-d]').forEach(e=>e.onclick=()=>{sel=e.dataset.d;cal();lista()})}
function lista(){const l=document.getElementById('lista');const ts=T.filter(t=>t.data==sel).sort((a,b)=>a.hora<b.hora?-1:1);
 document.getElementById('tit').textContent=(sel==HOJE?'Hoje':'')+' '+sel.slice(8)+'/'+sel.slice(5,7)+' - '+ts.length+' tarefa(s)';
 l.innerHTML=ts.map(t=>'<li class="t '+cls(t)+'"><span class="hora">'+t.hora+'</span><span class="tt" style="flex:1">'+t.titulo.replace(/</g,'&lt;')+'</span>'+
  '<form method="post"><input type="hidden" name="id" value="'+t.id+'"><button class="s" name="acao" value="'+(t.feita?'pendente':'feita')+'">'+(t.feita?'reabrir':'concluir')+'</button> '+
  '<button class="s d" name="acao" value="apagar" onclick="return confirm(\\'Apagar?\\')">apagar</button></form></li>').join('')||'<li class="k">nenhuma tarefa neste dia</li>';
 const at=T.filter(t=>!t.feita&&t.data<HOJE);if(sel==HOJE&&at.length)l.insertAdjacentHTML('beforeend','<li class="k" style="margin-top:8px">Atrasadas: '+at.map(t=>t.data.slice(8)+'/'+t.data.slice(5,7)+' '+t.titulo).join(' &middot; ')+'</li>')}
document.getElementById('ant').onclick=()=>{mes--;if(mes<1){mes=12;ano--}cal()};document.getElementById('prox').onclick=()=>{mes++;if(mes>12){mes=1;ano++}cal()};cal();lista();
</script>''' % (json.dumps(tarefas.ordenadas()), json.dumps(hoje), json.dumps(hoje + ' %02d:%02d' % (a[3], a[4])))
        return pagina('Tarefas', corpo, '/tarefas', js)

    @app.route('/api/tarefas')
    def api_tarefas(req):
        import tarefas
        return {'hoje': tarefas.hoje_str(), 'tarefas': tarefas.ordenadas()}

    # ---- tela ----
    # ---- estudo de Python (exercicios no SD, digitados no Mirim) ----
    @app.route('/estudo')
    def estudo_pg(req):
        import estudo
        if not estudo.disponivel():
            return pagina('Estudo', msg_html('Exercicios nao encontrados. Copie a pasta sd/estudo do repositorio para /sd/estudo no cartao.', True), '/estudo')
        niveis = estudo.carregar()
        p = estudo.progresso()
        corpo = ('<div class="card">Leia o enunciado aqui e <b>digite a solução no Mirim</b>: '
                 'menu <b>Estudo</b> &rarr; nível &rarr; exercício &rarr; <i>Escrever solucao</i>. '
                 'Depois escolha <i>Testar</i>: quando todos os testes passam, o exercício fica marcado aqui.</div>')
        for n in niveis:
            exs = n['exercicios']
            feitos = sum(1 for e in exs if p.get(e['id']))
            corpo += '<h2>%s &middot; %d/%d</h2><div class="card"><p class="k" style="margin-top:0">%s</p>' % (
                esc(n['nivel']), feitos, len(exs), esc(n.get('resumo', '')))
            corpo += '<div class="bar" style="margin-bottom:10px"><i style="width:%d%%"></i></div><table>' % (100 * feitos // max(1, len(exs)))
            for e in exs:
                corpo += '<tr><td style="width:28px">%s</td><td class="k" style="width:44px">%s</td><td><a href="/estudo/ver?id=%s">%s</a></td><td class="k">%s()</td></tr>' % (
                    '<span class="ok">&#9670;</span>' if p.get(e['id']) else '<span class="k">&#9671;</span>', e['id'], e['id'], esc(e['titulo']), esc(e['funcao']))
            corpo += '</table></div>'
        return pagina('Estudo de Python', corpo, '/estudo')

    @app.route('/estudo/ver')
    def estudo_ver(req):
        import estudo
        if not estudo.disponivel():
            return redirect('/estudo')
        niveis = estudo.carregar()
        n, e = estudo.achar(niveis, req.args.get('id', ''))
        if e is None:
            return pagina('Estudo', msg_html('Exercicio nao encontrado.', True), '/estudo'), 404
        feito = estudo.progresso().get(e['id'])
        pos = n['exercicios'].index(e)
        corpo = '<p class="crumb"><a href="/estudo">Estudo</a> / %s / <b>%s</b></p>' % (esc(n['nivel']), e['id'])
        corpo += msg_html('Concluído: todos os testes passaram no Mirim.') if feito else ''
        corpo += '<div class="card">%s</div>' % '<br>'.join(esc(l) for l in e['descricao'].split('\n'))
        corpo += '<div class="card"><b>Escreva no Mirim</b> <span class="k">(Estudo &rarr; %s &rarr; %s)</span><pre>%s</pre>' % (
            esc(n['nivel']), e['id'], esc(e['modelo']))
        corpo += '<b>Exemplos (testes)</b><table>'
        for args, r in e['testes']:
            corpo += '<tr><td><code>%s</code></td><td class="k">&rarr;</td><td><code>%s</code></td></tr>' % (
                esc(estudo.chamada(e, args)), esc(estudo.mostrar(r)))
        corpo += '</table></div>'
        cod = estudo.ler_resposta(e['id'])
        if cod:
            corpo += '<div class="card"><b>Sua resposta</b> <span class="k">(%s)</span><pre>%s</pre></div>' % (
                esc(estudo.resposta(e['id'])), esc(cod))
        corpo += '<details class="card"><summary>Dica</summary><p>%s</p></details>' % esc(e.get('dica', ''))
        corpo += '<details class="card"><summary>Solução (tente antes!)</summary><pre>%s</pre></details>' % esc(e.get('solucao', ''))
        nav = []
        if pos > 0:
            nav.append('<a href="/estudo/ver?id=%s">&larr; anterior</a>' % n['exercicios'][pos - 1]['id'])
        nav.append('<a href="/estudo">todos</a>')
        if pos < len(n['exercicios']) - 1:
            nav.append('<a href="/estudo/ver?id=%s">próximo &rarr;</a>' % n['exercicios'][pos + 1]['id'])
        corpo += '<p class="row">%s</p>' % ' &middot; '.join(nav)
        return pagina('%s - %s' % (e['id'], e['titulo']), corpo, '/estudo')

    @app.route('/tela', methods=['GET', 'POST'])
    def tela(req):
        texto = ''
        if req.method == 'POST':
            form = req.form or {}
            if form.get('acao') == 'limpar':
                _LOG.clear()
                monitor.recado([])
                log('Tela limpa.')
            else:
                texto = form.get('m', '')
                monitor.recado([ln for ln in texto.replace('\r', '').split('\n') if ln.strip()])
        corpo = ('<div class="card"><form method="post"><textarea name="m" style="min-height:120px" placeholder="o que escrever aqui aparece na tela do Mirim (as setas para cima e para baixo rolam)">%s</textarea>'
                 '<div class="row" style="margin-top:8px"><button class="p">Mostrar na tela</button>'
                 '<button name="acao" value="limpar">Limpar tela</button></div></form></div>'
                 '<div class="card"><b>Registro do servidor</b><pre style="white-space:pre-wrap;color:var(--dim)">%s</pre></div>'
                 % (esc(texto), esc('\n'.join(_LOG[-10:]))))
        return pagina('Tela', corpo, '/tela')

    # ---- config ----
    @app.route('/config', methods=['GET', 'POST'])
    def config(req):
        msg, erro = '', False
        if req.method == 'POST':
            form = req.form or {}
            acao = form.get('acao', '')
            try:
                if acao == 'wifi':
                    ssid = form.get('ssid', '').strip()
                    if ssid:
                        salvar_config(ssid, form.get('senha', ''))
                        msg = 'Rede salva: %s (vale na proxima vez que o app Web abrir).' % ssid
                    else:
                        msg, erro = 'Informe o nome da rede.', True
                elif acao == 'cidade':
                    import tempo
                    nome = form.get('cidade', '').strip()
                    fuso = int(form.get('fuso', '-4'))
                    tempo.ler_cfg()
                    if nome:
                        n, lat, lon, tz = tempo.geocodificar(nome)
                        tempo.cfg.update({'cidade': ui.sem_acento(n), 'lat': lat, 'lon': lon, 'fuso': fuso})
                    else:
                        tempo.cfg['fuso'] = fuso
                    tempo.salvar_cfg()
                    import tarefas
                    tarefas.definir_fuso(fuso)
                    msg = 'Tempo: %s, fuso %+d' % (tempo.cfg.get('cidade', '?'), fuso)
                elif acao == 'led':
                    from machine import Pin
                    p = Pin(LED, Pin.OUT)
                    for _ in range(3):
                        p.value(0); time.sleep_ms(120); p.value(1); time.sleep_ms(120)
                    msg = 'LED da placa piscou 3 vezes.'
                elif acao == 'reiniciar':
                    log('Reiniciando...')
                    async def _reset():
                        await asyncio.sleep(1)
                        import machine
                        machine.reset()
                    asyncio.create_task(_reset())
                    msg = 'Reiniciando o Mirim...'
                log(msg[:36])
            except Exception as e:
                msg, erro = 'Erro: %s' % e, True
        w = ler_config() or {}
        try:
            import tempo
            tc = tempo.ler_cfg()
        except Exception:
            tc = {}
        corpo = msg_html(msg, erro)
        corpo += ('<div class="card"><h2>Rede Wi-Fi</h2><form method="post" class="row"><input type="hidden" name="acao" value="wifi">'
                  '<input name="ssid" placeholder="rede" value="%s" required><input name="senha" type="password" placeholder="senha" value="%s">'
                  '<button class="p">Salvar</button></form><small class="k">Sem conseguir conectar, o Mirim cria a rede "%s" (senha %s).</small></div>'
                  % (esc(w.get('ssid', '')), esc(w.get('senha', '')), AP_NOME, AP_SENHA))
        corpo += ('<div class="card"><h2>App Tempo</h2><form method="post" class="row"><input type="hidden" name="acao" value="cidade">'
                  '<input name="cidade" placeholder="cidade (ex.: Coari)" value="%s"><select name="fuso">%s</select><button class="p">Salvar</button></form>'
                  '<small class="k">A cidade e localizada pela Open-Meteo. Fuso: Manaus -4, Brasilia -3.</small></div>'
                  % (esc(tc.get('cidade', '')), ''.join('<option value="%d"%s>UTC%+d</option>' % (f, ' selected' if tc.get('fuso', -4) == f else '', f) for f in range(-5, 1))))
        corpo += ('<div class="card"><h2>Placa</h2><div class="row"><form method="post"><input type="hidden" name="acao" value="led"><button>Piscar LED da placa</button></form>'
                  '<form method="post" onsubmit="return confirm(\'Reiniciar o Mirim?\')"><input type="hidden" name="acao" value="reiniciar"><button class="d">Reiniciar</button></form></div>'
                  '<small class="k">O LED RGB do CardKB e controlado pelo proprio teclado (modos Shift/Sym/Fn) e nao pode ser acionado pelo Mirim.</small></div>')
        return pagina('Config', corpo, '/config')

    # ---- info ----
    @app.route('/info')
    def info(req):
        try:
            st = os.statvfs('/')
            flash = (st[0] * st[2], st[0] * st[3])
        except Exception:
            flash = (0, 0)
        try:
            import bateria
            bp, bv, bt = bateria.pct(), bateria.volts(), bateria.temperatura()
        except Exception:
            bp = bv = bt = None
        up = time.ticks_ms() // 1000
        linhas = [('Placa', 'XIAO ESP32-S3, MicroPython'), ('RAM livre', tamanho(gc.mem_free())),
                  ('Flash', '%s livres de %s' % (tamanho(flash[1]), tamanho(flash[0]))),
                  ('Cartao SD', ('%d MB, %s livres' % (storage.size_mb(), tamanho(storage.free_kb() * 1024))) if storage.mounted() else 'nao montado'),
                  ('Bateria', ('%d%% (%.2f V)' % (bp, bv)) if bp is not None else 'sem leitura'),
                  ('Temperatura', ('%.1f C' % bt) if bt is not None else '-'),
                  ('Ligado ha', '%dh %02dmin' % (up // 3600, (up // 60) % 60)), ('Rede', modo_rede[0])]
        corpo = '<div class="card"><table>' + ''.join('<tr><td class="k">%s</td><td class="v">%s</td></tr>' % (k, esc(v)) for k, v in linhas) + '</table>'
        if bp is not None:
            corpo += '<div class="bar"><i style="width:%d%%"></i></div>' % bp
        corpo += '</div><p class="k">API: <a href="/api/info">/api/info</a> &middot; <a href="/api/tarefas">/api/tarefas</a> &middot; <a href="/api/listar?p=/sd">/api/listar?p=/sd</a></p>'
        return pagina('Info', corpo, '/info')

    @app.route('/api/info')
    def api_info(req):
        try:
            import bateria
            bp = bateria.pct()
        except Exception:
            bp = None
        d = monitor.d if monitor else {}
        return {'cpu_pct': d.get('cpu'), 'cpu_nucleos': d.get('nucleos'), 'aparelhos': d.get('aparelhos'),
                'sinal_dbm': d.get('sinal'), 'chip_c': d.get('chip'), 'ram_chip_livre': d.get('interna'),
                'pedidos': monitor.pedidos if monitor else 0, 'erros': monitor.erros if monitor else 0,
                'nome': 'Mirim', 'ram_livre': gc.mem_free(), 'uptime_s': time.ticks_ms() // 1000, 'bateria_pct': bp,
                'sd_montado': storage.mounted(), 'sd_livre_kb': storage.free_kb() if storage.mounted() else 0}

    @app.before_request
    def chegou(req):
        req.g.t = time.ticks_ms()

    @app.after_error_request                 # 404, 413 e 500 so passam por aqui
    @app.after_request
    def registrar(req, resp):
        if not req:                          # pedido que nao deu para entender (400)
            return resp
        if monitor:
            monitor.pedido(req, resp.status_code, time.ticks_diff(time.ticks_ms(), getattr(req.g, 't', time.ticks_ms())))
        if not req.path.startswith(('/logo', '/estilo', '/favicon')):
            log('%s %s %d' % (req.method, req.path[:24], resp.status_code))
        return resp

    @app.errorhandler(Exception)
    def erro_geral(req, e):
        log('erro: ' + str(e)[:30])
        return pagina('Erro', msg_html('Erro no servidor: %s' % e, True)), 500

    @app.errorhandler(404)
    def nao_achou(req):
        return pagina('Nao encontrado', msg_html('Pagina nao encontrada.', True)), 404

    @app.errorhandler(413)
    def grande_demais(req):
        return pagina('Erro', msg_html('Conteudo maior que %d KB.' % (Request.max_content_length // 1024), True)), 413

    extensoes()


def extensoes():
    """Abas extras: cada web_*.py da flash com registrar(web) cria as proprias rotas e itens no menu."""
    import sys
    este = sys.modules.get(__name__) or sys.modules.get('web')
    for nome in sorted(os.listdir('/')):
        if nome.startswith('web_') and nome.endswith('.py'):
            try:
                __import__(nome[:-3]).registrar(este)
            except Exception as e:
                log('extra %s: %s' % (nome[:12], str(e)[:16]))


# ---------------- servidor ----------------
modo_rede = ['']


async def _teclado():
    while True:
        if ui.key_available():
            k = ui.getkey()
            if k == 'esc':
                app.shutdown()
                return
            if k == 'alarme':                # a janela do alarme apagou o painel
                monitor.desenha()
            elif k in ('left', 'right'):
                monitor.muda(1 if k == 'right' else -1)
            elif k in ('up', 'down', 'enter'):      # enter volta para a mais nova
                monitor.rola({'up': -1, 'down': 1, 'enter': 0}[k])
        await asyncio.sleep_ms(50)


async def _painel():
    import monitor as M
    while True:
        try:
            monitor.atualiza()
        except Exception as e:
            log('painel erro: ' + str(e)[:24])
        await asyncio.sleep_ms(M.PASSO_MS)


async def _principal():
    ts = [asyncio.create_task(_teclado()), asyncio.create_task(_painel())]
    try:
        await app.start_server(port=PORTA)
    finally:
        for t in ts:
            t.cancel()


def run():
    global monitor
    cfg = ler_config()
    sel = 0
    while True:
        itens = ['Conectar na rede ' + cfg['ssid'][:18] if cfg else 'Conectar numa rede Wi-Fi',
                 'Modo offline (rede propria "%s")' % AP_NOME,
                 'Editar rede Wi-Fi', 'Voltar']
        i = ui.menu('Web', itens, 'Setas  Enter  Esc volta', spacing=2, sel=sel,
                    header=('rede salva: ' + cfg['ssid']) if cfg else 'nenhuma rede salva (wifi.json)')
        if i is None or i == 3:
            return
        sel = i
        if i == 2 or (i == 0 and not cfg):
            novo = editar_wifi(cfg)
            if novo:
                cfg = novo
            if i == 2 or not novo:
                continue
        break
    offline = (i == 1)
    import espera
    espera.abrir('Web', 'Ligando o Wi-Fi', 'Esc: rede propria' if not offline else 'aguarde')
    ip, modo = conectar(cfg, offline)
    modo_rede[0] = 'http://%s/  (%s)' % (ip, modo)
    proprio = modo.startswith('rede propria')    # offline: diz em qual rede o celular/PC deve entrar
    import sys
    sys.modules.pop('monitor', None)             # abre sempre a versao gravada mais recente, como o web.py
    import monitor as M
    monitor = M.Monitor(ip, 'Wi-Fi "%s"  senha %s' % (AP_NOME, AP_SENHA) if proprio else modo, proprio, _LOG)
    if not app.url_map:
        registrar_rotas()
    log('Servidor no ar. Abra o endereco acima.')
    monitor.desenha()
    try:
        asyncio.run(_principal())
    except Exception as e:
        ui.message('Web', ['Erro no servidor:', str(e)])
        monitor.desenha()
    finally:
        try:
            asyncio.new_event_loop()
        except Exception:
            pass
    monitor.aba = monitor.rolo[0] = 0
    log('Servidor desligado.')
    monitor._abas()
    monitor = None
    ui.footer('Enter volta')
    while ui.getkey() not in ('enter', 'esc'):
        pass