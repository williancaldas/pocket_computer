# atualizar_mirim.py — envia pela rede (Wi-Fi) os scripts de system/ que mudaram para o Mirim
#
# Roda no PC (CPython 3, so stdlib). No Mirim, abra o app Web: o endereco aparece no topo da tela.
# Usa a API do proprio web.py: GET /api/info (testa a conexao), PUT /api/upload (grava o arquivo
# na raiz da flash) e POST /config acao=reiniciar (reinicia para carregar o codigo novo).
#
# Acesso: o app Web so atende aparelhos aprovados. Na primeira vez o script pede acesso e mostra um codigo:
# confira o mesmo codigo na tela do Mirim e aperte Enter. O cookie fica em descktop/.mirim_acesso.json.
#
# Quais arquivos vao:
#   padrao       os que mudaram desde o ultimo envio (hash guardado em descktop/.mirim_enviados.json)
#   --git REF    os de system/ que mudaram em relacao a um commit/branch (ex.: --git main)
#   --todos      todos os .py de system/
#   arquivos     nomes passados na linha de comando (ex.: relogio.py shell.py)
#   --marcar     nao envia nada: so registra que a placa esta igual a system/ (ex.: depois de gravar por USB)
#
# Exemplos:
#   python3 descktop/atualizar_mirim.py 192.168.0.50 --simular
#   python3 descktop/atualizar_mirim.py 192.168.0.50 --reiniciar
#   python3 descktop/atualizar_mirim.py 192.168.4.1 --git main      (PC ligado na rede propria "Mirim")

import argparse, glob, hashlib, json, os, py_compile, subprocess, sys, tempfile
import urllib.error, urllib.parse, urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYSTEM = os.path.join(RAIZ, 'system')
ESTADO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.mirim_enviados.json')
RENOMEAR = {'mycrodot.py': 'microdot.py'}     # nome no repositorio -> nome na placa
CRITICOS = ('term.py', 'main.py', 'boot.py')  # enviados por ultimo: sem eles a placa nao liga
TIMEOUT_S = 30
ACESSO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.mirim_acesso.json')


def sha1(caminho):
    with open(caminho, 'rb') as f:
        return hashlib.sha1(f.read()).hexdigest()


def ler_estado():
    try:
        with open(ESTADO) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def salvar_estado(estado):
    with open(ESTADO, 'w') as f:
        json.dump(estado, f, indent=1, sort_keys=True)


def todos():
    return sorted(os.path.basename(p) for p in glob.glob(os.path.join(SYSTEM, '*.py')))


def mudados_desde_envio(estado):
    return [n for n in todos() if estado.get(n) != sha1(os.path.join(SYSTEM, n))]


def mudados_git(ref):
    cmd = ['git', '-C', RAIZ, 'diff', '--name-only', ref, '--', 'system/']
    saida = subprocess.run(cmd, capture_output=True, text=True)
    if saida.returncode:
        sys.exit('git diff falhou: ' + saida.stderr.strip())
    nomes = [os.path.basename(l) for l in saida.stdout.split() if l.endswith('.py')]
    return sorted(n for n in set(nomes) if os.path.exists(os.path.join(SYSTEM, n)))   # ignora apagados


def ordenar(nomes):
    """Arquivos criticos por ultimo: se a rede cair no meio, o boot continua com a versao antiga."""
    return sorted(nomes, key=lambda n: (n in CRITICOS, CRITICOS.index(n) if n in CRITICOS else 0, n))


def checar_sintaxe(nomes):
    """Compila com o CPython (pega erro de sintaxe antes de quebrar a placa)."""
    erros = []
    with tempfile.TemporaryDirectory() as tmp:
        for n in nomes:
            try:
                py_compile.compile(os.path.join(SYSTEM, n), cfile=os.path.join(tmp, n + 'c'), doraise=True)
            except py_compile.PyCompileError as e:
                erros.append(str(e))
    return erros


def url(host, caminho):
    host = host.replace('http://', '').rstrip('/')
    return 'http://%s%s' % (host, caminho)


def _cookies():
    try:
        with open(ACESSO) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _usa(cookie):
    op = urllib.request.build_opener()
    op.addheaders = [('User-Agent', 'Python atualizar_mirim'), ('Cookie', cookie)]
    urllib.request.install_opener(op)


def pedir_acesso(host):
    """Pede acesso ao Mirim e espera a resposta dada no teclado dele."""
    import time
    req = urllib.request.Request(url(host, '/entrar/pedir'), data=b'', method='POST')
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        p = json.loads(r.read())
    if p.get('erro'):
        sys.exit('O Mirim nao aceitou o pedido: ' + p['erro'])
    print('Pedido de acesso enviado. Na tela do Mirim, confira o codigo %s e aperte Enter.' % p['codigo'])
    for _ in range(70):
        time.sleep(1)
        with urllib.request.urlopen(url(host, '/entrar/estado?id=' + p['id']), timeout=TIMEOUT_S) as r:
            e = json.loads(r.read())['estado']
            cookie = (r.headers.get('Set-Cookie') or '').split(';')[0]
        if e == 'sim' and cookie:
            c = _cookies()
            c[host] = cookie
            with open(ACESSO, 'w') as f:
                json.dump(c, f)
            os.chmod(ACESSO, 0o600)
            _usa(cookie)
            return
        if e != 'espera':
            sys.exit('Pedido negado no Mirim.' if e == 'nao' else 'O pedido venceu sem resposta.')
    sys.exit('O pedido venceu sem resposta.')


def info(host):
    if host in _cookies():
        _usa(_cookies()[host])
    try:
        with urllib.request.urlopen(url(host, '/api/info'), timeout=TIMEOUT_S) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code != 401:
            raise
    pedir_acesso(host)
    with urllib.request.urlopen(url(host, '/api/info'), timeout=TIMEOUT_S) as r:
        return json.loads(r.read())


def enviar(host, nome_local):
    nome = RENOMEAR.get(nome_local, nome_local)
    with open(os.path.join(SYSTEM, nome_local), 'rb') as f:
        dados = f.read()
    q = urllib.parse.urlencode({'p': '/', 'name': nome})
    req = urllib.request.Request(url(host, '/api/upload?' + q), data=dados, method='PUT',
                                 headers={'Content-Type': 'application/octet-stream'})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        resp = json.loads(r.read())
    if resp.get('bytes') != len(dados):
        raise IOError('gravou %s de %d bytes' % (resp.get('bytes'), len(dados)))
    return nome, len(dados)


def reiniciar(host):
    corpo = urllib.parse.urlencode({'acao': 'reiniciar'}).encode()
    req = urllib.request.Request(url(host, '/config'), data=corpo, method='POST',
                                 headers={'Content-Type': 'application/x-www-form-urlencoded'})
    urllib.request.urlopen(req, timeout=TIMEOUT_S).read()


def main():
    ap = argparse.ArgumentParser(description='Atualiza pela rede os scripts do Mirim (app Web aberto na placa).')
    ap.add_argument('mirim', help='IP do Mirim (aparece no topo da tela do app Web)')
    ap.add_argument('arquivos', nargs='*', help='arquivos de system/ a enviar (padrao: os que mudaram)')
    ap.add_argument('--git', metavar='REF', help='enviar os que mudaram em relacao a este commit/branch')
    ap.add_argument('--todos', action='store_true', help='enviar todos os .py de system/')
    ap.add_argument('--reiniciar', action='store_true', help='reiniciar o Mirim depois de enviar')
    ap.add_argument('--simular', action='store_true', help='so mostrar o que seria enviado')
    ap.add_argument('--marcar', action='store_true', help='nao enviar: registrar que a placa ja esta igual a system/')
    ap.add_argument('--sem-checar', action='store_true', help='nao checar a sintaxe antes de enviar')
    a = ap.parse_args()

    estado = ler_estado()
    if a.marcar:
        salvar_estado({n: sha1(os.path.join(SYSTEM, n)) for n in todos()})
        print('Registrado: os proximos envios levam so o que mudar a partir de agora.')
        return
    if a.arquivos:
        nomes = [os.path.basename(n) for n in a.arquivos]
        faltam = [n for n in nomes if not os.path.exists(os.path.join(SYSTEM, n))]
        if faltam:
            sys.exit('Nao existem em system/: ' + ', '.join(faltam))
    elif a.todos:
        nomes = todos()
    elif a.git:
        nomes = mudados_git(a.git)
    else:
        if not estado:
            print('Primeiro envio por este script: todos os arquivos serao enviados.')
            print('(Se a placa ja esta atualizada por USB, rode antes com --marcar; ou use --git REF.)')
        nomes = mudados_desde_envio(estado)
    nomes = ordenar(nomes)

    if not nomes:
        print('Nada mudou desde o ultimo envio. Use --todos ou --git REF para forcar.')
        return
    print('%d arquivo(s): %s' % (len(nomes), ', '.join(RENOMEAR.get(n, n) for n in nomes)))

    if not a.sem_checar:
        erros = checar_sintaxe(nomes)
        if erros:
            print('\n'.join(erros))
            sys.exit('Erro de sintaxe: nada foi enviado.')

    if a.simular:
        print('(simulacao: nada foi enviado)')
        return

    try:
        i = info(a.mirim)
        print('Mirim em %s: RAM livre %s B, bateria %s%%' % (a.mirim, i.get('ram_livre'), i.get('bateria_pct')))
    except (urllib.error.URLError, OSError, ValueError) as e:
        sys.exit('Nao consegui falar com o Mirim em %s (%s). O app Web esta aberto e na mesma rede?' % (a.mirim, e))

    falhas = []
    for n in nomes:
        try:
            nome, tam = enviar(a.mirim, n)
            estado[n] = sha1(os.path.join(SYSTEM, n))
            salvar_estado(estado)          # a cada arquivo: se cair no meio, o proximo envio continua dali
            print('  ok  %-14s %6d B' % (nome, tam))
        except (urllib.error.URLError, OSError, ValueError) as e:
            falhas.append(n)
            print('  ERRO %-13s %s' % (n, e))

    if falhas:
        sys.exit('%d falha(s). Rode de novo para reenviar so o que faltou. Nao reiniciei.' % len(falhas))
    if a.reiniciar:
        try:
            reiniciar(a.mirim)
            print('Mirim reiniciando com o codigo novo.')
        except (urllib.error.URLError, OSError) as e:
            print('Enviado, mas nao consegui reiniciar (%s). Aperte RESET na placa.' % e)
    else:
        print('Pronto. Reinicie o Mirim (--reiniciar, RESET ou Config > Reiniciar) para carregar o codigo novo.')


if __name__ == '__main__':
    main()
