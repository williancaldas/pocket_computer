# metricas.py — app "Metricas": uso do Claude Code (tokens, mensagens, sessoes, custo estimado)
#
# Os dados vem do computador: rode no PC  python3 metricas_claude.py --mirim <ip do Mirim>
# (com o app Web aberto). Ele grava /sd/metricas.json; este app so le e desenha.
#
# Telas (setas <- -> trocam):  1 Resumo   2 Tokens por dia   3 Custo por dia   4 Modelos   5 Horas do dia
# R recarrega o arquivo, Esc volta.

import json
import ui, storage, canvas
import painel as P

ARQ = (storage.MOUNT if storage.mounted() else '') + '/metricas.json'
W, H = canvas.W, canvas.H
c = None
TXT, DIM, LARANJA, AZUL, VERDE, AMARELO = P.TXT, P.DIM, P.LARANJA, P.AZUL, P.VERDE, P.AMARELO
ROXO = P.ROXO
LINHA = P.LINHA


def carregar():
    try:
        with open(ARQ) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def k(n):
    """1234 -> '1.2k', 8428956 -> '8.4M'."""
    if n >= 1e9: return '%.1fG' % (n / 1e9)
    if n >= 1e6: return '%.1fM' % (n / 1e6)
    if n >= 1e3: return '%.1fk' % (n / 1e3)
    return str(int(n))


def soma(ds, chave):
    return sum(d[chave] for d in ds)


def custo(v):
    """Custo em blocos grandes: centavos so quando cabem."""
    return '%.1f' % v if v < 100 else '%d' % v


def datas(ds, x, w, y):
    if ds:
        c.text(ds[0]['dia'][5:], x, y, DIM)
        P.direita(ds[-1]['dia'][5:], x + w, y, DIM)


def tela_resumo(m):
    dias = m['dias']
    for i, (rot, n, cor) in enumerate((('HOJE US$', 1, VERDE), ('7 DIAS', 7, P.BRANCO), ('30 DIAS', 30, P.CINZA))):
        x = 8 + i * 104
        c.text(rot, x, 22, DIM)
        P.digitos(custo(soma(dias[-n:], 'custo')), x, 34, cor)
    y = 64
    for i, t in enumerate(('MSGS', 'SESS', 'ENTRADA', 'SAIDA')):
        P.direita(t, 124 + i * 62, y, DIM)
    c.hline(8, y + 10, W - 16, LINHA)
    for rot, n in (('hoje', 1), ('7 dias', 7), ('30 dias', 30)):
        ds = dias[-n:]
        y += 14
        c.text(rot, 8, y, DIM)
        for i, v in enumerate((str(soma(ds, 'msgs')), str(soma(ds, 'sessoes')), k(soma(ds, 'in') + soma(ds, 'cw')), k(soma(ds, 'out')))):
            P.direita(v, 124 + i * 62, y, TXT)
    c.text('CACHE LIDO', 8, 124, DIM)
    c.text(k(soma(dias, 'cr')), 96, 124, TXT)
    P.direita((m['modelos'][0]['modelo'][:20] if m['modelos'] else '-'), W - 8, 124, VERDE)
    ds = dias[-14:]
    mx = max([d['custo'] for d in ds] + [0.01])
    c.text('CUSTO POR DIA', 8, 138, DIM)
    P.direita('max $%.2f' % mx, W - 8, 138, DIM)
    gx, gy, gw, gh = 8, 149, W - 16, 60
    P.quadro(gx, gy, gw, gh)
    bw = (gw - 4) // 14
    for i, d in enumerate(ds):
        h = int(d['custo'] / mx * (gh - 8))
        c.rect(gx + 4 + i * bw, gy + gh - 1 - h, bw - 4, h, VERDE if i == len(ds) - 1 else P.CINZA, True)
    datas(ds, gx, gw, 212)


def barras(ds, chave_a, chave_b, cor_a, cor_b, rot_a, rot_b, titulo, fmt=k):
    c.text(titulo, 8, 20, TXT)
    if rot_a:
        x = W - 8
        for rot, cor in ((rot_b, cor_b), (rot_a, cor_a)):
            P.direita(rot, x, 20, DIM)
            x -= len(rot) * 8 + 12
            c.rect(x, 21, 7, 5, cor, True)
            x -= 10
    gx, gy, gw, gh = 8, 32, W - 16, 130
    P.quadro(gx, gy, gw, gh)
    n = len(ds) or 1
    bw = (gw - 4) // n
    mx = max([d[chave_a] + (d[chave_b] if chave_b else 0) for d in ds] + [0.01])
    for i, d in enumerate(ds):
        ha = int(d[chave_a] / mx * (gh - 16))
        hb = int(d[chave_b] / mx * (gh - 16)) if chave_b else 0
        x = gx + 3 + i * bw
        if hb:
            c.rect(x, gy + gh - 1 - ha - hb, bw - 2, hb, cor_b, True)
        c.rect(x, gy + gh - 1 - ha, bw - 2, ha, cor_a, True)
    c.text('max ' + fmt(mx), gx + 4, gy + 3, DIM)
    datas(ds, gx, gw, gy + gh + 3)


def rodape_numeros(itens):
    """Tres numeros embaixo do grafico: [(rotulo, texto, cor)]."""
    for i, (rot, v, cor) in enumerate(itens):
        x = 8 + i * 104
        c.text(rot, x, 182, DIM)
        c.text(v, x, 196, cor)


def tela_tokens(m):
    ds = m['dias'][-14:]
    barras(ds, 'out', 'in', VERDE, AZUL, 'saida', 'entrada', 'ultimos 14 dias')
    rodape_numeros((('SAIDA', k(soma(ds, 'out')), VERDE), ('ENTRADA', k(soma(ds, 'in') + soma(ds, 'cw')), AZUL),
                    ('CACHE', k(soma(ds, 'cr')), TXT)))


def tela_custo(m):
    ds = m['dias'][-30:]
    barras(ds, 'custo', None, VERDE, VERDE, '', '', 'custo estimado em 30 dias', lambda v: '$%.2f' % v)
    t = soma(ds, 'custo')
    rodape_numeros((('TOTAL', '$%.2f' % t, VERDE), ('MEDIA/DIA', '$%.2f' % (t / 30), TXT)))
    c.text('pela tabela de precos do script', 8, 212, DIM)


def tela_modelos(m):
    cores = (VERDE, AZUL, LARANJA, AMARELO, ROXO, P.CINZA)
    mods = m['modelos'][:6]
    tot = sum(x['out'] for x in mods) or 1
    if not mods:
        c.text('sem dados', 8, 24, DIM)
    for i, x in enumerate(mods):
        y = 22 + i * 33
        c.text(x['modelo'][:24], 8, y, cores[i])
        P.direita('$%.2f' % x['custo'], W - 8, y, TXT)
        P.barra(8, y + 10, 250, x['out'] / tot, cores[i], 5)
        P.direita('%d%%' % (100 * x['out'] / tot + 0.5), W - 8, y + 10, DIM)
        c.text('%d msgs   saida %s' % (x['msgs'], k(x['out'])), 8, y + 18, DIM)


def tela_horas(m):
    hs = m.get('horas', [0] * 24)
    c.text('saida por hora (30 dias)', 8, 20, TXT)
    gx, gy, gw, gh = 8, 32, W - 16, 130
    P.quadro(gx, gy, gw, gh)
    mx = max(hs + [1])
    pico = hs.index(mx) if mx in hs else 0
    bw = (gw - 4) // 24
    for h in range(24):
        hh = int(hs[h] / mx * (gh - 8))
        c.rect(gx + 4 + h * bw, gy + gh - 1 - hh, bw - 2, hh, VERDE if h == pico else P.CINZA, True)
    for h in (0, 6, 12, 18, 23):
        c.text('%02d' % h, gx + min(h * bw, gw - 16), gy + gh + 3, DIM)
    rodape_numeros((('HORA DE PICO', '%02dh' % pico, VERDE), ('', '', TXT), ('TOKENS', k(mx), TXT)))


TELAS = (('Metricas', tela_resumo), ('Tokens por dia', tela_tokens), ('Custo por dia', tela_custo),
         ('Por modelo', tela_modelos), ('Horas do dia', tela_horas))


def run():
    global c
    m = carregar()
    if not m:
        ui.message('Metricas', ['Nao achei /sd/metricas.json.', '', 'No computador, com o app Web do Mirim', 'aberto, rode:',
                                'python3 metricas_claude.py --mirim <ip>', '', 'Ele le ~/.claude e envia o resumo.'])
        return
    c = P.abrir()
    pag = 0
    try:
        while True:
            titulo, fn = TELAS[pag]
            P.moldura(titulo.upper(), '%d/%d' % (pag + 1, len(TELAS)), rodape='<- ->  R  Esc')
            g = m.get('gerado', '?')[:16]
            c.rect(150, 226, W - 150, 12, P.FUNDO, True)            # no lugar da hora: de quando sao os dados
            P.direita(g, W - 6, 229, DIM)
            try:
                fn(m)
            except Exception as e:
                c.text('erro: ' + str(e)[:34], 8, 40, LARANJA)
            c.show()
            k_ = ui.getkey()
            if k_ == 'esc':
                return
            if k_ in ('right', 'down', 'enter'):
                pag = (pag + 1) % len(TELAS)
            elif k_ in ('left', 'up'):
                pag = (pag - 1) % len(TELAS)
            elif k_ in ('r', 'R'):
                m = carregar() or m
    finally:
        c = None
        P.soltar()
