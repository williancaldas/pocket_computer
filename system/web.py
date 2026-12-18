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
MAX_LOG = 12


def log(msg):
    """Mostra a mensagem no log da tela; so redesenha as linhas que mudaram."""
    cheio = len(_LOG) >= MAX_LOG
    _LOG.append(msg)
    if cheio:
        del _LOG[0]
        ini = 0
    else:
        ini = max(0, len(_LOG) - 2)
    if ui.lcd().anima:                       # ainda conectando: a tela e a de espera
        ui.lcd().anima(msg)
        return
    for i in range(ini, len(_LOG)):
        ui.linha(ui.Y0 + 36 + i * 12, _LOG[i], ui.FG if i == len(_LOG) - 1 else ui.DIM)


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
CSS = '''
:root{--bg:#0b0f0c;--card:#121a14;--b:#1f3a26;--fg:#d8f5dc;--acc:#22c55e;--dim:#7fa68a;--warn:#f59e0b;--err:#ef4444}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
a{color:var(--acc);text-decoration:none}header{display:flex;align-items:center;gap:12px;padding:10px 16px;background:#0f1711;border-bottom:1px solid var(--b);position:sticky;top:0}
header img{height:36px;image-rendering:pixelated}header b{font-size:18px;letter-spacing:1px}nav{margin-left:auto;display:flex;gap:4px;flex-wrap:wrap}
nav a{padding:6px 10px;border-radius:8px;color:var(--fg)}nav a.on,nav a:hover{background:var(--b)}
main{max-width:900px;margin:0 auto;padding:16px}h1{font-size:22px;margin:4px 0 14px}h2{font-size:16px;color:var(--dim);margin:18px 0 8px;text-transform:uppercase;letter-spacing:1px}
.card{background:var(--card);border:1px solid var(--b);border-radius:12px;padding:14px;margin-bottom:12px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:12px}
.tile{display:block;background:var(--card);border:1px solid var(--b);border-radius:12px;padding:18px 14px;color:var(--fg);text-align:center}
.tile:hover{border-color:var(--acc)}.tile .i{font-size:34px;display:block;margin-bottom:6px}.tile small{color:var(--dim)}
input,select,textarea,button{font:inherit;color:var(--fg);background:#0e1510;border:1px solid var(--b);border-radius:8px;padding:8px 10px}
input:focus,textarea:focus{outline:none;border-color:var(--acc)}button{cursor:pointer}button.p{background:var(--acc);color:#04120a;border-color:var(--acc);font-weight:600}
button.d{color:var(--err);border-color:#4a1d1d}button.s{padding:4px 8px;font-size:13px}
textarea{width:100%;min-height:62vh;font:14px/1.4 ui-monospace,Menlo,Consolas,monospace;white-space:pre;tab-size:4}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.row>*{margin:0}
table{width:100%;border-collapse:collapse}td,th{padding:8px 6px;border-bottom:1px solid var(--b);text-align:left;vertical-align:middle}th{color:var(--dim);font-weight:500;font-size:13px}
.crumb a{color:var(--dim)}.crumb b{color:var(--fg)}.drop{border:2px dashed var(--b);border-radius:12px;padding:18px;text-align:center;color:var(--dim)}.drop.over{border-color:var(--acc);color:var(--acc)}
.msg{padding:10px 12px;border-radius:8px;background:#122a1a;border:1px solid var(--acc);margin-bottom:12px}.msg.e{background:#2a1212;border-color:var(--err)}
.cal{display:grid;grid-template-columns:repeat(7,1fr);gap:3px}.cal>div{background:#0e1510;border-radius:6px;min-height:52px;padding:4px;font-size:13px;position:relative}
.cal>.h{background:none;min-height:0;text-align:center;color:var(--dim)}.cal>.hoje{outline:2px solid var(--acc)}.cal>.n{background:none}.cal .d{position:absolute;bottom:4px;left:4px;display:flex;gap:2px}
.dot{width:8px;height:8px;border-radius:50%}.dot.pend{background:#42a5f5}.dot.feita{background:#34a853}.dot.atr{background:#ea4335}
li.t{display:flex;gap:10px;align-items:center;padding:6px 0;border-bottom:1px solid var(--b)}li.t .hora{background:#42a5f5;color:#04120a;padding:2px 8px;border-radius:6px;font-weight:600;min-width:58px;text-align:center}
li.t.feita .hora{background:#34a853}li.t.atr .hora{background:#ea4335}li.t.feita span.tt{text-decoration:line-through;color:var(--dim)}ul{list-style:none;padding:0;margin:0}
pre{background:#0e1510;border:1px solid var(--b);border-radius:8px;padding:10px;overflow-x:auto;font:13px/1.4 ui-monospace,Menlo,Consolas,monospace}code{font-family:ui-monospace,Menlo,Consolas,monospace}summary{cursor:pointer;font-weight:600}
.k{color:var(--dim)}.v{font-weight:600}.bar{height:10px;background:#0e1510;border-radius:5px;overflow:hidden}.bar i{display:block;height:100%;background:var(--acc)}
@media(max-width:600px){nav a{padding:6px 7px;font-size:14px}main{padding:10px}}
'''
CSS_VER = '4'
TILES_EXTRA = []      # cartoes da pagina inicial acrescentados pelos web_*.py: (href, icone, nome, legenda)
NAV = (('/', 'Inicio'), ('/arquivos', 'Arquivos'), ('/tarefas', 'Tarefas'), ('/estudo', 'Estudo'), ('/tela', 'Tela'), ('/config', 'Config'), ('/info', 'Info'))


def esc(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def pagina(titulo, corpo, ativo='/', script=''):
    nav = ''.join('<a href="%s"%s>%s</a>' % (h, ' class="on"' if h == ativo else '', n) for h, n in NAV)
    return ('<!doctype html><html lang="pt-br"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Mirim - %s</title><link rel="stylesheet" href="/estilo.css?v=%s"><link rel="icon" href="/logo.bmp"></head>'
            '<body><header><img src="/logo.bmp" alt=""><b>MIRIM</b><nav>%s</nav></header>'
            '<main><h1>%s</h1>%s</main>%s</body></html>' % (esc(titulo), CSS_VER, nav, esc(titulo), corpo, script))


def msg_html(m, erro=False):
    return '<div class="msg%s">%s</div>' % (' e' if erro else '', esc(m)) if m else ''


_logo_bmp = None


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
               b'\x00' * 16 + bytes([12, 15, 11, 0]) + bytes([94, 197, 34, 0]))   # paleta: fundo, verde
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
function envia(files){let n=0;const tot=files.length;st.textContent='Enviando 0/'+tot+'...';
 (async()=>{for(const f of files){const r=await fetch('/api/upload?p='+encodeURIComponent(P)+'&name='+encodeURIComponent(f.name),{method:'PUT',body:f});
   n++;st.textContent=(r.ok?'Enviado ':'ERRO em ')+f.name+' ('+n+'/'+tot+')';if(!r.ok){st.textContent+=': '+await r.text();await new Promise(r=>setTimeout(r,1500));}}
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

    # ---- inicio ----
    @app.route('/')
    def inicio(req):
        try:
            import tarefas
            hoje = tarefas.do_dia()
            pend = [t for t in hoje if not t['feita']]
            res = '%d tarefa(s) hoje, %d pendente(s)' % (len(hoje), len(pend))
        except Exception:
            res = ''
        sd = ('%d MB, %s livres' % (storage.size_mb(), tamanho(storage.free_kb() * 1024))) if storage.mounted() else 'nao montado'
        tiles = (('/arquivos', '&#128193;', 'Arquivos', 'flash e cartao SD'), ('/tarefas', '&#128197;', 'Tarefas', res or 'agenda e alarmes'),
                 ('/estudo', '&#128218;', 'Estudo', 'exercicios de Python')) + tuple(TILES_EXTRA) + (
                 ('/tela', '&#128187;', 'Tela', 'escrever no display'), ('/config', '&#9881;', 'Config', 'Wi-Fi, cidade, LED'),
                 ('/info', '&#8505;', 'Info', 'RAM %dK, SD %s' % (gc.mem_free() // 1024, sd.split(',')[0])))
        corpo = '<div class="grid">' + ''.join('<a class="tile" href="%s"><span class="i">%s</span>%s<br><small>%s</small></a>' % t for t in tiles) + '</div>'
        corpo += '<div class="card" style="margin-top:14px"><b>Mirim pocket computer</b> &middot; XIAO ESP32-S3 &middot; MicroPython<br><span class="k">%s</span></div>' % esc(modo_rede[0])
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
            linhas.append('<tr><td colspan="3"><a href="/arquivos?p=%s">&#11014; pasta acima</a></td></tr>' % (p.rsplit('/', 1)[0] or '/'))
        for d in pastas:
            cam = p.rstrip('/') + '/' + d
            if cam in ('/sd',) and not storage.mounted():
                continue
            linhas.append('<tr><td>&#128193; <a href="/arquivos?p=%s"><b>%s</b></a></td><td></td><td class="row">%s</td></tr>'
                          % (cam, esc(d), botoes(cam, True)))
        for n, tam in arqs:
            cam = p.rstrip('/') + '/' + n
            link = ('<a href="/editar?f=%s">%s</a>' % (cam, esc(n))) if n.lower().endswith(EDITAVEIS) else esc(n)
            linhas.append('<tr><td>&#128196; %s</td><td class="k">%s</td><td class="row">%s</td></tr>' % (link, tamanho(tam), botoes(cam, False)))
        corpo = msg_html(msg, erro) + crumb(p)
        corpo += ('<div class="card"><div class="row"><form method="post" class="row"><input type="hidden" name="acao" value="pasta">'
                  '<input name="nome" placeholder="nova pasta" required><button class="p">Criar pasta</button></form>'
                  '<form method="post" class="row"><input type="hidden" name="acao" value="arquivo">'
                  '<input name="nome" placeholder="novo.py" required><button>Novo arquivo</button></form></div></div>')
        corpo += ('<div class="drop" id="drop">Arraste arquivos aqui para enviar para <b>%s</b><br><small>ou</small> '
                  '<input type="file" id="arq" multiple><div id="st"></div></div>' % esc(p))
        corpo += '<div class="card" style="margin-top:12px"><table><tr><th>Nome</th><th>Tamanho</th><th></th></tr>%s</table></div>' % ''.join(linhas)
        return pagina('Arquivos', corpo, '/arquivos', '<script>const P=%s;</script>' % json.dumps(p) + JS_UPLOAD)

    def botoes(cam, pasta):
        b = ''
        if not pasta:
            b += '<a class="s" href="/baixar?f=%s">&#11015; baixar</a> ' % cam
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
  g.insertAdjacentHTML('beforeend','<div class="'+(ds==HOJE?'hoje':'')+(ds==sel?' sel':'')+'" data-d="'+ds+'" style="cursor:pointer'+(ds==sel?';background:#1f3a26':'')+'">'+d+'<div class="d">'+ts.slice(0,5).map(t=>'<i class="dot '+cls(t)+'"></i>').join('')+'</div></div>')}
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
                    '&#9989;' if p.get(e['id']) else '&#11036;', e['id'], e['id'], esc(e['titulo']), esc(e['funcao']))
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
                ui.clear_content()
                log('Tela limpa.')
            else:
                texto = form.get('m', '')
                for linha in texto.replace('\r', '').split('\n')[:10]:
                    if linha.strip():
                        log('> ' + linha[:ui.COLS - 2])
        corpo = ('<div class="card"><form method="post"><textarea name="m" style="min-height:120px" placeholder="o que escrever aqui aparece na tela do Mirim (ate 10 linhas)">%s</textarea>'
                 '<div class="row" style="margin-top:8px"><button class="p">Mostrar na tela</button>'
                 '<button name="acao" value="limpar">Limpar tela</button></div></form></div>'
                 '<div class="card"><b>Ultimas linhas na tela</b><pre style="white-space:pre-wrap;color:var(--dim)">%s</pre></div>'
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
        return {'nome': 'Mirim', 'ram_livre': gc.mem_free(), 'uptime_s': time.ticks_ms() // 1000, 'bateria_pct': bp,
                'sd_montado': storage.mounted(), 'sd_livre_kb': storage.free_kb() if storage.mounted() else 0}

    @app.after_request
    def registrar(req, resp):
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
        if ui.key_available() and ui.getkey() == 'esc':
            app.shutdown()
            return
        await asyncio.sleep_ms(100)


async def _principal():
    t = asyncio.create_task(_teclado())
    try:
        await app.start_server(port=PORTA)
    finally:
        t.cancel()


def run():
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
    ui.screen('Web', 'Esc desliga o servidor')
    modo_rede[0] = 'http://%s/  (%s)' % (ip, modo)
    ui.linha(ui.Y0 + 3, 'Abra: http://%s/' % ip, ui.tema.VERDE)
    if modo.startswith('rede propria'):          # offline: diz em qual rede o celular/PC deve entrar
        ui.linha(ui.Y0 + 15, 'Wi-Fi "%s"  senha %s' % (AP_NOME, AP_SENHA), ui.DIM)
    else:
        ui.linha(ui.Y0 + 15, modo, ui.DIM)
    ui.hline(2)
    for i, ln in enumerate(_LOG):                # o que aconteceu durante a conexao
        ui.linha(ui.Y0 + 36 + i * 12, ln, ui.DIM)
    if not app.url_map:
        registrar_rotas()
    log('Servidor no ar. Abra o endereco acima.')
    try:
        asyncio.run(_principal())
    except Exception as e:
        ui.message('Web', ['Erro no servidor:', str(e)])
    finally:
        try:
            asyncio.new_event_loop()
        except Exception:
            pass
    log('Servidor desligado.')
    ui.footer('Enter volta')
    while ui.getkey() not in ('enter', 'esc'):
        pass