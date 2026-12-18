# ciclovias.py — ciclovias do DF no app GPS (dados abertos da Semob-DF)
#
# /sd/mapas/ciclovias.cic tem o DF inteiro (cerca de 750 km em 85 KB) e sai pronto do PC: descktop/ciclovias_df.py,
# que tambem explica o formato. Aparece por cima de qualquer mapa na navegacao (tecla C liga e desliga) e na tela
# "Ciclovias do DF", que funciona sem GPS e sem mapa baixado.

import math, struct
from array import array
import tema, ui, canvas

ARQ = 'ciclovias.cic'
PASSO = 2.0                                            # metros por unidade do arquivo
TIPOS = ('ciclovia', 'ciclofaixa', 'dividida')         # separada da rua / pintada na rua / com pedestres ou carros
LUZ = ('nao', 'sim', 'nao consta')
CORES = (tema.tela(tema.AZUL), tema.tela(tema.AMARELO), tema.tela(tema.ROXO))


class Ciclovias:
    def __init__(self, caminho):
        import gps
        with open(caminho, 'rb') as f:
            d = bytearray(f.read())
        if d[:8] != b'MIRICIC1':
            raise ValueError('arquivo de ciclovias invalido')
        lat0, lon0, self.metros, nr, nn, nl = struct.unpack_from('<ddIHHH', d, 8)
        self.proj = gps.Proj(lat0, lon0)
        off = 34
        self.regioes = []                              # (nome, metros, x0, y0, x1, y1)
        for _ in range(nr):
            ln, _z, m, x0, y0, x1, y1 = struct.unpack_from('<BBI4h', d, off)
            off += 14
            self.regioes.append((bytes(d[off:off + ln]).decode(), m, x0, y0, x1, y1))
            off += ln
        self.nomes = []                                # (nome, numero da regiao)
        for _ in range(nn):
            ln, r = d[off], d[off + 1]
            self.nomes.append((bytes(d[off + 2:off + 2 + ln]).decode(), r))
            off += 2 + ln
        self.linhas = []                               # (tipo, luz, nome, x0, y0, x1, y1, pontos)
        for _ in range(nl):
            t, luz, n, npt, x0, y0, x1, y1 = struct.unpack_from('<BBHH4h', d, off)
            off += 14
            self.linhas.append((t, luz, n, x0, y0, x1, y1, array('h', d[off:off + npt * 4])))
            off += npt * 4
        self._perto = None                             # (x, y, raio, linhas em volta): evita percorrer tudo a cada quadro

    def xy(self, proj, x, y):
        """Metros de outro mapa -> unidades do arquivo."""
        x, y = self.proj.xy(*proj.latlon(x, y))
        return x / PASSO, y / PASSO

    def em_volta(self, x, y, r):
        p = self._perto
        if p and abs(x - p[0]) + r <= p[2] and abs(y - p[1]) + r <= p[2] and p[2] < 4 * r + 600:
            return p[3]
        R = r * 1.5 + 200
        x0, x1, y0, y1 = x - R, x + R, y - R, y + R
        ls = [l for l in self.linhas if l[5] >= x0 and l[3] <= x1 and l[6] >= y0 and l[4] <= y1]
        self._perto = (x, y, R, ls)
        return ls

    def desenhar(self, fb, proj, px, py, k1, k2, cx, cy, r):
        """Mesmas contas do mapa do GPS: (px, py) em metros de `proj` fica em (cx, cy); k1 e k2 ja tem zoom e giro."""
        if proj is None:
            return
        px, py = self.xy(proj, px, py)
        r /= PASSO
        k1 *= PASSO
        k2 *= PASSO
        s = math.sqrt(k1 * k1 + k2 * k2)
        pula = 2 if s >= 0.15 else 4 if s >= 0.05 else 8           # de longe nao precisa de todos os pontos
        grossa = s >= 0.4
        menor = 1 / s if s < 0.1 else 0                            # trecho com menos de 1 pixel nao aparece
        x0, x1, y0, y1 = px - r, px + r, py - r, py + r
        for t, _, _, a0, b0, a1, b1, p in self.em_volta(px, py, r):
            if a1 < x0 or a0 > x1 or b1 < y0 or b0 > y1 or a1 - a0 + b1 - b0 < menor:
                continue
            cor = CORES[t]
            dx, dy = p[0] - px, p[1] - py
            ax, ay = int(cx + dx * k1 - dy * k2), int(cy - dx * k2 - dy * k1)
            fim = len(p) - 2
            i = 0
            while i < fim:
                i = min(i + pula, fim)
                dx, dy = p[i] - px, p[i + 1] - py
                bx, by = int(cx + dx * k1 - dy * k2), int(cy - dx * k2 - dy * k1)
                fb.line(ax, ay, bx, by, cor)
                if grossa:
                    fb.line(ax + 1, ay, bx + 1, by, cor)
                ax, ay = bx, by

    def mais_perto(self, proj, x, y, raio):
        """(metros, tipo, luz, nome, regiao) da ciclovia mais perto do ponto, ou None."""
        from gps import dist2_seg
        x, y = self.xy(proj, x, y)
        r = raio / PASSO
        melhor = None
        d0 = r * r
        for t, luz, n, a0, b0, a1, b1, p in self.em_volta(x, y, r):
            if a1 < x - r or a0 > x + r or b1 < y - r or b0 > y + r:
                continue
            for i in range(0, len(p) - 2, 2):
                d = dist2_seg(x, y, p[i], p[i + 1], p[i + 2], p[i + 3])[0]
                if d < d0:
                    d0, melhor = d, (t, luz, n)
        if melhor is None:
            return None
        t, luz, n = melhor
        nome, reg = self.nomes[n]
        return math.sqrt(d0) * PASSO, t, luz, nome, self.regioes[reg][0]


_cic = [None]


def abrir():
    """As ciclovias, lidas uma vez so; None se o arquivo nao esta no cartao."""
    if _cic[0] is None:
        import gps
        p = gps.pasta()
        if not p:
            return None
        try:
            _cic[0] = Ciclovias(p + '/' + ARQ)
        except OSError:
            return None
    return _cic[0]


def ver(mapa, cfg):
    """Tela "Ciclovias do DF": passear pelo mapa com as setas. Diz o nome da ciclovia que esta na mira."""
    import espera, framebuf, gps, telas as TL
    espera.abrir('Ciclovias do DF', 'Abrindo o mapa das ciclovias', atraso=250)
    cic = abrir()
    if cic is None:
        return TL.aviso('Ciclovias do DF', [('Falta o arquivo ciclovias.cic', TL.T_AMARELO), '',
                                            'Copie para a pasta mapas do cartao (esta em sd/mapas no projeto).'])
    pj = mapa.proj if mapa else cic.proj
    pos = cfg.get('ult_pos')
    if pos and abs(pos[0] + 15.78) < 0.3 and abs(pos[1] + 47.8) < 0.5:
        x, y = pj.xy(pos[0], pos[1])
    elif mapa:
        x, y = 0.0, 0.0
    else:
        x, y = pj.xy(-15.7942, -47.8822)               # rodoviaria do Plano Piloto
    minha = (x, y) if pos else None
    zoom = 4
    W = canvas.W
    try:
        c = gps.c = canvas.Canvas()
        gps.mfb = framebuf.FrameBuffer(bytearray(gps.MW * gps.MH * 2), gps.MW, gps.MH, framebuf.RGB565)
        while True:
            s = gps.ZOOM[zoom]
            raio = max(40, min(1500, 20 / s))          # a mira pega o que esta a uns 20 pixels
            q = cic.mais_perto(pj, x, y, raio)
            c.fill(gps.FUNDO)
            c.text(ui.MARCA, 6, 4, gps.DIM)
            c.text('CICLOVIAS DO DF', 6 + len(ui.MARCA) * 8, 4, gps.BRANCO)
            t = '%d KM' % (cic.metros / 1000 + 0.5)
            c.text(t, W - 6 - len(t) * 8, 4, gps.VERDE)
            c.hline(4, 14, W - 8, gps.LINHA)
            gps.espacado('MAPA', 8, 18, gps.TXT)
            c.text((gps.NOME_MAPA if mapa else 'so ciclovias').upper()[:12], 104, 18, gps.DIM)
            c.rect(gps.MX - 1, gps.MY - 1, gps.MW + 2, gps.MH + 2, gps.LINHA)
            est = {'x': x, 'y': y, 'zoom': zoom, 'norte': True, 'rumo': 0, 'fix': False, 'proj': pj, 'cic': cic,
                   'centro': (x, y), 'pontos': [('', pos[0], pos[1])] if minha else ()}
            gps.desenhar_mapa(mapa, None, (), est)
            mx, my = gps.MX + gps.MW // 2, gps.MY + gps.MH // 2
            for a, b in ((-8, -3), (4, 9)):            # a mira
                c.hline(mx + a, my, b - a, gps.BRANCO)
                c.vline(mx, my + a, b - a, gps.BRANCO)
            px = 212
            c.text('NA MIRA', px, 18, gps.DIM)
            yy = 30
            if q:
                for ln in TL.quebrar(q[3], 13, 3):
                    c.text(ln, px, yy, gps.BRANCO)
                    yy += 10
                for ln in TL.quebrar(q[4], 13, 2):
                    c.text(ln, px, yy, gps.TXT)
                    yy += 10
                c.text('TIPO', px, 88, gps.DIM)
                c.text(TIPOS[q[1]], px, 98, CORES[q[1]])
                c.text('ILUMINADA', px, 112, gps.DIM)
                c.text(LUZ[q[2]], px, 122, gps.TXT)
            else:
                c.text('nenhuma aqui', px, yy, gps.DIM)
            c.text('CORES', px, 146, gps.DIM)
            for i, t in enumerate(TIPOS):
                c.rect(px, 160 + i * 12, 14, 3, CORES[i], True)
                c.text(t, px + 20, 157 + i * 12, gps.TXT)
            c.text('fonte:', px, 200, gps.DIM)
            c.text('Semob-DF', px, 210, gps.DIM)
            c.text('REGIAO NA MIRA' if q else 'DF INTEIRO', 8, 168, gps.DIM)
            m = cic.metros
            if q:
                m = [r[1] for r in cic.regioes if r[0] == q[4]][0]
            fim = gps.digitos('%d' % (m / 1000 + 0.5) if m >= 10000 else '%.1f' % (m / 1000), 8, 180, gps.VERDE)
            c.text('km de ciclovias', fim + 4, 192, gps.DIM)
            c.text('%.4f, %.4f' % pj.latlon(x, y), 8, 209, gps.DIM)
            c.hline(4, 224, W - 8, gps.LINHA)
            c.text('setas  +/- zoom  R regiao  Esc volta', 6, 229, gps.DIM)
            c.show()
            k = ui.getkey()
            passo = gps.MW / 5 / s
            if k == 'esc':
                return
            if k in ('+', '='):
                zoom = max(0, zoom - 1)
            elif k in ('-', '_'):
                zoom = min(len(gps.ZOOM) - 1, zoom + 1)
            elif k == 'up':
                y += passo
            elif k == 'down':
                y -= passo
            elif k == 'left':
                x -= passo
            elif k == 'right':
                x += passo
            elif k in ('r', 'R'):
                i = TL.escolher('Ciclovias por regiao', [TL.par(r[0], '%.1f km' % (r[1] / 1000), TL.T_VERDE) for r in cic.regioes])
                if i is not None:
                    _, _, a0, b0, a1, b1 = cic.regioes[i]
                    x, y = pj.xy(*cic.proj.latlon((a0 + a1) / 2 * PASSO, (b0 + b1) / 2 * PASSO))
                    zoom = len(gps.ZOOM) - 1
                    for j, sz in enumerate(gps.ZOOM):  # o zoom mais perto em que a regiao cabe
                        if (a1 - a0) * PASSO * sz <= gps.MW and (b1 - b0) * PASSO * sz <= gps.MH:
                            zoom = j
                            break
    finally:
        gps.c = gps.mfb = None
