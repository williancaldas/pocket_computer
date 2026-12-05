# metricas.py — app "Metricas": uso do Claude Code (tokens, mensagens, sessoes, custo estimado)
#
# Os dados vem do computador: rode no PC  python3 metricas_claude.py --mirim <ip do Mirim>
# (com o app Web aberto). Ele grava /sd/metricas.json; este app so le e desenha.
#
# Telas (setas <- -> trocam):  1 Resumo   2 Tokens por dia   3 Custo por dia   4 Modelos   5 Horas do dia
# R recarrega o arquivo, Esc volta.

import json, time
import ui, storage, canvas

ARQ = (storage.MOUNT if storage.mounted() else '') + '/metricas.json'
W, H = canvas.W, canvas.H
c = None
FUNDO = canvas.rgb(14, 14, 20)
TXT = canvas.rgb(235, 235, 240)
DIM = canvas.rgb(130, 135, 150)
LARANJA = canvas.rgb(217, 119, 66)        # cor "Claude"
AZUL = canvas.rgb(80, 160, 255)
VERDE = canvas.rgb(60, 200, 120)
AMARELO = canvas.rgb(250, 200, 60)
ROXO = canvas.rgb(170, 120, 255)
LINHA = canvas.rgb(50, 54, 66)
BARRA = canvas.rgb(30, 32, 44)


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


def topo(titulo, pagina, total, gerado):
    c.rect(0, 0, W, 20, BARRA, True)
    c.text(titulo, 8, 6, LARANJA)
    c.text('%d/%d' % (pagina, total), W - 40, 6, DIM)
    c.text('dados de ' + gerado, 8, H - 10, DIM)
    c.text('<- -> R Esc', W - 8 - 11 * 8, H - 10, DIM)


def soma(ds, chave):
    return sum(d[chave] for d in ds)


def tela_resumo(m):
    dias = m['dias']
    y = 30
    c.text('periodo   msgs  sess  entrada   saida   custo', 8, y, DIM); y += 12
    c.hline(8, y - 2, W - 16, LINHA)
    for rot, n, cor in (('hoje', 1, VERDE), ('7 dias', 7, AZUL), ('30 dias', 30, LARANJA)):
        ds = dias[-n:]
        c.text('%-8s %5d %5d %8s %7s $%6.2f' % (rot, soma(ds, 'msgs'), soma(ds, 'sessoes'),
                                                  k(soma(ds, 'in') + soma(ds, 'cw')), k(soma(ds, 'out')), soma(ds, 'custo')), 8, y, cor)
        y += 12
    y += 6
    c.text('cache lido (30 dias): ' + k(soma(dias, 'cr')), 8, y, DIM); y += 12
    c.text('modelo mais usado: ' + (m['modelos'][0]['modelo'][:20] if m['modelos'] else '-'), 8, y, DIM); y += 16
    # mini grafico de custo dos ultimos 14 dias
    c.text('custo por dia (14 dias)', 8, y, TXT); y += 10
    ds = dias[-14:]
    mx = max([d['custo'] for d in ds] + [0.01])
    gx, gw, gh = 8, W - 16, 60
    c.rect(gx, y, gw, gh, BARRA, True)
    bw = gw // 14
    for i, d in enumerate(ds):
        h = int(d['custo'] / mx * (gh - 4))
        c.rect(gx + i * bw + 2, y + gh - h, bw - 4, h, LARANJA if i == 13 else AZUL, True)
    c.text('max $%.2f' % mx, gx + gw - 11 * 8, y + 2, DIM)
    c.text(ds[0]['dia'][5:], gx, y + gh + 2, DIM); c.text(ds[-1]['dia'][5:], gx + gw - 40, y + gh + 2, DIM)


def barras(ds, chave_a, chave_b, cor_a, cor_b, rot_a, rot_b, y, titulo, fmt=k):
    c.text(titulo, 8, y, TXT)
    if rot_a:
        c.rect(W - 8 - 9 * 8, y, 7, 7, cor_a, True); c.text(rot_a, W - 8 - 8 * 8, y, DIM)
        c.rect(W - 8 - 20 * 8, y, 7, 7, cor_b, True); c.text(rot_b, W - 8 - 19 * 8, y, DIM)
    y += 12
    gx, gw, gh = 8, W - 16, 120
    c.rect(gx, y, gw, gh, BARRA, True)
    n = len(ds)
    bw = gw // n
    mx = max([d[chave_a] + (d[chave_b] if chave_b else 0) for d in ds] + [1])
    for i, d in enumerate(ds):
        ha = int(d[chave_a] / mx * (gh - 4))
        hb = int(d[chave_b] / mx * (gh - 4)) if chave_b else 0
        x = gx + i * bw + 1
        c.rect(x, y + gh - ha - hb, bw - 2, hb, cor_b, True) if hb else None
        c.rect(x, y + gh - ha, bw - 2, ha, cor_a, True)
    c.text('max ' + fmt(mx), gx + 4, y + 2, DIM)
    c.text(ds[0]['dia'][5:], gx, y + gh + 2, DIM)
    c.text(ds[-1]['dia'][5:], gx + gw - 40, y + gh + 2, DIM)
    return y + gh + 14


def tela_tokens(m):
    ds = m['dias'][-14:]
    y = barras(ds, 'out', 'in', LARANJA, AZUL, 'saida', 'entrada', 28, 'tokens/dia')
    c.text('14 dias: saida %s  entrada %s  cache %s' % (k(soma(ds, 'out')), k(soma(ds, 'in') + soma(ds, 'cw')), k(soma(ds, 'cr'))), 8, y + 4, DIM)


def tela_custo(m):
    ds = m['dias'][-30:]
    y = barras(ds, 'custo', None, VERDE, VERDE, '', '', 28, 'custo estimado por dia (30 dias)', lambda v: '$%.2f' % v)
    c.text('total 30 dias: $%.2f   media/dia: $%.2f' % (soma(ds, 'custo'), soma(ds, 'custo') / 30), 8, y + 4, DIM)
    c.text('(estimativa pela tabela de precos do script)', 8, y + 16, DIM)


def tela_modelos(m):
    y = 30
    c.text('modelo              msgs    saida   custo', 8, y, DIM); y += 12
    c.hline(8, y - 2, W - 16, LINHA)
    cores = (LARANJA, AZUL, VERDE, AMARELO, ROXO)
    mods = m['modelos'][:6]
    tot = sum(x['out'] for x in mods) or 1
    for i, x in enumerate(mods):
        cor = cores[i % len(cores)]
        c.text('%-18s %5d %8s $%6.2f' % (x['modelo'][:18], x['msgs'], k(x['out']), x['custo']), 8, y, cor); y += 12
    y += 8
    c.text('participacao na saida:', 8, y, TXT); y += 12
    x0 = 8
    for i, x in enumerate(mods):
        w = int((W - 16) * x['out'] / tot)
        c.rect(x0, y, w, 14, cores[i % len(cores)], True); x0 += w
    if not mods:
        c.text('sem dados', 8, y, DIM)


def tela_horas(m):
    hs = m.get('horas', [0] * 24)
    c.text('tokens de saida por hora do dia (30 dias)', 8, 28, TXT)
    gx, gy, gw, gh = 8, 44, W - 16, 120
    c.rect(gx, gy, gw, gh, BARRA, True)
    mx = max(hs + [1]); bw = gw // 24
    for h in range(24):
        hh = int(hs[h] / mx * (gh - 4))
        c.rect(gx + h * bw + 1, gy + gh - hh, bw - 2, hh, ROXO, True)
    for h in (0, 6, 12, 18, 23):
        c.text('%02d' % h, gx + h * bw, gy + gh + 2, DIM)
    pico = hs.index(mx) if mx else 0
    c.text('hora de pico: %02dh (%s tokens)' % (pico, k(mx)), 8, gy + gh + 16, DIM)


TELAS = (('Metricas Claude Code', tela_resumo), ('Tokens por dia', tela_tokens), ('Custo por dia', tela_custo),
         ('Por modelo', tela_modelos), ('Horas do dia', tela_horas))


def run():
    global c
    m = carregar()
    if not m:
        ui.message('Metricas', ['Nao achei /sd/metricas.json.', '', 'No computador, com o app Web do Mirim', 'aberto, rode:',
                                'python3 metricas_claude.py --mirim <ip>', '', 'Ele le ~/.claude e envia o resumo.'])
        return
    c = canvas.Canvas()
    pag = 0
    try:
        while True:
            c.fill(FUNDO)
            titulo, fn = TELAS[pag]
            topo(titulo, pag + 1, len(TELAS), m.get('gerado', '?'))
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