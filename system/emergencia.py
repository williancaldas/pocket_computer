# emergencia.py — app "SOS DF": emergencia, alertas da cidade e seguranca publica de Brasilia
#
#   Perto de mim        UPA, hospital, delegacia, bombeiros... com distancia, direcao e rota pelo GPS
#   Telefones           190, 192, 193...
#   Alertas da cidade   avisos do INMET, qualidade do ar, UV, dengue e reservatorios (Wi-Fi; guarda o ultimo)
#   Minha regiao        ocorrencias registradas pela SSP-DF, por mes, comparadas com o ano anterior
# Tudo menos os alertas funciona sem internet, com os arquivos de /sd/emergencia (ver emergencia_dados.py).
# Os telefones nao dependem de nenhum arquivo.

import json, math, time
from array import array
import ui, storage, espera
import painel as P
import emergencia_dados as D

SOS = 'SOS DF'
QX, QY, QW, QH = 8, 28, 194, 132                       # quadro da esquerda
PONTOS = ('N', 'NE', 'L', 'SE', 'S', 'SO', 'O', 'NO')
MESES = 'JFMAMJJASOND'
# filtros do "perto de mim": (nome, tipos, so os que abrem 24 h)
FILTROS = (('URGENCIA', ('upa', 'hosp'), True), ('UPA', ('upa',), False), ('HOSPITAL', ('hosp',), False),
           ('DELEGACIA', ('dp',), False), ('BOMBEIROS', ('bomb',), False), ('POLICIA MIL.', ('pm',), False),
           ('POSTO SAUDE', ('ubs',), False), ('SAUDE MENTAL', ('caps',), False))
CORES = {'upa': P.VERDE, 'hosp': P.VERDE, 'ubs': P.VERDE, 'caps': P.VERDE, 'dp': P.AZUL, 'pm': P.AZUL, 'bomb': P.LARANJA}

_locais = [None]
_alertas = [None]
_onde = [None]                                         # (nome, lat, lon): vale ate sair do app


def agora():
    import tarefas
    return tarefas.agora()


def agora_txt():
    return '%04d-%02d-%02d %02d:%02d' % tuple(agora()[:5])


def locais():
    if _locais[0] is None:
        _locais[0] = (D.ler('locais.json') or {}).get('locais') or []
    return _locais[0]


def alertas():
    if _alertas[0] is None:
        _alertas[0] = D.ler('alertas.json') or {}
    return _alertas[0]


def cfg_ler():
    return D.ler('cfg.json') or {}


def cfg_salvar(**k):
    d = cfg_ler()
    d.update(k)
    try:
        D.gravar('cfg.json', d)
    except OSError:
        pass                                           # sem cartao: so nao lembra da escolha


def ponto_cardeal(g):
    return PONTOS[int((g + 22.5) // 45) % 8]


def horas_desde(quando):
    """Horas desde 'AAAA-MM-DD HH:MM' (hora local), ou None se nao da para saber."""
    t = agora()
    if not quando or t[0] < 2024:
        return None
    a, m, d, h, mi = int(quando[:4]), int(quando[5:7]), int(quando[8:10]), int(quando[11:13]), int(quando[14:16])
    s = time.mktime((t[0], t[1], t[2], t[3], t[4], 0, 0, 0)) - time.mktime((a, m, d, h, mi, 0, 0, 0))
    return s / 3600


def idade(quando):
    """'ha 5 min' e se ainda esta novo (ate 12 h)."""
    h = horas_desde(quando)
    if h is None:
        return ('nunca' if not quando else quando[8:10] + '/' + quando[5:7]), False
    if h < 1:
        return 'ha %d min' % max(0, int(h * 60)), True
    return ('ha %d h' % h if h < 48 else 'ha %d dias' % (h / 24)), h <= 12


def sem_dados(oque, arq):
    P.aviso(SOS, ['Faltam os dados: ' + oque, 'Copie ' + arq + ' para /sd/emergencia, no cartao ou pelo app Web, aba Arquivos.',
                  '', 'O arquivo vem pronto na pasta sd/emergencia do projeto.'])


# ---------------- onde estou ----------------
def esperar_gps():
    """(lat, lon) do GPS, None (Esc) ou 'lista' (Enter: escolher a regiao)."""
    import gps
    try:
        g = gps.GPS(None, gps.ler_cfg())
    except Exception as e:
        P.aviso(SOS, ['Nao abri o GPS', str(e), '', 'Escolha a regiao na lista.'])
        return 'lista'
    t0 = time.ticks_ms()
    ult = -1
    try:
        while True:
            if ui.key_available():
                k = ui.getkey()
                if k == 'esc':
                    return None
                if k == 'enter':
                    return 'lista'
            g.atualizar()
            if g.fix and g.lat is not None:
                return g.lat, g.lon
            s = time.ticks_diff(time.ticks_ms(), t0) // 1000
            if s != ult:
                ult = s
                P.moldura(SOS, 'BUSCANDO SAT', P.LARANJA, 'Enter escolhe a regiao  Esc volta')
                P.espacado('GPS', 8, 18, P.TXT)
                P.quadro(8, 28, P.W - 16, 132)
                P.texto('esperando os satelites', 72, 70, P.TXT)
                P.texto('precisa de ceu aberto' if g.bytes else 'nada chega do modulo: ele esta ligado?', 8 + (38 - (21 if g.bytes else 38)) * 4,
                        88, P.DIM if g.bytes else P.LARANJA, 38)
                P.texto('SEGUNDOS', 8, 168, P.DIM)
                P.texto('SATELITES', 140, 168, P.DIM)
                P.digitos('%03d' % min(s, 999), 8, 180, P.VERDE)
                P.digitos('%02d' % g.sats, 140, 180, P.BRANCO)
                P.barra(8, 212, P.W - 16, s / 120, P.VERDE)
                P.mostra()
            time.sleep_ms(50)
    finally:
        g.fechar()


def onde(trocar=False):
    """Posicao de partida (nome, lat, lon), perguntando na primeira vez."""
    if _onde[0] and not trocar:
        return _onde[0]
    from onibus_dados import REGIOES
    ult = None
    try:
        with open('/gps.json') as f:                   # sem carregar o app GPS inteiro so para isto
            ult = json.load(f).get('ult_pos')
    except (OSError, ValueError, AttributeError):
        pass
    nomes = [r for r in REGIOES if r[1] > -16.1 and r[0] != 'Formosa']
    nomes.sort(key=lambda r: r[0])
    itens = ['> Usar o GPS agora'] + (['> Ultima posicao do GPS'] if ult else []) + [r[0] for r in nomes]
    n0 = len(itens) - len(nomes)
    ante = cfg_ler().get('onde')
    sel = 0
    for i, r in enumerate(nomes):
        if r[0] == ante:
            sel = n0 + i
    while True:
        k = P.lista(SOS, itens, sel, 'Onde voce esta?')
        if k is None:
            return None
        if k >= n0:
            _onde[0] = tuple(nomes[k - n0])
            cfg_salvar(onde=_onde[0][0])
        elif k == 1:
            _onde[0] = ('ultima do GPS', ult[0], ult[1])
        else:
            p = esperar_gps()
            if p is None:
                return None
            if p == 'lista':
                sel = n0
                continue
            _onde[0] = ('GPS', p[0], p[1])
        return _onde[0]


# ---------------- perto de mim ----------------
def radar(ls, sel, lat, lon):
    """Os lugares em volta, com o norte para cima e voce no meio."""
    c = P.c
    P.quadro(QX, QY, QW, QH)
    cx, cy, raio = QX + QW // 2, QY + QH // 2, QH // 2 - 8
    longe = ls[-1][0] if ls else 1000
    esc = 0
    for esc in (200, 500, 1000, 2000, 5000, 10000, 20000, 50000):
        if esc >= longe:
            break
    for r in (raio, raio // 2):
        c.ellipse(cx, cy, r, r, P.LINHA)
    P.texto('N', cx - 4, QY + 2, P.LARANJA)
    P.texto(D.fmt_dist(esc), QX + 4, QY + QH - 11, P.DIM)
    pts = []
    for m, l in ls:
        a = math.radians(D.rumo(lat, lon, l[5], l[6]))
        r = min(1.0, m / esc) * raio
        pts.append((int(cx + r * math.sin(a)), int(cy - r * math.cos(a)), CORES[l[0]]))
    if pts:
        c.line(cx, cy, pts[sel][0], pts[sel][1], P.VERDE_ESC)
    for i, (x, y, cor) in enumerate(pts):
        if i != sel:
            c.ellipse(x, y, 2, 2, cor, True)
    if pts:
        x, y, cor = pts[sel]
        c.ellipse(x, y, 5, 5, P.BRANCO)
        c.ellipse(x, y, 3, 3, cor, True)
    c.ellipse(cx, cy, 2, 2, P.BRANCO, True)


def grande_dist(m, x, y, cor):
    s = '%d' % (m // 10 * 10) if m < 1000 else '%.1f' % (m / 1000)
    fim = P.digitos(s, x, y, cor)
    P.texto('m' if m < 1000 else 'km', fim + 2, y + 12, P.DIM)


def perto_de_mim():
    if not locais():
        return sem_dados('os locais de emergencia', 'locais.json')
    o = onde()
    if not o:
        return
    f = sel = 0
    ls = None
    while True:
        if ls is None:
            ls = D.perto(locais(), o[1], o[2], FILTROS[f][1], 8, FILTROS[f][2])
            sel = 0
        P.moldura(SOS, o[0][:16].upper(), rodape='<> tipo  Enter abre  O onde  Esc')
        P.espacado('PERTO', 8, 18, P.TXT)
        P.direita('< ' + FILTROS[f][0] + ' >', QX + QW, 18, P.VERDE)
        radar(ls, sel, o[1], o[2])
        P.texto('MAIS PERTO', P.DX, 18, P.DIM)
        for i, (m, l) in enumerate(ls):
            y = 30 + i * 24
            cor = P.VERDE if i == sel else P.DIM
            P.texto(('>' if i == sel else ' ') + curto(l), P.DX - 8, y, P.VERDE if i == sel else P.TXT, 14)
            P.direita(D.fmt_dist(m), P.W - 6, y + 10, cor)
            P.barra(P.DX, y + 13, 36, m / (ls[-1][0] or 1), cor)
        if ls:
            m, l = ls[sel]
            for i, t in enumerate(P.quebrar(l[1], 24, 2)):
                P.texto(t, 8, 166 + i * 10, P.BRANCO)
            grande_dist(m, 8, 192, P.VERDE)
            P.direita(ponto_cardeal(D.rumo(o[1], o[2], l[5], l[6])) + ' linha reta', QX + QW, 190, P.DIM)
            P.direita(('24 H  ' if l[7] else '') + rede(l), QX + QW, 204, P.LARANJA)
        P.mostra()
        k = ui.getkey()
        if k == 'esc':
            return
        if k in ('left', 'right'):
            f = (f + (1 if k == 'right' else -1)) % len(FILTROS)
            ls = None
        elif k == 'up' and ls:
            sel = (sel - 1) % len(ls)
        elif k == 'down' and ls:
            sel = (sel + 1) % len(ls)
        elif k in ('o', 'O'):
            o = onde(True) or o
            ls = None
        elif k == 'enter' and ls:
            detalhe(ls[sel][1], o)


def curto(l):
    """Nome que cabe em 12 letras: 'HRAN - Hospital...' -> 'HRAN', 'Hospital Santa Luzia' -> 'Santa Luzia'."""
    n = l[1]
    if n.startswith('Bombeiros - ') or n.startswith('PM - '):
        return n.split(' - ')[1]
    if ' - ' in n:
        return n.split(' - ')[0]
    for p in ('Hospital de ', 'Hospital ', 'UPA ', 'UBS '):
        if n.startswith(p) and len(n) > 12:
            return n[len(p):]
    return n.replace('Delegacia (DP)', 'DP')


def rede(l):
    return 'PRIVADO' if l[8] == 'particular' else l[8].upper()


def detalhe(l, o):
    acoes = ('SEGUIR SETA', 'ROTA NO MAPA', 'MARCAR PONTO')
    sel = 0
    while True:
        m = D.distancia(o[1], o[2], l[5], l[6])
        P.moldura(SOS, '24 HORAS' if l[7] else '', P.LARANJA)
        P.texto(dict(D.TIPOS)[l[0]].upper(), 8, 18, P.TXT, 24)
        P.quadro(QX, QY, QW, QH, False)
        y = P.paragrafo(l[1], 16, 36, P.VERDE, 22, 3)
        y = P.paragrafo(l[2] or 'sem endereco no cadastro', 16, y + 4, P.TXT if l[2] else P.DIM, 22, 3)
        P.paragrafo(l[3], 16, y, P.DIM, 22, 2)
        P.texto('TELEFONE (61)' if l[4] else 'TELEFONE', 16, 124, P.DIM)
        if l[4]:
            P.digitos(l[4], 16, 137, P.BRANCO, 3)
        else:
            P.texto('nao tem no cadastro', 16, 138, P.DIM)
        P.texto('DISTANCIA', 8, 168, P.DIM)
        grande_dist(m, 8, 180, P.VERDE)
        P.texto('DIRECAO', 124, 168, P.DIM)
        r = D.rumo(o[1], o[2], l[5], l[6])
        P.texto('%s %03d' % (ponto_cardeal(r), int(r)), 124, 180, P.TXT)
        P.texto('linha reta de: ' + o[0], 8, 209, P.DIM, 25)
        P.texto('O QUE FAZER', P.DX, 18, P.DIM)
        for i, a in enumerate(acoes):
            if i == sel:
                P.c.rect(P.DX - 6, 30 + i * 18, 108, 15, P.SEL, True)
                P.c.rect(P.DX - 6, 30 + i * 18, 3, 15, P.VERDE, True)
            P.texto(a, P.DX, 34 + i * 18, P.VERDE if i == sel else P.TXT)
        y = 98
        for rot, val, cor in (('ABRE', '24 HORAS' if l[7] else 'CONFIRME', P.VERDE if l[7] else P.AMARELO),
                              ('REDE', rede(l) or '--', P.TXT)):
            if rot == 'REDE' and l[0] not in D.SAUDE:
                continue
            P.texto(rot, P.DX, y, P.DIM)
            P.direita(val, P.W - 6, y, cor)
            y += 12
        if l[9]:
            y = P.paragrafo('Posicao aproximada: ligue antes de ir', P.DX, y + 6, P.AMARELO, 13)
        if l[0] in ('upa', 'hosp'):
            P.paragrafo('Caso grave: 192 ou 193', P.DX, 190, P.LARANJA, 13)
        elif l[0] in ('dp', 'pm'):
            P.paragrafo('Perigo agora: 190', P.DX, 190, P.LARANJA, 13)
        elif l[0] == 'bomb':
            P.paragrafo('Emergencia: 193', P.DX, 190, P.LARANJA, 13)
        elif l[0] == 'caps':
            P.paragrafo('Apoio 24 h: CVV 188', P.DX, 190, P.LARANJA, 13)
        P.mostra()
        k = ui.getkey()
        if k == 'esc':
            return
        if k == 'up':
            sel = (sel - 1) % len(acoes)
        elif k == 'down':
            sel = (sel + 1) % len(acoes)
        elif k == 'enter':
            (seguir, rota, marcar)[sel](l, o)


def marcar(l, o):
    import gps
    pts = gps.ler_pontos()
    if any([p.get('nome') == l[1][:24] for p in pts]):
        return P.aviso(SOS, ['Ja esta nos pontos do GPS', l[1]], P.VERDE)
    pts.append({'nome': l[1][:24], 'lat': l[5], 'lon': l[6], 'mapa': ''})
    try:
        gps.salvar_pontos(pts)
        P.aviso(SOS, ['Ponto salvo no app Rotas', l[1]], P.VERDE)
    except OSError as e:
        P.aviso(SOS, ['Nao salvou o ponto', str(e)], P.VERMELHO)


def grafo_novo(arq):
    try:
        with open(arq, 'rb') as f:
            return f.read(8) == b'MIRIGRA2'            # os mapas antigos abrem, mas nao calculam rota
    except OSError:
        return False


def rota(l, o):
    """Abre o mapa do GPS com a rota ate la, se algum mapa baixado cobrir o lugar."""
    import gps, mapas
    pst = gps.pasta()
    mps = mapas.lista(pst)[0] if pst else []
    cfg = dict(gps.ler_cfg())
    bons = []
    for m in mps:
        ct = m.get('centro')
        if ct and m.get('tem_grafo') and D.distancia(ct[0], ct[1], l[5], l[6]) < m.get('raio_m', 2000) and \
                D.distancia(ct[0], ct[1], o[1], o[2]) < m.get('raio_m', 2000) and grafo_novo(pst + '/' + m['nome'] + '.gra'):
            bons.append((m['nome'] != cfg.get('mapa'), m.get('raio_m', 2000), m['nome']))    # o que ja esta em uso, ou o menor
    if not bons:
        return P.aviso(SOS, ['Nenhum mapa baixado cobre este caminho', 'Os mapas do GPS pegam ate 4 km em volta do centro.', '',
                             'Use "Seguir seta": ela aponta a direcao e nao precisa de mapa.'])
    cfg['mapa'], cfg['rota'] = min(bons)[2], ''
    espera.abrir(SOS, 'Abrindo o mapa ' + cfg['mapa'])
    P.soltar()
    g = None
    try:
        mapa, _ = gps.carregar(cfg)
        gps.NOME_MAPA = cfg['mapa']
        g = gps.GPS(mapa.proj, cfg)
        gps.preparar(g, cfg, mapa)
        gps.navegar(g, mapa, None, cfg, destino=(l[1], l[5], l[6]))
    except MemoryError:
        P.aviso(SOS, ['Sem memoria para o mapa', 'Use "Seguir seta".'], P.VERMELHO)
    except Exception as e:
        P.aviso(SOS, ['O mapa nao abriu', str(e), '', 'Use "Seguir seta".'], P.VERMELHO)
    finally:
        gps.c = gps.mfb = None                         # o Canvas do GPS: 150 KB


def flecha(cx, cy, g, cor, t=44):
    a = math.radians(g)
    sa, ca = math.sin(a), math.cos(a)
    pts = array('h')
    for x, y in ((0, -t), (t * 0.62, t * 0.7), (0, t * 0.36), (-t * 0.62, t * 0.7)):
        pts.append(int(cx + x * ca - y * sa))
        pts.append(int(cy + x * sa + y * ca))
    P.c.poly(0, 0, pts, cor, True)


def seguir(l, o):
    """Seta para o lugar: andando, aponta em relacao a frente; parado, com o norte para cima."""
    import gps
    g = bus = None
    erro = ''
    try:
        cfg = gps.ler_cfg()
        g = gps.GPS(None, cfg)
        try:
            import bussola
            bus = bussola.abrir(cfg)
        except Exception:
            bus = None
    except Exception as e:
        erro = str(e)
    lat, lon = o[1], o[2]
    visto = None                                       # quando veio a ultima posicao boa
    t_tela = None
    inicio = None
    try:
        while True:
            if ui.key_available() and ui.getkey() == 'esc':
                return
            rb = None
            if g:
                g.atualizar()
                if g.fix and g.lat is not None:
                    lat, lon = g.lat, g.lon
                    if visto is None:
                        inicio = D.distancia(lat, lon, l[5], l[6])
                    visto = time.ticks_ms()
                    _onde[0] = ('GPS', lat, lon)
            if bus:
                rb = bus.ler()
            t = time.ticks_ms()
            if t_tela is None or time.ticks_diff(t, t_tela) > 500:
                t_tela = t
                vivo = visto is not None and time.ticks_diff(t, visto) < 5000
                m = D.distancia(lat, lon, l[5], l[6])
                r = D.rumo(lat, lon, l[5], l[6])
                frente = rb
                if vivo and g.vel > 5:
                    frente = g.rumo
                P.moldura(SOS, 'GPS  %d SAT' % g.sats if vivo else 'SEM GPS' if erro else 'BUSCANDO SAT',
                          P.VERDE if vivo else P.LARANJA, 'Esc volta')
                P.espacado('SETA', 8, 18, P.TXT)
                P.direita('FRENTE P/ CIMA' if frente is not None else 'NORTE P/ CIMA', QX + QW, 18,
                          P.VERDE if frente is not None else P.LARANJA)
                P.quadro(QX, QY, QW, QH)
                cor = P.DIM if not vivo else P.LARANJA if m < 100 else P.VERDE
                if vivo and m < 30:
                    P.texto('CHEGOU', QX + QW // 2 - 24, QY + QH // 2 - 4, P.VERDE)
                else:
                    flecha(QX + QW // 2, QY + QH // 2, r - (frente or 0), cor)
                P.texto('DISTANCIA', 8, 168, P.DIM)
                grande_dist(m, 8, 180, cor)
                P.texto('KM/H', 140, 168, P.DIM)
                P.digitos('%2d' % min(99, int(g.vel + 0.5)) if vivo else '--', 140, 180, P.BRANCO)
                if inicio:
                    P.barra(8, 212, QW, 1 - m / inicio, P.VERDE)
                y = P.paragrafo(l[1], P.DX, 18, P.VERDE, 13, 5)
                y = P.paragrafo(l[2], P.DX, y + 6, P.TXT, 13, 6)
                P.texto('DIRECAO', P.DX, 146, P.DIM)
                P.texto('%s %03d' % (ponto_cardeal(r), int(r)), P.DX, 157, P.TXT)
                P.paragrafo('Linha reta: olhe as ruas', P.DX, 176, P.DIM, 13)
                if not vivo:
                    P.paragrafo('de: ' + o[0], P.DX, 202, P.LARANJA, 13, 2)
                P.mostra()
            time.sleep_ms(60)
    finally:
        if g:
            g.fechar()


# ---------------- telefones ----------------
def telefones():
    sel = 0
    while True:
        n, nome, det = D.TELEFONES[sel]
        P.moldura(SOS, 'GRATIS 24 H' if n in ('190', '192', '193', '180', '188', '100') else '', rodape='setas  Esc volta')
        P.espacado('TELEFONES', 8, 18, P.TXT)
        P.quadro(QX, QY, QW, QH)
        for i, (a, b, _) in enumerate(D.TELEFONES):
            y = 33 + i * 14
            if i == sel:
                P.c.rect(QX + 2, y - 2, QW - 4, 12, P.SEL, True)
            P.texto(a, 16, y, P.LARANJA if i == sel else P.AMARELO)
            P.texto(b, 48, y, P.VERDE if i == sel else P.TXT, 18)
        P.digitos(n, 8, 170, P.VERDE, 9)
        P.texto('LIGUE DO', 126, 176, P.DIM)
        P.texto('CELULAR', 126, 188, P.DIM)
        y = P.paragrafo(nome, P.DX, 34, P.BRANCO, 13)
        y = P.paragrafo(det, P.DX, y + 8, P.TXT, 13)
        P.texto('AO LIGAR DIGA', P.DX, 124, P.DIM)
        for i, t in enumerate(('o endereco', 'o que houve', 'quem precisa', 'seu nome')):
            P.texto(t, P.DX, 138 + i * 11, P.TXT)
        P.mostra()
        k = ui.getkey()
        if k == 'esc':
            return
        if k == 'up':
            sel = (sel - 1) % len(D.TELEFONES)
        elif k == 'down':
            sel = (sel + 1) % len(D.TELEFONES)


# ---------------- alertas da cidade ----------------
def cor_aviso(sev):
    s = sev.lower()
    return P.VERMELHO if 'grande' in s else P.AMARELO if 'potencial' in s else P.LARANJA


def resumo_alertas(al, y=30):
    """Coluna da direita: ar, UV, dengue e avisos, com barras."""
    X = P.DX
    ar, dg = al.get('ar'), al.get('dengue')
    ls = []
    if ar and idade(al.get('ar_em'))[1]:
        t, g = D.faixa_ar(ar['aqi'])
        ls.append(('AR', '%d' % ar['aqi'], ar['aqi'] / 200, g, t))
        t, g = D.faixa_uv(ar['uv_max'])
        ls.append(('UV MAX', '%.0f' % ar['uv_max'], ar['uv_max'] / 12, g, t))
    else:
        ls += [('AR', '--', 0, 0, ''), ('UV MAX', '--', 0, 0, '')]
    if dg:
        ls.append(('DENGUE', '%d' % dg['casos'][0], dg['nivel'] / 4, dg['nivel'] - 1, 'nivel ' + D.NIVEL_DENGUE.get(dg['nivel'], '?')))
    else:
        ls.append(('DENGUE', '--', 0, 0, ''))
    for rot, val, fr, g, t in ls:
        cor = P.GRAVIDADE[max(0, min(3, g))] if val != '--' else P.DIM
        P.texto(rot, X, y, P.DIM)
        P.direita(val, P.W - 6, y, cor)
        P.barra(X, y + 11, P.DL, fr, cor)
        P.texto(t, X, y + 17, cor, 13)
        y += 33
    ha = horas_desde(al.get('agua_em'))
    agua = al['agua']['res'] if al.get('agua') and ha is not None and ha < 72 else ()     # muda devagar: vale 3 dias
    for i, r in enumerate([r for r in agua if r[1] is not None][:2]):
        P.texto(('DESCOB.', 'S.MARIA')[r[0] != 'DESCOBERTO'], X, 198 + i * 12, P.DIM)
        P.direita(pct(r[1]), P.W - 6, 198 + i * 12, P.AZUL)
    P.texto('AVISOS INMET', X, y, P.DIM)
    txt_id, novo = idade(al.get('avisos_em'))
    if not novo:                                       # dado velho nunca vira "sem avisos"
        P.paragrafo('sem dados novos: atualize' if al else 'ainda nao baixou', X, y + 12, P.LARANJA, 13)
        return
    av = D.avisos_validos(al, agora_txt())
    if not av:
        P.texto('nenhum', X, y + 12, P.VERDE)
        return
    for a in av[:2]:
        P.texto(a[0], X, y + 12, cor_aviso(a[1]), 13)
        P.texto(quando(a), X, y + 22, P.TXT, 13)
        y += 24


def quando(a):
    """'ate 23:59' ou 'sab 19 00:00'."""
    h = agora_txt()
    if a[2] <= h:
        return 'ate ' + (a[3][11:16] if a[3][:10] == h[:10] else a[3][8:10] + '/' + a[3][5:7])
    return 'de ' + a[2][8:10] + '/' + a[2][5:7] + ' ' + a[2][11:13] + 'h'


def atualizar_alertas():
    an = espera.abrir(SOS, 'Ligando o Wi-Fi', 'Esc cancela a conexao')
    e = conectar(an)
    if e:
        P.aviso(SOS, ['Sem internet', e, '', 'Salve uma rede no app Web ou o hotspot do celular no GPS.'])
        return False
    n = [0]

    def av(rot):
        if 'falhou' in rot:
            return an.feito(rot, False)
        an('baixando ' + rot, n[0] / 4)
        n[0] += 1
    try:
        al, erros = D.atualizar_alertas(agora(), av)
        _alertas[0] = al
    except OSError as ex:
        erros = ['cartao SD: %s' % ex]
    finally:
        desligar()
    if erros:
        P.aviso(SOS, ['Nem tudo atualizou'] + erros + ['', 'O que falhou continua com a data antiga.'])
    return len(erros) < 4


def conectar(an):
    import gps, gps_online
    if not storage.mounted():
        return 'sem cartao SD para guardar'
    try:
        return '' if gps_online.conectado() else gps_online.rede(gps.ler_cfg(), an)
    except Exception as e:
        return str(e) or 'falhou'


def desligar():
    try:
        import gps_online
        gps_online.desligar()
    except Exception:
        pass


NOME_PAG = {'aviso': 'AVISO', 'nada': 'AVISO', 'ar': 'AR', 'agua': 'AGUA', 'dengue': 'DENGUE'}


def nivel_agua():
    tela_alertas('agua')


def tela_alertas(abre=None):
    """abre = pagina em que comeca ('agua'); sem ela, a primeira."""
    if not alertas() or not idade(alertas().get('agua_em' if abre == 'agua' else 'avisos_em'))[1]:
        atualizar_alertas()
    pag = rol = 0
    while True:
        al = alertas()
        av = D.avisos_validos(al, agora_txt())
        novo = idade(al.get('avisos_em'))[1]
        pags = [('aviso', a) for a in av] or [('nada', None)]
        pags += [('ar', None), ('agua', None), ('dengue', None)]
        if abre:
            pag = [t for t, _ in pags].index(abre)
            abre = None
        pag %= len(pags)
        tp, a = pags[pag]
        fonte = {'ar': 'ar_em', 'dengue': 'dengue_em', 'agua': 'agua_em'}.get(tp, 'avisos_em')
        tid, nv = idade(al.get(fonte))
        P.moldura(SOS, tid.upper(), P.VERDE if nv else P.LARANJA, '<> pagina  R atualiza  Esc volta')
        P.espacado('ALERTAS', 8, 18, P.TXT)
        P.direita('<%s %d/%d>' % (NOME_PAG[tp], pag + 1, len(pags)), QX + QW, 18, P.VERDE)
        P.quadro(QX, QY, QW, QH, tp != 'aviso')
        mais = False
        if tp == 'aviso':
            P.c.rect(QX + 1, QY + 1, 4, QH - 2, cor_aviso(a[1]), True)
            P.texto(a[0], 18, 33, cor_aviso(a[1]), 22)
            P.texto(a[1], 18, 44, P.TXT, 22)
            P.texto(quando(a), 18, 54, P.TXT, 22)
            ls = P.quebrar(a[4], 22)
            nr = len(ls)                               # as linhas dos riscos; depois vem o que fazer
            ls += [''] + P.quebrar(a[5], 22)
            rol = max(0, min(rol, len(ls) - 9))
            for i, t in enumerate(ls[rol:rol + 9]):
                P.texto(t, 18, 68 + i * 10, P.TXT if rol + i < nr else P.DIM)
            mais = rol + 9 < len(ls)
            if mais:
                P.direita('v', QX + QW - 3, QY + QH - 11, P.LARANJA)
        elif tp == 'nada':
            P.paragrafo('Nenhum aviso do INMET valendo para Brasilia.' if novo else 'Os avisos estao velhos ou nao baixaram. Aperte R com Wi-Fi.',
                        18, 70, P.VERDE if novo else P.LARANJA, 22, lh=12)
        elif tp == 'ar':
            ar = al.get('ar')
            if not ar:
                P.texto('sem dados: aperte R', 18, 80, P.LARANJA)
            else:
                P.texto('AR  (ug/m3)', 18, 35, P.TXT)
                P.direita('LIMITE OMS', QX + QW - 8, 35, P.DIM)
                for i, (n, v, lim) in enumerate((('PM2.5', ar['pm25'], 15), ('PM10', ar['pm10'], 45), ('OZONIO', ar['o3'], 100))):
                    y = 50 + i * 24
                    cor = P.VERDE if v <= lim else P.LARANJA
                    P.texto(n, 18, y, P.DIM)
                    P.texto('%.0f' % v, 82, y, cor)
                    P.direita('%d' % lim, QX + QW - 8, y, P.DIM)
                    P.barra(18, y + 11, 174, v / (2 * lim), cor, 5)
                    P.c.vline(18 + 87, y + 9, 9, P.DIM)
                P.texto('UV as %s: %.0f' % (ar['hora'], ar['uv']), 18, 126, P.TXT)
                P.texto('estimativa por modelo', 18, 140, P.DIM)
        elif tp == 'agua':
            pagina_agua(al.get('agua'))
        else:
            dg = al.get('dengue')
            if not dg:
                P.texto('sem dados: aperte R', 18, 80, P.LARANJA)
            else:
                P.texto('CASOS POR SEMANA', 18, 33, P.TXT)
                v = list(reversed(dg['casos']))
                barras(v, None, 18, 46, 174, 92, P.VERDE)
                P.texto('semana %d de %d' % (dg['semana'] % 100, dg['semana'] // 100), 18, 148, P.DIM)
        rodape_alertas(al, tp)
        resumo_alertas(al)
        P.mostra()
        k = ui.getkey()
        if k == 'esc':
            return
        if k in ('left', 'right'):
            pag += 1 if k == 'right' else -1
            rol = 0
        elif k == 'down' and mais:
            rol += 3
        elif k == 'up':
            rol = max(0, rol - 3)
        elif k in ('r', 'R'):
            atualizar_alertas()


def pct(v):
    return '--' if v is None else '%.0f%%' % v


def pagina_agua(ag):
    """Barra de cada reservatorio, com um risco laranja onde ele estava ha um ano."""
    if not ag:
        return P.texto('sem dados: aperte R', 18, 80, P.LARANJA)
    P.texto('RESERVATORIOS', 18, 33, P.TXT)
    P.direita(ag['data'][:5], QX + QW - 8, 33, P.DIM)
    y = 48
    for n, v, cota, mes, ano in ag['res']:
        if v is None:                                  # o Paranoa so tem a cota
            P.texto(n, 18, y, P.DIM)
            P.direita('%.2f m' % cota if cota is not None else '--', QX + QW - 8, y, P.TXT)
            continue
        P.texto(n, 18, y, P.TXT)
        P.direita(pct(v), QX + QW - 8, y, P.AZUL)
        P.barra(18, y + 11, 174, v / 100, P.AZUL, 7)
        if ano is not None:
            P.c.rect(18 + int(173 * min(100, ano) / 100), y + 9, 2, 11, P.LARANJA, True)
        P.texto('1 mes %s' % pct(mes), 18, y + 23, P.DIM)
        P.direita('1 ano %s' % pct(ano), QX + QW - 8, y + 23, P.LARANJA)
        y += 41
    P.texto('ANA, % do volume util', 18, 146, P.DIM, 22)


def rodape_alertas(al, tp):
    """Os numeros grandes embaixo do quadro."""
    if tp == 'dengue' and al.get('dengue'):
        dg = al['dengue']
        P.texto('NOTIFICADOS', 8, 168, P.DIM)
        P.digitos('%d' % dg['casos'][0], 8, 180, P.VERDE)
        P.texto('ESTIMADOS', 124, 168, P.DIM)
        P.digitos('%d' % dg['estimado'], 124, 180, P.BRANCO)
        P.texto('a ultima ainda vai subir', 8, 209, P.DIM, 25)
        return
    if tp == 'agua' and al.get('agua'):
        x = 8
        for n, v, _, _, ano in al['agua']['res']:
            if v is None:
                continue
            P.texto(n, x, 168, P.DIM)
            P.digitos(pct(v), x, 180, P.AZUL)
            if ano is not None:
                P.texto('%+.0f em 1 ano' % (v - ano), x, 209, P.TXT, 12)
            x += 104
        return
    ar = al.get('ar')
    ok = ar and idade(al.get('ar_em'))[1]
    P.texto('AR', 8, 168, P.DIM)
    P.texto('UV MAX', 78, 168, P.DIM)
    P.texto('AVISOS', 148, 168, P.DIM)
    P.digitos('%d' % ar['aqi'] if ok else '--', 8, 180, P.GRAVIDADE[D.faixa_ar(ar['aqi'])[1]] if ok else P.CINZA)
    P.digitos('%.0f' % ar['uv_max'] if ok else '--', 78, 180, P.GRAVIDADE[D.faixa_uv(ar['uv_max'])[1]] if ok else P.CINZA)
    if idade(al.get('avisos_em'))[1]:
        n = len(D.avisos_validos(al, agora_txt()))
        P.digitos('%d' % n, 148, 180, P.LARANJA if n else P.VERDE)
    else:
        P.digitos('--', 148, 180, P.CINZA)
    P.texto('ar boa ate 50, UV alto 6+', 8, 209, P.DIM, 25)


# ---------------- minha regiao ----------------
def barras(v, ant, x, y, w, h, cor, rotulos=''):
    """Grafico de colunas: v em blocos; ant (ano anterior) como um traco em cada coluna."""
    topo = max(list(v) + list(ant or []) + [1])
    n = max(len(v), len(rotulos))
    passo = w // n
    for i in range(n):
        bx = x + i * passo
        if i < len(v):
            bh = int(h * v[i] / topo)
            P.c.rect(bx, y + h - bh, passo - 3, bh, cor, True)
        if ant and i < len(ant):
            P.c.hline(bx - 1, y + h - int(h * ant[i] / topo), passo - 1, P.LARANJA)
        if rotulos:
            P.texto(rotulos[i], bx + (passo - 3) // 2 - 4, y + h + 3, P.DIM)
    P.c.hline(x, y + h, w, P.LINHA)
    return topo


def minha_regiao():
    d = D.ler('seguranca.json')
    if not d:
        return sem_dados('as ocorrencias da SSP-DF', 'seguranca.json')
    nomes = sorted([n for n in d['regioes'] if n != 'Distrito Federal'])
    nomes.insert(0, 'Distrito Federal')
    ante = cfg_ler().get('regiao')
    if ante in nomes:
        r = nomes.index(ante)
    else:
        r = P.lista(SOS, nomes, 0, 'Escolha a regiao')
        if r is None:
            return
        cfg_salvar(regiao=nomes[r])
    sel = 4                                            # roubo a pedestre
    nat, nm = d['naturezas'], d['meses']
    while True:
        at, an = d['regioes'][nomes[r]]
        dfa, dfn = d['regioes']['Distrito Federal']
        v, b = at[sel], an[sel]
        tot, tb = sum(v), sum(b[:nm])
        P.moldura(SOS, 'SSP-DF %d' % d['ano'], rodape='setas crime <> regiao Enter lista')
        P.texto(nomes[r].upper(), 8, 18, P.TXT, 24)
        P.quadro(QX, QY, QW, QH)
        P.texto(nat[sel], 14, 33, P.VERDE, 22)
        topo = barras(v, b, 16, 56, 180, 86, P.VERDE, MESES)
        P.texto('max %d' % topo, 14, 44, P.DIM)
        P.c.hline(112, 47, 10, P.LARANJA)
        P.texto('= %d' % (d['ano'] - 1), 126, 44, P.DIM)
        P.texto('%d' % d['ano'], 8, 168, P.DIM)
        P.texto('%d' % (d['ano'] - 1), 108, 168, P.DIM)
        b1 = 4 if tot < 100000 else 3
        P.digitos('%d' % tot, 8, 180, P.VERDE, b1)
        P.digitos('%d' % tb, 108, 180, P.CINZA, b1)
        P.texto(('mudou ' + D.variacao(tb, tot) + (' (DF %s)' % D.variacao(sum(dfn[sel][:nm]), sum(dfa[sel])) if r else ''))
                .replace('mudou igual', 'igual'), 8, 204, P.TXT, 25)
        P.texto('ocorrencias de jan a %s' % ('jan fev mar abr mai jun jul ago set out nov dez'.split()[nm - 1]), 8, 214, P.DIM, 25)
        P.texto('NO ANO', P.DX, 18, P.DIM)
        maior = max([sum(x) for x in at] + [1])
        top = max(0, min(sel - 3, len(nat) - 8))
        for j in range(top, min(len(nat), top + 8)):
            y = 30 + (j - top) * 24
            s = sum(at[j])
            cor = P.VERDE if j == sel else P.DIM
            P.texto(('>' if j == sel else ' ') + nat[j], P.DX - 8, y, P.VERDE if j == sel else P.TXT, 14)
            P.barra(P.DX, y + 12, 52, s / maior, cor)
            P.direita('%d' % s, P.W - 6, y + 10, cor)
        P.mostra()
        k = ui.getkey()
        if k == 'esc':
            return
        if k == 'up':
            sel = (sel - 1) % len(nat)
        elif k == 'down':
            sel = (sel + 1) % len(nat)
        elif k in ('left', 'right'):
            r = (r + (1 if k == 'right' else -1)) % len(nomes)
            cfg_salvar(regiao=nomes[r])
        elif k == 'enter':
            n = P.lista(SOS, nomes, r, 'Escolha a regiao')
            if n is not None:
                r = n
                cfg_salvar(regiao=nomes[r])


# ---------------- atualizar e sobre ----------------
def atualizar():
    k = P.lista(SOS, [('Alertas da cidade', 'INMET, ar, dengue e reservatorios'),
                      ('Unidades de saude', 'CNES: UPA, hospital, UBS e CAPS')], 0, 'O que atualizar? (Wi-Fi)')
    if k == 0:
        if atualizar_alertas():
            tela_alertas()
    elif k == 1:
        an = espera.abrir(SOS, 'Ligando o Wi-Fi', 'Esc cancela')
        e = conectar(an)
        if e:
            return P.aviso(SOS, ['Sem internet', e, '', 'Salve uma rede no app Web ou o hotspot do celular no GPS.'])
        n = [0]

        def av(t):
            n[0] += 1
            an(t, n[0] / 17)
        try:
            q = D.atualizar_saude(av, lambda: ui.key_available() and ui.getkey() == 'esc')
            _locais[0] = None
            P.aviso(SOS, ['Pronto: %d unidades de saude' % q, 'Delegacias, PM e bombeiros continuam os mesmos.'], P.VERDE)
        except MemoryError:
            P.aviso(SOS, ['Sem memoria', 'Os dados antigos ficaram.'], P.VERMELHO)
        except OSError as ex:
            P.aviso(SOS, ['Nao atualizou', str(ex), '', 'Os dados antigos ficaram.'], P.VERMELHO)
        finally:
            desligar()


def sobre():
    d = D.ler('locais.json') or {}
    s = D.ler('seguranca.json') or {}

    def dia(t):
        return t[8:10] + '/' + t[5:7] + '/' + t[:4] if t else '--'
    P.aviso(SOS, ['De onde vem os dados',
                  'Saude: CNES, Ministerio da Saude (%s)' % dia(d.get('saude')),
                  'Policia e bombeiros: OpenStreetMap, ODbL (%s)' % dia(d.get('osm')),
                  'Ocorrencias: SSP-DF (%s)' % dia(s.get('extraido')),
                  'Alertas: INMET, Open-Meteo/CAMS, InfoDengue e ANA', '',
                  'Cadastros tem erros e lugares mudam: ligue antes de ir. Numa emergencia, ligue 190, 192 ou 193.'],
            P.VERDE, 'Enter volta')


MENU = (('Perto de mim', 'UPA, hospital, policia'), ('Telefones', '190, 192, 193 e outros'),
        ('Alertas da cidade', 'chuva, ar, UV, dengue'),
        ('Nivel da agua', 'reservatorios do DF'), ('Minha regiao', 'ocorrencias da SSP-DF'),
        ('Atualizar', 'alertas e saude'), ('Sobre os dados', 'fontes e datas'))


def inicio(sel):
    al = alertas()
    novo = idade(al.get('avisos_em'))[1]
    n = len(D.avisos_validos(al, agora_txt())) if novo else 0
    P.moldura(SOS, '%d AVISO%s' % (n, '' if n == 1 else 'S') if n else 'SEM AVISOS' if novo else 'OFFLINE',
              P.LARANJA if n or not novo else P.VERDE, 'setas  Enter abre  Esc sai')
    P.espacado('MENU', 8, 18, P.TXT)
    P.direita('BRASILIA', QX + QW, 18, P.DIM)
    P.quadro(QX, QY, QW, QH, False)
    y = QY + 2
    for i, (t, s) in enumerate(MENU):                  # a descricao so aparece na opcao escolhida
        h = 26 if i == sel else 17
        if i == sel:
            P.c.rect(QX + 2, y, QW - 4, h, P.SEL, True)
            P.c.rect(QX + 2, y, 3, h, P.VERDE, True)
            P.texto(s, 18, y + 15, P.DIM, 22)
        P.texto(t, 18, y + 4, P.VERDE if i == sel else P.TXT)
        y += h
    for i, (rot, num, cor) in enumerate((('POLICIA', '190', P.VERDE), ('SAMU', '192', P.BRANCO), ('FOGO', '193', P.LARANJA))):
        P.texto(rot, 8 + i * 70, 170, P.DIM)
        P.digitos(num, 8 + i * 70, 182, cor)
    P.texto('emergencia: ligue agora', 8, 210, P.DIM)
    P.texto('ALERTAS', P.DX, 18, P.TXT)
    resumo_alertas(al)
    P.mostra()


def run():
    sel = 0
    P.abrir()
    try:
        while True:
            inicio(sel)
            k = ui.getkey()
            if k == 'esc':
                return
            if k == 'up':
                sel = (sel - 1) % len(MENU)
            elif k == 'down':
                sel = (sel + 1) % len(MENU)
            elif k == 'enter':
                try:
                    (perto_de_mim, telefones, tela_alertas, nivel_agua, minha_regiao, atualizar, sobre)[sel]()
                except MemoryError:
                    P.soltar()
                    P.aviso(SOS, ['Sem memoria', 'Feche e abra o app de novo.'], P.VERMELHO)
                except OSError as e:
                    P.aviso(SOS, ['Deu erro', str(e)], P.VERMELHO)
    finally:
        _locais[0] = _alertas[0] = _onde[0] = None
        P.soltar()
