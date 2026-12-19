# monitor.py — painel ao vivo na tela do Mirim enquanto o app Web esta ligado
#
#     m = monitor.Monitor(ip, modo, proprio, registro)   # registro = lista de mensagens do web.py
#     m.desenha(); m.atualiza()                          # atualiza a cada PASSO_MS, dentro do asyncio do servidor
#     m.pedido(req, status, ms)                          # conta um pedido e de qual aparelho veio
#
# CPU: tempo ocupado dos dois nucleos (FreeRTOS). Se o firmware nao medir, quanto tempo o servidor passou
# trabalhando em vez de esperando pedidos.
# Aparelhos: na rede propria, os que estao no Wi-Fi do Mirim; na rede da casa, os que abriram uma pagina nos
# ultimos 5 minutos (o Mirim nao enxerga os outros aparelhos do roteador).

import gc, os, time
import network
import tema, ui, storage

PASSO_MS = 2000
ATIVO_MS = 5 * 60_000
ABAS = ('REGISTRO', 'APARELHOS', 'SISTEMA', 'RECADO')    # RECADO so aparece quando ha um (pagina Tela)
LINHAS, Y_LISTA = 6, 150
MAX_CLIENTES = 12
MAX_RECADO = 60
SISTEMAS = (('iPhone', 'iPhone'), ('iPad', 'iPad'), ('Android', 'Android'), ('Macintosh', 'Mac'), ('Windows', 'Windows'),
            ('Linux', 'Linux'), ('curl', 'curl'), ('Python', 'Python'))


def _tam(n):
    if n >= 1 << 30:
        return '%.1f GB' % (n / (1 << 30))
    return '%.1f MB' % (n / (1 << 20)) if n >= 1 << 20 else '%d KB' % (n >> 10)


def _dur(s):
    return '%d s' % s if s < 60 else '%d min' % (s // 60) if s < 3600 else '%dh%02d' % (s // 3600, s // 60 % 60)


class _Cpu:
    """Ocupacao entre duas leituras."""
    def __init__(self):
        self.ant = self._tarefas()
        self.espera, self.t, self.fila = 0, time.ticks_us(), None

    def _tarefas(self):
        """(tempo total, {nucleo: tempo parado}) do FreeRTOS, ou None se o firmware nao mede."""
        try:
            import esp32
            total, ts = esp32.idf_task_info()
            parado = {}
            for t in ts:
                if t[1].startswith('IDLE'):
                    parado[t[1][4:] or '0'] = t[4]
            return (total, parado) if total and parado else None
        except Exception:
            return None

    def _gancho(self):
        """Conta o tempo que o asyncio passa esperando rede ou relogio."""
        import asyncio.core as C
        q = C._io_queue
        if q is self.fila or q is None:
            return
        self.fila, orig = q, q.wait_io_event

        def espera(dt):
            t = time.ticks_us()
            orig(dt)
            self.espera += time.ticks_diff(time.ticks_us(), t)
        q.wait_io_event = espera

    def ler(self):
        """[% de cada nucleo] ou [% do servidor]; None se ainda nao da para saber."""
        a, b = self.ant, self._tarefas()
        self.ant = b
        if a and b:
            dt = (b[0] - a[0]) & 0xFFFFFFFF
            if dt:
                return [max(0, min(100, 100 - 100 * ((b[1][n] - a[1].get(n, 0)) & 0xFFFFFFFF) // dt))
                        for n in sorted(b[1])]
        novo = self.fila is None
        try:
            self._gancho()
        except Exception:
            return None
        agora = time.ticks_us()
        dt, w = time.ticks_diff(agora, self.t), self.espera
        self.t, self.espera = agora, 0
        return None if novo or dt <= 0 else [max(0, min(100, 100 - 100 * w // dt))]


class Monitor:
    def __init__(self, ip, modo, proprio, registro):
        self.ip, self.modo, self.proprio, self.reg = ip, modo, proprio, registro
        self.wlan = network.WLAN(network.AP_IF if proprio else network.STA_IF)
        self.cpu, self.aba, self.t0 = _Cpu(), 0, time.ticks_ms()
        self.pedidos = self.erros = 0
        self.ms = None                                   # tempo medio de resposta
        self.clientes = {}                               # ip -> [sistema, pedidos, ultimo]
        self.lento = -1                                  # leituras que mudam devagar: a cada 5 passos
        self.d = {}
        self.visto = {}                                  # o que ja esta na tela, para desenhar so o que mudou
        self.na_tela = False
        self.rolo = [0] * len(ABAS)                      # linhas roladas em cada lista (no registro, a partir do fim)
        self.texto = []                                  # recado escrito na pagina Tela

    # ---------- dados ----------
    def pedido(self, req, status, ms):
        self.pedidos += 1
        if status >= 400:
            self.erros += 1
        self.ms = ms if self.ms is None else (self.ms * 4 + ms) // 5
        ip = req.client_addr[0] if req.client_addr else '?'
        c = self.clientes.get(ip)
        if c is None:
            if len(self.clientes) >= MAX_CLIENTES:       # sai o que esta quieto ha mais tempo
                velho = max(self.clientes, key=lambda k: time.ticks_diff(time.ticks_ms(), self.clientes[k][2]))
                del self.clientes[velho]
            c = self.clientes[ip] = ['', 0, 0]
        if not c[0]:
            ua = req.headers.get('User-Agent', '')
            c[0] = next((n for p, n in SISTEMAS if p in ua), '')
        c[1] += 1
        c[2] = time.ticks_ms()

    def _ativos(self):
        """Quem pediu algo nos ultimos 5 minutos, o mais recente primeiro: (segundos, ip, sistema, pedidos)."""
        agora = time.ticks_ms()
        out = []
        for ip, (so, n, t) in self.clientes.items():
            dt = time.ticks_diff(agora, t)
            if 0 <= dt < ATIVO_MS:
                out.append((dt // 1000, ip, so, n))
        return sorted(out)

    def _estacoes(self):
        try:
            return list(self.wlan.status('stations'))
        except Exception:
            return []

    def ler(self):
        d = self.d
        cpu = self.cpu.ler()
        d['nucleos'] = cpu or []
        d['cpu'] = sum(cpu) // len(cpu) if cpu else None
        d['ativos'] = self._ativos()
        d['estacoes'] = self._estacoes() if self.proprio else []
        d['aparelhos'] = len(d['estacoes']) if self.proprio else len(d['ativos'])
        try:
            d['sinal'] = None if self.proprio else self.wlan.status('rssi')
        except Exception:
            d['sinal'] = None
        self.lento = (self.lento + 1) % 5
        if self.lento == 0:
            self._ler_lento(d)
        return d

    def _ler_lento(self, d):
        gc.collect()
        livre = gc.mem_free()
        try:
            d['ram'] = livre, livre + gc.mem_alloc()
        except Exception:
            d['ram'] = livre, livre
        d['interna'] = d['chip'] = d['bat'] = d['flash'] = d['mhz'] = d['canal'] = None
        try:
            import esp32                                 # regioes pequenas = RAM do chip; a grande e a PSRAM
            d['interna'] = sum([r[1] for r in esp32.idf_heap_info(esp32.HEAP_DATA) if r[0] < 1_000_000])
        except Exception:
            pass
        try:
            import bateria
            d['chip'] = bateria.temp_chip()
            if bateria.pct() is not None:
                d['bat'] = bateria.pct(), bateria.volts()
        except Exception:
            pass
        try:
            import machine
            f = machine.freq()
            d['mhz'] = (f[0] if isinstance(f, tuple) else f) // 1_000_000
        except Exception:
            pass
        try:
            s = os.statvfs('/')
            d['flash'] = s[0] * s[3]
        except Exception:
            pass
        try:
            d['canal'] = self.wlan.config('channel')
        except Exception:
            pass
        try:
            d['sd'] = storage.free_kb() * 1024 if storage.mounted() else None
        except Exception:
            d['sd'] = None

    # ---------- tela ----------
    def _txt(self, x, y, s, n, cor, bg=tema.FUNDO, escala=1):
        """Escreve em n letras, so se mudou."""
        s = ui.pad(ui.sem_acento(s), n)
        if self.visto.get((x, y)) != (s, cor):
            self.visto[(x, y)] = (s, cor)
            ui.lcd().text(x, y, s, cor, bg, escala)

    def _cartao(self, i, num, cor, sub, frac=None):
        x = 6 + i * 104
        self._txt(x + 6, 60, num, 5, cor, tema.PAINEL, 2)
        self._txt(x + 6, 80, sub, 11, tema.DIM, tema.PAINEL)
        if frac is not None and self.visto.get(('b', i)) != (int(frac * 88), cor):
            self.visto[('b', i)] = (int(frac * 88), cor)
            ui.barra(x + 6, 92, 88, frac, cor, 4)

    def desenha(self):
        """A tela inteira: ao abrir e depois de uma janela por cima (alarme)."""
        self.visto = {}
        self.na_tela = True
        ui.screen('Web', 'Esc desliga  ^v rola  <> muda a lista')
        self._txt(6, 19, 'http://%s/' % self.ip, 38, tema.VERDE)
        self._txt(6, 31, self.modo, 38, tema.TXT)
        for i, r in enumerate(('CPU', 'MEMORIA', 'APARELHOS')):
            ui.quadro(6 + i * 104, 43, 100, 57)
            ui.lcd().text(12 + i * 104, 48, r, tema.DIM, tema.PAINEL)
        for i, r in enumerate(('PEDIDOS' if self.proprio else 'SINAL', 'ERROS' if self.proprio else 'PEDIDOS', 'RESPOSTA', 'LIGADO')):
            ui.lcd().text(6 + i * 80, 105, r, tema.DIM, tema.FUNDO)
        ui.lcd().fill_rect(4, 130, ui.W - 8, 1, tema.LINHA)
        self._abas()
        self._mostra()

    def _abas(self):
        x = 6
        for i, a in enumerate(ABAS):
            if i == 3 and not self.texto:
                a = ' ' * len(a)
            self._txt(x, 136, a, len(a), tema.VERDE if i == self.aba else tema.DIM)
            x += len(a) * 8 + 20

    def muda(self, passo):
        self.aba = (self.aba + passo) % (4 if self.texto else 3)
        self._abas()
        self._lista()

    def rola(self, passo):
        """Sobe (-1) ou desce (1) uma linha na lista; 0 volta ao comeco (no registro, a mensagem mais nova)."""
        a = self.aba
        self.rolo[a] = self.rolo[a] + (-passo if a == 0 else passo) if passo else 0
        self._lista()

    def _mostra(self):
        d = self.d
        if 'ram' in d:
            c = d['cpu']
            chip = '%dC ' % d['chip'] if d['chip'] is not None else ''
            self._cartao(0, '--' if c is None else '%d%%' % c,
                         tema.DIM if c is None else tema.VERDE if c < 70 else tema.LARANJA if c < 90 else tema.VERMELHO,
                         chip + ('%dMHz' % d['mhz'] if d['mhz'] else ''), (c or 0) / 100)
            livre, total = d['ram']
            u = 1 - livre / total
            self._cartao(1, '%d%%' % (100 * u), tema.BRANCO if u < .85 else tema.VERMELHO,
                         _tam(livre).replace(' ', '') + ' livre', u)
            self._cartao(2, '%d' % d['aparelhos'], tema.BRANCO if d['aparelhos'] else tema.CINZA,
                         'no Wi-Fi' if self.proprio else 'em 5 min')
            v = [('%d' % self.pedidos, tema.TXT), ('--' if self.ms is None else '%d ms' % self.ms, tema.TXT),
                 (_dur(time.ticks_diff(time.ticks_ms(), self.t0) // 1000), tema.TXT)]
            if self.proprio:
                v.insert(1, ('%d' % self.erros, tema.VERMELHO if self.erros else tema.TXT))
            else:
                s = d['sinal']
                v.insert(0, ('--' if s is None else '%d dBm' % s, tema.DIM if s is None else tema.VERDE if s > -67 else
                             tema.LARANJA if s > -78 else tema.VERMELHO))
            for i, (s, cor) in enumerate(v):
                self._txt(6 + i * 80, 117, s, 9 if i < 3 else 8, cor)
        self._lista()

    def _linhas(self):
        d = self.d
        if self.aba == 0:
            ls = self.reg
            return [(s, tema.VERMELHO if 'erro' in s.lower() or s[-4:-2] in (' 4', ' 5') else
                     tema.TXT if i == len(ls) - 1 else tema.DIM) for i, s in enumerate(ls)]
        if self.aba == 1:
            ls = [('%s %s %s' % (ui.pad(ip, 15), ui.pad(so or '-', 8), 'ha ' + _dur(seg)), tema.TXT)
                  for seg, ip, so, n in d.get('ativos', ())]
            for e in d.get('estacoes', ()):
                mac = ':'.join(['%02x' % b for b in e[0]])
                ls.append((mac + ('   %d dBm' % e[1] if len(e) > 1 else '   no Wi-Fi'), tema.DIM))
            return ls or [('Ninguem abriu uma pagina ainda.', tema.DIM)]
        if self.aba == 3:
            return [(s, tema.AMARELO) for s in self.texto]
        if 'ram' not in d:
            return []
        b, n = d['bat'], d['nucleos']
        ls = [('Bateria', '%d%%  %.2f V' % b if b else 'sem leitura'),
              ('RAM do chip', _tam(d['interna']) + ' livres' if d['interna'] else '-'),
              ('Cartao SD', _tam(d['sd']) + ' livres' if d['sd'] is not None else 'nao montado'),
              ('Flash', _tam(d['flash']) + ' livres' if d['flash'] is not None else '-'),
              ('Wi-Fi', ('canal %s' % d['canal'] if d['canal'] else '-')),
              ('Pedidos', '%d, com erro %d' % (self.pedidos, self.erros)),
              ('Nucleos', '  '.join(['%d%%' % c for c in n]) if len(n) > 1 else 'so o servidor e medido')]
        return [(ui.pad(a, 13) + v, tema.TXT) for a, v in ls]

    def _lista(self):
        ls, a = self._linhas(), self.aba
        n = len(ls)
        sobra = max(0, n - LINHAS)
        self.rolo[a] = r = max(0, min(self.rolo[a], sobra))
        ini = sobra - r if a == 0 else r
        ls = ls[ini:ini + LINHAS]
        alt = LINHAS * 12 - 4                            # barra de rolagem, so quando ha mais do que cabe
        h = max(8, alt * LINHAS // n) if sobra else 0
        y = (alt - h) * ini // sobra if sobra else 0
        if self.visto.get('rolo') != (y, h):
            self.visto['rolo'] = (y, h)
            ui.lcd().fill_rect(313, Y_LISTA, 3, alt, tema.GRADE if sobra else tema.FUNDO)
            if sobra:
                ui.lcd().fill_rect(313, Y_LISTA + y, 3, h, tema.VERDE)
        for i in range(LINHAS):
            s, cor = ls[i] if i < len(ls) else ('', tema.DIM)
            self._txt(6, Y_LISTA + i * 12, s, 38, cor)

    def recado(self, linhas):
        """Mostra o texto que veio da pagina Tela; lista vazia apaga."""
        self.texto = [p for ln in linhas for p in ui.quebrar(ui.sem_acento(ln), 38)][:MAX_RECADO]
        self.rolo[3] = 0
        self.aba = 3 if linhas else 0
        self._abas()
        self._lista()

    def registro(self):
        """Chegou mensagem nova no registro."""
        if self.rolo[0]:                                 # lendo as antigas: a tela nao anda sozinha
            self.rolo[0] += 1
        if self.na_tela and self.aba == 0:
            self._lista()

    def atualiza(self):
        self.ler()
        if self.na_tela:
            self._mostra()
