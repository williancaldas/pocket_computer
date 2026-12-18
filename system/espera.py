# espera.py — tela de espera animada: conexao, busca, download e qualquer conta demorada
#
#     import espera
#     e = espera.abrir('SOS DF', 'Conectando ao Wi-Fi')      # losangos correndo, texto e segundos
#     e('baixando o ar', 0.5)                                # novo passo (o anterior vai para a lista) e 50% na barra
#     ui.message(...)                                        # a tela seguinte encerra a espera sozinha
#
# Quem move os losangos e um Timer: eles continuam andando enquanto o programa esta parado esperando a rede.
# O Timer so desenha quando ninguem usa o SPI (T.LCD.usando): o display e o cartao SD dividem os mesmos fios.

import time
import tema, ui
import term as T

TIMER_ID = 3                  # 0 teclado, 1 hora da internet, 2 alarme das tarefas
PASSO_MS = 110
N = 9                         # losangos
LINHAS = 8                    # passos ja feitos que cabem na tela
RUIM = ('falhou', 'sem ', 'erro', 'nao ', 'fora do')          # passo que nao deu certo: '!' em vez de '+'
_timer = None


def _losango(t):
    """Bitmap de t x t (t multiplo de 8) com um losango cheio."""
    m = t // 2 - 1
    out = bytearray()
    for r in range(t):
        d = min(r, 2 * m - r)
        v = 0
        for x in range(m - d, m + d + 1):
            v |= 1 << (t - 1 - x)
        out += (v if d >= 0 else 0).to_bytes(t // 8, 'big')
    return bytes(out)


G, P = _losango(16), _losango(8)


def _tick(_):
    a = T.LCD.anima
    if a and not a.ocupada:
        if T.LCD.usando:
            a.perdeu = True                                    # o storage.py chama quando o cartao soltar os fios
        else:
            a.passo()


def _ligar(a):
    global _timer
    velho = T.LCD.anima
    if velho:
        velho.fim()
    T.LCD.usando = False
    T.LCD.anima = a
    try:
        from machine import Timer
        _timer = Timer(TIMER_ID)
        _timer.init(period=PASSO_MS, mode=Timer.PERIODIC, callback=_tick)
    except Exception:
        _timer = None                                          # sem Timer: anda so quando o texto muda


class _Base:
    tela = False                                               # True enquanto a propria espera desenha
    ocupada = False
    perdeu = False                                             # o Timer bateu com os fios em uso
    k = 0

    def fim(self):
        global _timer
        if T.LCD.anima is self:
            T.LCD.anima = None
            if _timer:
                _timer.deinit()
                _timer = None

    def losangos(self, x, y, n, larg, bmp, t, bg):
        """Anda um passo: o da frente aceso, dois atras apagando; vai e volta."""
        p = self.k % (2 * n - 2)
        ida = p < n
        p = p if ida else 2 * n - 2 - p
        v = -1 if ida else 1
        for i in range(n):
            q = (i - p) * v
            cor = tema.VERDE if q == 0 else tema.VERDE_ESC if 0 < q < 3 else tema.GRADE
            if self.cores.get(i) != cor:
                self.cores[i] = cor
                T.LCD.bitmap(x + i * larg, y, t, t, bmp, cor, bg)
        self.k += 1


class Mini(_Base):
    """Tres losangos pequenos num canto, sem mexer no resto da tela."""
    def __init__(self, x, y, bg):
        self.x, self.y, self.bg, self.cores = x, y, bg, {}
        _ligar(self)
        self.passo()

    def passo(self):
        self.losangos(self.x, self.y, 3, 10, P, 8, self.bg)

    def desenha(self):
        self.cores = {}

    def teclas(self, s):
        pass

    def __call__(self, s, progresso=None, cor=None):
        pass

    def escreve(self, s, cor=None):
        pass

    def feito(self, s, ok=True, cor=None):
        pass


class Espera(_Base):
    def __init__(self, titulo, oque='', rodape='aguarde', atraso=0):
        self.titulo, self.rodape, self.atraso = titulo, rodape, atraso
        self.t0 = time.ticks_ms()
        self.ls, self.f, self.cores, self.seg = [], None, {}, -1
        self.atual, self.cor = ui.sem_acento(oque), None
        self.visivel = False
        _ligar(self)
        if not atraso:
            self.desenha()

    # ---------- desenho ----------
    def desenha(self):
        """A tela inteira (tambem depois de uma janela por cima, como o alarme)."""
        self.ocupada = self.tela = True
        try:
            ui.screen(self.titulo, self.rodape)
            ui.quadro(8, 24, ui.W - 16, 60)
            self.cores, self.seg = {}, -1
            self.visivel = True
            self._texto()
            self._passos()
            self._barra()
            self._anda()
        finally:
            self.ocupada = self.tela = False

    def _texto(self):
        ls = ui.quebrar(self.atual, 36)[:2]
        for i in range(2):
            s = ls[i] if i < len(ls) else ''
            e = (36 - len(s)) // 2
            T.LCD.text(16, 54 + i * 12, ui.pad(' ' * e + s, 36), self.cor or tema.BRANCO, tema.PAINEL)

    def _passos(self, so_o_ultimo=False):
        ls = self.ls[-LINHAS:]
        for i, (s, cor, ok) in enumerate(ls):
            if so_o_ultimo and len(self.ls) <= LINHAS and i < len(ls) - 1:
                continue
            y = 92 + i * 12
            T.LCD.text(12, y, '+' if ok else '!', tema.VERDE if ok else tema.LARANJA, tema.FUNDO)
            T.LCD.text(28, y, ui.pad(s, 35), cor or tema.DIM, tema.FUNDO)

    def _barra(self):
        if self.f is not None:
            ui.barra(8, 200, 256, self.f, h=8)
            T.LCD.text(276, 200, '%3d%%' % int(100 * max(0.0, min(1.0, self.f))), tema.VERDE, tema.FUNDO)

    def _anda(self):
        self.losangos((ui.W - N * 24 + 8) // 2, 32, N, 24, G, 16, tema.PAINEL)
        s = time.ticks_diff(time.ticks_ms(), self.t0) // 1000
        if s != self.seg and len(self.rodape) < 30:
            self.seg = s
            t = '%d s' % s if s < 120 else '%d min' % (s // 60)
            T.LCD.text(ui.W - ui.X0 - 56, 229, ' ' * (7 - len(t)) + t, tema.DIM, tema.FUNDO)

    def teclas(self, s):
        """Troca o rodape."""
        self.rodape, self.seg = s, -1
        if self.visivel:
            self.ocupada = self.tela = True
            try:
                ui.footer(s)
            finally:
                self.ocupada = self.tela = False

    def passo(self):
        """Um quadro da animacao (chamado pelo Timer)."""
        if self.visivel:
            self._anda()
        elif time.ticks_diff(time.ticks_ms(), self.t0) > self.atraso:
            self.desenha()

    # ---------- uso ----------
    def __call__(self, s, progresso=None, cor=None):
        """Novo passo. O texto anterior vai para a lista, menos quando so os numeros mudaram ('12 KB' -> '40 KB')."""
        s = ui.sem_acento(str(s))
        mudou = s != self.atual
        guarda = self.atual and _sem_numeros(s) != _sem_numeros(self.atual)
        self.ocupada = True
        try:
            if guarda:
                b = self.atual.lower()
                ok = self.cor != tema.VERMELHO and not any([p in b for p in RUIM])
                self.ls.append((self.atual.rstrip('.'), self.cor, ok))
            self.atual, self.cor = s, cor
            nova = progresso is not None and (self.f is None or int(progresso * 100) != int(self.f * 100))
            if progresso is not None:
                self.f = progresso
            if self.visivel:
                if guarda:
                    self._passos(True)
                if mudou:
                    self._texto()
                if nova:
                    self._barra()
                if _timer is None:
                    self._anda()
        finally:
            self.ocupada = False

    def feito(self, s, ok=True, cor=None):
        """Troca o passo atual pelo resultado dele, direto na lista."""
        self.ocupada = True
        try:
            self.ls.append((ui.sem_acento(s), cor, ok))
            self.atual = ''
            if self.visivel:
                self._passos(True)
        finally:
            self.ocupada = False

    def escreve(self, s, cor=None):
        """Como a chamada direta, para quem passa a cor em segundo lugar."""
        self(s, None, cor)


def _sem_numeros(s):
    return ''.join([ch for ch in s if not '0' <= ch <= '9'])


def abrir(titulo, oque='', rodape='', atraso=0):
    """Espera na tela: continua a que ja estiver aberta ou abre uma nova.
    atraso (ms): so aparece se demorar mais que isso, para nao piscar nas esperas curtas."""
    a = T.LCD.anima
    if a:
        if oque:
            a(oque)
        if rodape:
            a.teclas(rodape)
        return a
    return Espera(titulo, oque, rodape or 'aguarde', atraso)


def mini(x=ui.W - ui.X0 - 28, y=229, bg=None):
    """Losangos pequenos por cima da tela atual; sem dizer onde, no canto do rodape. Encerre com .fim()."""
    return Mini(x, y, tema.FUNDO if bg is None else bg)
