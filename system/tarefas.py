# tarefas.py — lista de tarefas (to-do) do Mirim com alarme
#
# Arquivo: /sd/tarefas.json (ou /tarefas.json na flash). Cada tarefa:
#   {"id": 3, "titulo": "Reuniao", "data": "2026-11-26", "hora": "14:30", "feita": false, "alarmado": false}
#
# Cadastro: pela interface web (app Web > tarefas) ou pela tela do Mirim (tecla N).
# Alarme: um timer confere a cada 20 s; na hora, uma janela aparece por cima de qualquer tela
# (menu, editor, Tempo...) com a tarefa — Enter marca concluida, Esc so fecha.
# O relogio precisa estar acertado (NTP, feito pelos apps Web e Tempo ao conectar).

import os, time, json
import tema, ui, storage
import term as T
W, H = T.W, T.H

ARQ = (storage.MOUNT if storage.mounted() else '') + '/tarefas.json'
FUSO_PADRAO = -4
_lista = None
_timer = None
alarme_pendente = []          # ids de tarefas na hora, esperando a janela


# ---------------- dados ----------------
_fuso = None


def fuso():
    """Fuso local em horas. Lido do tempo.json uma vez e guardado em memoria: o timer do alarme
    NUNCA pode acessar o cartao SD (ele divide o SPI com o display e travaria o Mirim)."""
    global _fuso
    if _fuso is None:
        _fuso = FUSO_PADRAO
        for p in (storage.MOUNT + '/tempo.json', '/tempo.json'):
            try:
                with open(p) as f:
                    _fuso = int(json.load(f).get('fuso', FUSO_PADRAO))
                break
            except (OSError, ValueError):
                pass
    return _fuso


def definir_fuso(h):
    """Chamado pelo app Tempo quando o fuso muda."""
    global _fuso
    _fuso = int(h)


def agora():
    """time.localtime() no fuso local (o RTC fica em UTC depois do NTP)."""
    return time.localtime(time.time() + fuso() * 3600)


def relogio_ok():
    return agora()[0] >= 2024


def carregar():
    global _lista
    if _lista is None:
        try:
            with open(ARQ) as f:
                _lista = json.load(f)
        except (OSError, ValueError):
            _lista = []
    return _lista


def salvar():
    try:
        with open(ARQ, 'w') as f:
            json.dump(_lista, f)
    except OSError as e:
        print('tarefas: nao salvou', e)


def adicionar(titulo, data, hora):
    """data 'AAAA-MM-DD', hora 'HH:MM'. Devolve a tarefa."""
    l = carregar()
    novo_id = max([t['id'] for t in l], default=0) + 1
    t = {'id': novo_id, 'titulo': titulo.strip()[:40], 'data': data, 'hora': hora, 'feita': False, 'alarmado': False}
    l.append(t)
    salvar()
    return t


def por_id(i):
    for t in carregar():
        if t['id'] == i:
            return t
    return None


def marcar(i, feita=True):
    t = por_id(i)
    if t:
        t['feita'] = feita
        salvar()
    return t


def apagar(i):
    global _lista
    _lista = [t for t in carregar() if t['id'] != i]
    salvar()


def chave(t):
    return t['data'] + ' ' + t['hora']


def ordenadas():
    return sorted(carregar(), key=chave)


def hoje_str():
    a = agora()
    return '%04d-%02d-%02d' % (a[0], a[1], a[2])


def do_dia(data=None):
    data = data or hoje_str()
    return [t for t in ordenadas() if t['data'] == data]


def pendentes():
    return [t for t in ordenadas() if not t['feita']]


def validar(data, hora):
    try:
        a, m, d = (int(x) for x in data.split('-'))
        h, mi = (int(x) for x in hora.split(':'))
        assert 2000 <= a <= 2100 and 1 <= m <= 12 and 1 <= d <= 31 and 0 <= h <= 23 and 0 <= mi <= 59
        return '%04d-%02d-%02d' % (a, m, d), '%02d:%02d' % (h, mi)
    except (ValueError, AssertionError, AttributeError):
        return None, None


# ---------------- alarme ----------------
def _vencidas():
    if not relogio_ok():
        return []
    a = agora()
    agora_s = '%04d-%02d-%02d %02d:%02d' % (a[0], a[1], a[2], a[3], a[4])
    return [t for t in carregar() if not t['feita'] and not t['alarmado'] and chave(t) <= agora_s]


def _checar(_=None):
    """Chamado pelo timer a cada 20 s. So usa dados em memoria (nada de cartao SD nem display)."""
    if _lista is None or _fuso is None:
        return                                   # ainda nao carregado pelo main (nunca ler arquivo aqui)
    try:
        v = _vencidas()
        if v and not alarme_pendente:
            for t in v:
                alarme_pendente.append(t['id'])
            t = v[0]
            T.LCD.aviso = '! %s %s' % (t['hora'], ui.sem_acento(t['titulo'])[:18])   # faixa no topo da tela
            T.KB.queue += b'\x1b[Z'                 # ui.getkey() devolve 'alarme'
            os.dupterm_notify(None)
    except Exception as e:
        print('alarme:', e)


def iniciar_alarme(periodo_s=20):
    """Liga o timer de alarme (chamado uma vez no main.py)."""
    global _timer
    from machine import Timer
    carregar()
    fuso()
    if _timer is None:
        _timer = Timer(2)
        _timer.init(period=periodo_s * 1000, mode=Timer.PERIODIC, callback=_checar)


AMARELO, VERDE, VERMELHO, BRANCO, PRETO = tema.AMARELO, tema.VERDE, tema.VERMELHO, tema.BRANCO, tema.PAINEL


def _moldura(d, x, y, w, h, cor):
    for e in range(3):
        d.fill_rect(x + e, y + e, w - 2 * e, 1, cor); d.fill_rect(x + e, y + h - 1 - e, w - 2 * e, 1, cor)
        d.fill_rect(x + e, y + e, 1, h - 2 * e, cor); d.fill_rect(x + w - 1 - e, y + e, 1, h - 2 * e, cor)


def _icone_alerta(d, x, y, cor):
    """Triangulo com exclamacao (24 px), em `cor`."""
    d.fill_rect(x, y, 26, 26, PRETO)
    for r in range(22):
        d.fill_rect(x + 12 - r // 2, y + 2 + r, (r // 2) * 2 + 1, 1, cor)
    d.fill_rect(x + 11, y + 8, 3, 9, PRETO)
    d.fill_rect(x + 11, y + 19, 3, 3, PRETO)


def _icone_ok(d, x, y, cor):
    """Circulo com um 'certo' dentro."""
    d.fill_rect(x, y, 26, 26, PRETO)
    for dy in range(-11, 12):
        dx = int((121 - dy * dy) ** 0.5)
        d.fill_rect(x + 12 - dx, y + 12 + dy, 2 * dx + 1, 1, cor)
    for k in range(5):
        d.fill_rect(x + 6 + k, y + 12 + k, 2, 2, PRETO)
    for k in range(9):
        d.fill_rect(x + 10 + k, y + 16 - k, 2, 2, PRETO)


def _icone_x(d, x, y, cor):
    d.fill_rect(x, y, 26, 26, PRETO)
    for k in range(18):
        d.fill_rect(x + 4 + k, y + 4 + k, 3, 3, cor)
        d.fill_rect(x + 20 - k, y + 4 + k, 3, 3, cor)


def mostrar_alarme():
    """Janela modal da tarefa na hora: borda AMARELA com triangulo de alerta.
    Enter -> concluida: borda VERDE, icone de certo, fecha sozinha.
    Esc   -> nao concluida: borda VERMELHA; Esc de novo fecha (Enter ainda conclui)."""
    T.LCD.aviso = None
    while alarme_pendente:
        t = por_id(alarme_pendente[0])
        alarme_pendente.pop(0)
        if t is None:
            continue
        t['alarmado'] = True
        salvar()
        d = T.LCD
        x, y, w, h = 16, 52, ui.W - 32, 126
        for i in range(3):                                     # chama a atencao: pisca
            d.fill_rect(x, y, w, h, AMARELO if i % 2 == 0 else PRETO)
            time.sleep_ms(100)
        d.fill_rect(x, y, w, h, PRETO)
        titulo = ui.sem_acento(t['titulo'])

        def tela(cor, icone, rotulo, rodape):
            _moldura(d, x, y, w, h, cor)
            icone(d, x + 12, y + 12, cor)
            d.text(x + 46, y + 12, rotulo, cor, PRETO)
            d.text(x + 46, y + 26, '%s/%s  %s' % (t['data'][8:], t['data'][5:7], t['hora']), BRANCO, PRETO)
            d.fill_rect(x + 10, y + 44, w - 20, 1, cor)
            d.text(x + 12, y + 54, titulo[:34], BRANCO, PRETO)
            d.text(x + 12, y + 66, titulo[34:68], BRANCO, PRETO)
            d.fill_rect(x + 12, y + 100, w - 24, 8, PRETO)
            d.text(x + 12, y + 100, rodape, ui.DIM, PRETO)

        tela(AMARELO, _icone_alerta, 'TAREFA AGORA', 'Enter concluida   Esc ainda nao')
        estado = 'alerta'
        while True:
            k = ui.getkey()
            if k == 'enter':
                marcar(t['id'], True)
                tela(VERDE, _icone_ok, 'CONCLUIDA', '')
                time.sleep_ms(900)
                break
            if k == 'esc':
                if estado == 'alerta':
                    estado = 'pendente'
                    tela(VERMELHO, _icone_x, 'NAO CONCLUIDA', 'Esc fecha   Enter conclui')
                else:
                    break


# ---------------- app na tela (modo calendario e modo agenda, colorido) ----------------
import canvas

C_BRANCO = tema.tela(tema.BRANCO)
C_VERDE = tema.tela(tema.VERDE)
C_FUNDO = tema.tela(tema.FUNDO)
C_BARRA = tema.tela(tema.PAINEL)
C_TEXTO = tema.tela(tema.TXT)
C_FRACO = tema.tela(tema.DIM)
C_LINHA = tema.tela(tema.LINHA)
C_HOJE = tema.tela(tema.VERDE_ESC)
C_SEL = tema.tela(tema.SEL)
C_PEND = tema.tela(tema.AZUL)
C_FEITA = tema.tela(tema.VERDE)
C_ATRASO = tema.tela(tema.VERMELHO)
C_CHIP = tema.tela(tema.LARANJA)
MESES = ('Janeiro', 'Fevereiro', 'Marco', 'Abril', 'Maio', 'Junho', 'Julho', 'Agosto',
         'Setembro', 'Outubro', 'Novembro', 'Dezembro')
DIAS = ('Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sab', 'Dom')
c = None


def dias_no_mes(ano, mes):
    if mes == 2:
        return 29 if (ano % 4 == 0 and ano % 100 != 0) or ano % 400 == 0 else 28
    return 30 if mes in (4, 6, 9, 11) else 31


def dia_semana(ano, mes, dia):
    """0 = segunda ... 6 = domingo (algoritmo de Sakamoto, sem depender do RTC)."""
    t = (0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4)
    if mes < 3:
        ano -= 1
    dow = (ano + ano // 4 - ano // 100 + ano // 400 + t[mes - 1] + dia) % 7   # 0 = domingo
    return (dow + 6) % 7


def data_str(ano, mes, dia):
    return '%04d-%02d-%02d' % (ano, mes, dia)


def cor_tarefa(t, hoje):
    if t['feita']:
        return C_FEITA
    if chave(t) < hoje:
        return C_ATRASO
    return C_PEND


def barra_topo(titulo, direita=''):
    c.text(ui.MARCA, 6, 4, C_FRACO)
    c.text(ui.sem_acento(titulo).upper(), 6 + len(ui.MARCA) * 8, 4, C_BRANCO)
    c.hline(4, 14, W - 8, C_LINHA)
    if direita:
        c.text(direita, W - 6 - len(direita) * 8, 4, C_VERDE)


def rodape(txt):
    c.rect(0, 224, W, 16, C_FUNDO, True)
    c.hline(4, 224, W - 8, C_LINHA)
    c.text(txt[:38], 6, 229, C_FRACO)


def nova_tarefa(data_padrao=None):
    titulo = ui.prompt('Nova tarefa', 'Descricao:')
    if not titulo:
        return False
    a = agora()
    data = ui.prompt('Nova tarefa', 'Data (AAAA-MM-DD):', data_padrao or hoje_str())
    if data is None:
        return False
    hora = ui.prompt('Nova tarefa', 'Hora (HH:MM):', '%02d:%02d' % ((a[3] + 1) % 24, 0))
    if hora is None:
        return False
    d, h = validar(data, hora)
    if not d:
        ui.message('Nova tarefa', ['Data ou hora invalida.', 'Use AAAA-MM-DD e HH:MM.'])
        return False
    adicionar(titulo, d, h)
    return True


# ---- modo calendario ----
def desenhar_calendario(ano, mes, dia_sel):
    c.fill(C_FUNDO)
    a = agora()
    hoje = hoje_str()
    agora_s = hoje + ' %02d:%02d' % (a[3], a[4])
    barra_topo('%s %d' % (MESES[mes - 1], ano), '%02d:%02d' % (a[3], a[4]))
    # cabecalho dos dias
    cw, x0, y0, ch = 44, 6, 26, 27
    for i, d in enumerate(DIAS):
        c.text(d[:1], x0 + i * cw + cw // 2 - 4, y0, C_FRACO if i < 5 else C_CHIP)
    y0 += 11
    primeiro = dia_semana(ano, mes, 1)
    n = dias_no_mes(ano, mes)
    por_dia = {}
    for t in carregar():
        if t['data'][:7] == '%04d-%02d' % (ano, mes):
            por_dia.setdefault(int(t['data'][8:]), []).append(t)
    # grade
    for i in range(7):
        c.vline(x0 + i * cw, y0, ch * 6, C_LINHA)
    c.vline(x0 + 7 * cw, y0, ch * 6, C_LINHA)
    for r in range(7):
        c.hline(x0, y0 + r * ch, 7 * cw, C_LINHA)
    for d in range(1, n + 1):
        pos = primeiro + d - 1
        col, lin = pos % 7, pos // 7
        x, y = x0 + col * cw, y0 + lin * ch
        ds = data_str(ano, mes, d)
        if d == dia_sel:
            c.rect(x + 1, y + 1, cw - 1, ch - 1, C_SEL, True)
        if ds == hoje:
            c.rect(x + 2, y + 2, 18, 11, C_HOJE, True)
            c.text('%2d' % d, x + 3, y + 4, C_BRANCO)
        else:
            c.text('%2d' % d, x + 3, y + 4, C_TEXTO if col < 5 else C_CHIP)
        ts = por_dia.get(d, [])
        # ate 4 pontos coloridos (pendente / feita / atrasada); mais que isso vira numero
        for k, t in enumerate(ts[:4]):
            c.rect(x + 4 + k * 9, y + 17, 7, 6, cor_tarefa(t, agora_s), True)
        if len(ts) > 4:
            c.text('+%d' % (len(ts) - 4), x + 24, y + 16, C_FRACO)
    # resumo do dia selecionado, embaixo (ate 2 linhas)
    ys = y0 + ch * 6 + 3
    ts = sorted(por_dia.get(dia_sel, []), key=chave)
    if ts:
        for k, t in enumerate(ts[:2]):
            c.rect(6, ys + k * 11, 6, 8, cor_tarefa(t, agora_s), True)
            c.text('%s %s' % (t['hora'], ui.sem_acento(t['titulo'])[:28]), 16, ys + k * 11, C_TEXTO if not t['feita'] else C_FRACO)
        if len(ts) > 2:
            c.text('+%d' % (len(ts) - 2), 290, ys, C_FRACO)
    else:
        c.text('%02d/%02d: sem tarefas' % (dia_sel, mes), 6, ys, C_FRACO)
    rodape('setas  Enter  N nova  T agenda  Esc')
    c.show()


# ---- modo agenda (lista) ----
def itens_agenda(so_pendentes=False):
    """Lista plana: ('dia', data) e ('tarefa', t), ordenada, de hoje em diante (atrasadas primeiro)."""
    hoje = hoje_str()
    out = []
    atual = None
    lista = [t for t in ordenadas() if not so_pendentes or not t['feita']]
    for t in lista:
        if t['data'] < hoje and t['feita']:
            continue                                  # concluidas antigas ficam fora
        if t['data'] != atual:
            atual = t['data']
            out.append(('dia', atual))
        out.append(('tarefa', t))
    return out


def desenhar_agenda(itens, sel, topo):
    c.fill(C_FUNDO)
    a = agora()
    hoje = hoje_str()
    agora_s = hoje + ' %02d:%02d' % (a[3], a[4])
    pend = sum(1 for k, t in itens if k == 'tarefa' and not t['feita'])
    barra_topo('Agenda', '%d pend.' % pend)
    y = 26
    linhas = (H - 12 - 26) // 14
    for i in range(topo, min(len(itens), topo + linhas)):
        tipo, v = itens[i]
        if tipo == 'dia':
            ano, mes, d = (int(x) for x in v.split('-'))
            rot = 'Hoje' if v == hoje else ('Atrasadas' if v < hoje else DIAS[dia_semana(ano, mes, d)])
            c.rect(4, y, W - 8, 13, C_BARRA, True)
            c.text('%s, %02d de %s' % (rot, d, MESES[mes - 1][:3].lower()), 8, y + 3, C_VERDE if v == hoje else C_FRACO)
        else:
            t = v
            cor = cor_tarefa(t, agora_s)
            if i == sel:
                c.rect(4, y, W - 8, 13, C_SEL, True)
                c.rect(4, y, 3, 13, C_VERDE, True)
            c.rect(8, y + 2, 9, 9, cor, t['feita'])   # caixa: cheia se feita
            c.rect(8, y + 2, 9, 9, cor)
            if t['feita']:
                c.line(10, y + 6, 12, y + 9, C_FUNDO); c.line(12, y + 9, 16, y + 3, C_FUNDO)
            c.rect(24, y + 1, 44, 11, cor, True)
            c.text(t['hora'], 26, y + 3, C_FUNDO)
            c.text(ui.sem_acento(t['titulo'])[:30], 74, y + 3, C_FRACO if t['feita'] else C_TEXTO)
        y += 14
    if not itens:
        c.text('Nenhuma tarefa. N cria uma.', 8, 40, C_FRACO)
    rodape('Enter conclui  N nova  D apaga  T mes')
    c.show()


def run():
    global c
    c = canvas.Canvas()
    a = agora()
    ano, mes, dia = a[0], a[1], a[2]
    modo = 'cal'
    sel = 0
    topo = 0
    try:
        while True:
            if not relogio_ok():
                ui.message('Tarefas', ['Relogio nao acertado (sem NTP).', 'Abra o app Web ou Tempo com rede', 'para os alarmes funcionarem.'])
                return
            if modo == 'cal':
                desenhar_calendario(ano, mes, dia)
                k = ui.getkey()
                if k == 'esc':
                    return
                if k == 'right':
                    dia += 1
                    if dia > dias_no_mes(ano, mes):
                        dia = 1; mes += 1
                        if mes > 12: mes = 1; ano += 1
                elif k == 'left':
                    dia -= 1
                    if dia < 1:
                        mes -= 1
                        if mes < 1: mes = 12; ano -= 1
                        dia = dias_no_mes(ano, mes)
                elif k == 'down':
                    dia = min(dia + 7, dias_no_mes(ano, mes))
                elif k == 'up':
                    dia = max(dia - 7, 1)
                elif k in ('n', 'N'):
                    nova_tarefa(data_str(ano, mes, dia))
                elif k in ('t', 'T', 'enter'):
                    modo = 'lista'
                    itens = itens_agenda()
                    # posiciona na primeira tarefa do dia escolhido
                    alvo = data_str(ano, mes, dia)
                    sel = 0
                    for i, (tipo, v) in enumerate(itens):
                        if tipo == 'tarefa' and v['data'] >= alvo:
                            sel = i; break
                    topo = max(0, sel - 2)
            else:
                itens = itens_agenda()
                tarefas_idx = [i for i, (tp, _) in enumerate(itens) if tp == 'tarefa']
                if tarefas_idx and sel not in tarefas_idx:
                    sel = min(tarefas_idx, key=lambda i: abs(i - sel))
                linhas = (H - 12 - 26) // 14
                if sel < topo: topo = max(0, sel - 1)
                if sel >= topo + linhas: topo = sel - linhas + 1
                desenhar_agenda(itens, sel, topo)
                k = ui.getkey()
                if k == 'esc':
                    return
                if k == 'down' and tarefas_idx:
                    sel = tarefas_idx[min(len(tarefas_idx) - 1, tarefas_idx.index(sel) + 1)]
                elif k == 'up' and tarefas_idx:
                    sel = tarefas_idx[max(0, tarefas_idx.index(sel) - 1)]
                elif k == 'enter' and tarefas_idx:
                    t = itens[sel][1]
                    marcar(t['id'], not t['feita'])
                elif k in ('d', 'D') and tarefas_idx:
                    t = itens[sel][1]
                    if ui.confirm('Apagar', ui.sem_acento(t['titulo'])[:36] + '?'):
                        apagar(t['id'])
                elif k in ('n', 'N'):
                    nova_tarefa()
                elif k in ('t', 'T'):
                    modo = 'cal'
                    if tarefas_idx:
                        t = itens[sel][1]
                        ano, mes, dia = (int(x) for x in t['data'].split('-'))
    finally:
        c = None