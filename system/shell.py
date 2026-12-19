# shell.py — o "sistema": menu principal, gerenciador de arquivos e utilitários
# Chamado pelo main.py; no REPL, menu() volta para cá.

import os, gc, sys
import tema, ui, edit
import term as T
import storage

APP = 'Mirim'

SYSTEM = ('tema.py', 'boot.py', 'main.py', 'term.py', 'ui.py', 'edit.py', 'shell.py',
          'logo.py', 'sdcard.py', 'storage.py', 'icons.py', 'player.py', 'pn532.py', 'nfc.py', 'amiibo.py', 'amiitool.py',
          'web.py', 'microdot.py', 'bateria.py', 'canvas.py', 'tempo.py', 'tarefas.py', 'metricas.py',
          'relogio.py', 'estudo.py', 'gps.py', 'mapas.py', 'web_gps.py', 'gps_online.py', 'bussola.py', 'onibus.py', 'onibus_dados.py', 'web_onibus.py', 'web_estudo.py', 'acesso.py', 'telas.py', 'painel.py', 'espera.py', 'monitor.py', 'wifi.py', 'cartoes.py', 'quiz.py', 'contas.py', 'morse.py', 'circuitos.py', 'sql.py', 'sqlmini.py', 'concursos.py', 'pentest.py', 'pentest_lab.py', 'comandos.py', 'emergencia.py', 'emergencia_dados.py', 'ciclovias.py')   # nao aparecem na lista nem podem ser sobrescritos

FLASH, SD = '/', storage.MOUNT
OCIOSO_MIN = 3        # minutos sem teclas no menu para abrir o app Tempo como protetor de tela (0 = nunca)


def protetor():
    try:
        import tempo
        tempo.run(protetor=True)
    except Exception as e:
        print('protetor de tela:', e)


def py_files(where=FLASH):
    try:
        return sorted(f for f in os.listdir(where) if f.endswith('.py') and f not in SYSTEM)
    except OSError:
        return []


def path(where, name):
    return name if where == FLASH else where + '/' + name


def sd_tag():
    return ' [SD]' if storage.mounted() else ''


def fsize(name):
    try:
        return os.stat(name)[6]
    except OSError:
        return 0


def fmt_size(n):
    return '%dK' % (n // 1024) if n >= 1024 else '%dB' % n


# ---------------- Arquivos ----------------
def copy_file(src, dst):
    with open(src, 'rb') as a, open(dst, 'wb') as b:
        while True:
            chunk = a.read(512)
            if not chunk:
                break
            b.write(chunk)


def file_actions(where, name):
    full = path(where, name)
    other = SD if where == FLASH else FLASH
    other_label = 'cartao SD' if other == SD else 'flash'
    while True:
        items = ['Editar', 'Executar', 'Renomear', 'Apagar']
        if storage.mounted():
            items.append('Copiar para ' + other_label)
        items.append('Voltar')
        i = ui.menu(name, items, right=fmt_size(fsize(full)), spacing=2)
        if i is None or i == len(items) - 1:
            return
        if i == 0:
            edit.run(full)
        elif i == 1:
            edit.run_file(full)
        elif i == 2:
            new = ui.prompt('Renomear', 'Novo nome para ' + name + ':', name)
            if new and new != name:
                if not new.endswith('.py'):
                    new += '.py'
                if new in SYSTEM:
                    ui.message('Renomear', ['Nome reservado pelo sistema.'])
                    continue
                try:
                    os.rename(full, path(where, new))
                    return
                except OSError as e:
                    ui.message('Erro', ['Nao foi possivel renomear:', str(e)])
        elif i == 3:
            if ui.confirm('Apagar', 'Apagar %s? Nao da para desfazer.' % name):
                try:
                    os.remove(full)
                except OSError as e:
                    ui.message('Erro', [str(e)])
                return
        elif i == 4:
            dst = path(other, name)
            if name in os.listdir(other) and not ui.confirm('Copiar', name + ' ja existe no destino. Substituir?'):
                continue
            try:
                copy_file(full, dst)
                ui.message('Copiar', ['Copiado para ' + other_label + ':', dst])
            except OSError as e:
                ui.message('Erro', ['Nao foi possivel copiar:', str(e)])


def files():
    sel = 0
    while True:
        entries = [(FLASH, n) for n in py_files(FLASH)]
        if storage.mounted():
            entries += [(SD, n) for n in py_files(SD)]
        if not entries:
            ui.message('Arquivos', ['Nenhum programa ainda.', '',
                                    'Use "Novo programa" no menu', 'para criar o primeiro.'])
            return
        items = [ui.pad(n, 22) + ui.pad(fmt_size(fsize(path(w, n))), 7) + ('SD' if w == SD else 'flash')
                 for w, n in entries]
        i = ui.menu('Arquivos' + sd_tag(), items, right='%d arq' % len(entries),
                    sel=min(sel, len(items) - 1),
                    header=ui.pad('  Nome', 24) + ui.pad('Tam.', 7) + 'Onde')
        if i is None:
            return
        sel = i
        file_actions(*entries[i])


def new_program():
    where = FLASH
    if storage.mounted():
        i = ui.menu('Novo programa', ['Salvar na flash', 'Salvar no cartao SD'], spacing=2)
        if i is None:
            return
        where = SD if i == 1 else FLASH
    name = ui.prompt('Novo programa', 'Nome do arquivo (sem espacos):', 'prog1.py')
    if not name:
        return
    name = name.strip().replace(' ', '_')
    if not name.endswith('.py'):
        name += '.py'
    if name in SYSTEM:
        ui.message('Novo programa', [name + ' e um arquivo do sistema.', 'Escolha outro nome.'])
        return
    if name in os.listdir(where) and not ui.confirm('Novo programa', name + ' ja existe. Abrir?'):
        return
    edit.run(path(where, name))


# ---------------- Informações (estilo neofetch) ----------------
PALETTE = (tema.SEL, tema.VERMELHO, tema.LARANJA, tema.AMARELO, tema.VERDE, tema.AZUL, tema.ROXO, tema.BRANCO)

def uptime():
    import time
    s = time.ticks_ms() // 1000
    return '%dh %02dm %02ds' % (s // 3600, (s // 60) % 60, s % 60)

def _relogio_info():
    try:
        import relogio
        return relogio.descricao()
    except Exception:
        return '?'

def _bateria_linhas():
    try:
        import bateria
        return bateria.linhas()
    except Exception:
        return []


def info():
    import logo
    gc.collect()
    d = T.LCD
    ui.screen('Informacoes', 'Enter volta')
    # logo à esquerda
    lx, ly = ui.X0, ui.Y0 + 4
    d.bitmap(lx, ly, logo.W, logo.H, logo.DATA, tema.VERDE, ui.BG)
    # dados à direita
    col = (logo.W + 16) // 8 + 1
    try:
        st = os.statvfs('/')
        flash = '%dK/%dK' % (st[0] * st[3] // 1024, st[0] * st[2] // 1024)
    except Exception:
        flash = '?'
    try:
        import machine
        cpu = 'ESP32-S3 @ %dMHz' % (machine.freq() // 1_000_000)
    except Exception:
        cpu = 'ESP32-S3'
    ver = '.'.join(str(x) for x in sys.implementation.version[:3])
    rows = [
        ('mirim', 'pocket computer'),
        None,
        ('OS', 'Mirim 1.0'),
        ('Core', 'MicroPython ' + ver),
        ('Board', 'XIAO ESP32-S3'),
        ('CPU', cpu),
        ('RAM', ui.ram() + ' free'),
        ('Flash', flash + ' free'),
        ('SD card', '%dMB free' % (storage.free_kb() // 1024) if storage.mounted() else 'none'),
        ('Keyboard', 'CardKB I2C'),
        ('Uptime', uptime()),
        ('Clock', _relogio_info()),
    ] + _bateria_linhas() + [
        ('Programs', str(len(py_files()) + len(py_files(SD)))),
    ]
    r = 0
    for item in rows:
        if item is None:
            d.fill_rect(ui.X0 + col * 8, ui.Y0 + r * 8 + 1, (ui.COLS - col) * 8, 1, tema.LINHA)
            r += 1; continue
        k, v = item
        if k == 'mirim':
            ui.text(col, r, k, tema.VERDE, ui.BG)
            ui.text(col + len(k), r, '@', ui.DIM, ui.BG)
            ui.text(col + len(k) + 1, r, v, tema.VERDE, ui.BG)
        else:
            ui.text(col, r, k + ':', ui.DIM, ui.BG)
            ui.text(col + len(k) + 2, r, v, ui.FG, ui.BG)
        r += 2 if k != 'mirim' else 1
    # barra de cores (como no neofetch): as cores do tema
    for i, c in enumerate(PALETTE):
        d.fill_rect(lx + i * 11, ly + logo.H + 14, 11, 11, c)
    while True:
        if ui.getkey() in ('enter', 'esc'):
            return


def keytest():
    ui.screen('Teste de teclas', 'Esc sai')
    ui.text(0, 0, 'Aperte teclas para ver o codigo:')
    r = 2
    while True:
        k = ui.getkey()
        if k == 'esc':
            return
        if len(k) > 1:
            s = k
        else:
            s = '0x%02X %s' % (ord(k), repr(k) if 32 <= ord(k) < 127 else '')
        if r >= ui.ROWS:
            ui.clear_content(); r = 2
            ui.text(0, 0, 'Aperte teclas para ver o codigo:')
        ui.text(0, r, ui.pad(s, ui.COLS)); r += 1


# ---------------- tela de abertura ----------------
def splash(steps=None):
    """Logo centralizada + nome + barra de progresso. steps = lista de (texto, funcao)."""
    import logo, time
    d = T.LCD
    d.fill_rect(0, 0, T.W, T.H, ui.BG)
    lx = (T.W - logo.W) // 2
    ly = 22
    d.bitmap(lx, ly, logo.W, logo.H, logo.DATA, tema.VERDE, ui.BG)
    name = 'MIRIM'
    d.text((T.W - len(name) * 16) // 2, ly + logo.H + 10, name, tema.BRANCO, ui.BG, 2)
    sub = 'pocket computer'
    d.text((T.W - len(sub) * 8) // 2, ly + logo.H + 32, sub, ui.DIM, ui.BG)
    # frisos decorativos no topo e na base da tela
    ui.friso(0, 0, T.W, tema.VERDE_ESC, ui.BG)
    ui.friso(0, T.H - ui.FRISO_H, T.W, tema.VERDE_ESC, ui.BG)
    # barra de progresso: o friso vai sendo revelado da esquerda para a direita
    bw, bh = 256, ui.FRISO_H
    bx, by = (T.W - bw) // 2, T.H - 50
    d.fill_rect(bx - 3, by - 3, bw + 6, bh + 6, tema.VERDE_ESC)      # moldura
    d.fill_rect(bx, by, bw, bh, ui.BG)
    steps = steps or [('Iniciando', None)]
    n = len(steps)
    done = 0
    for i, (label, fn) in enumerate(steps):
        d.fill_rect(0, by + bh + 8, T.W, 8, ui.BG)
        d.text((T.W - len(label) * 8) // 2, by + bh + 8, label, ui.DIM, ui.BG)
        if fn:
            fn()
        else:
            time.sleep_ms(250)
        alvo = (bw * (i + 1) // n) // 8 * 8
        # anima o avanco em passos de 8 px para a barra "crescer"
        while done < alvo:
            done += 8
            ui.friso(bx, by, done, tema.VERDE, ui.BG)
            time.sleep_ms(12)
    time.sleep_ms(400)


# ---------------- menu principal ----------------
def sdcard_menu():
    while True:
        if storage.mounted():
            items = ['Desmontar (antes de retirar)', 'Voltar']
            st = '%dMB, %dK livres' % (storage.size_mb(), storage.free_kb())
        else:
            items = ['Montar cartao', 'Voltar']
            st = 'nao montado'
        i = ui.menu('Cartao SD', items, right=None, spacing=2, header=st)
        if i is None or i == 1:
            return
        if storage.mounted():
            storage.unmount()
            ui.message('Cartao SD', ['Desmontado. Pode retirar o cartao.'])
        else:
            if storage.mount():
                ui.message('Cartao SD', ['Montado em ' + SD,
                                         '%dMB, %dK livres' % (storage.size_mb(), storage.free_kb())])
            else:
                ui.message('Cartao SD', ['Nao foi possivel montar.', storage.error, '',
                                         'Confira: cartao inserido, FAT32,', 'fios CS/MOSI/CLK/MISO.'])


def reiniciar():
    if ui.confirm('Reiniciar', 'Reiniciar a placa agora?'):
        _salvar_hora(True)
        import machine
        machine.reset()


def config():
    """Configuracoes: Info, Wi-Fi, Metricas da IA, Terminal, Teclas, Cartao SD e Reiniciar num submenu de icones.
    Devolve 'terminal' quando a pessoa escolhe o Terminal (o menu principal sai para o REPL)."""
    import icons
    def metricas():
        import metricas as m
        m.run()
    def rede():
        sys.modules.pop('wifi', None)          # abre sempre a versao gravada mais recente
        import wifi
        wifi.run()
    itens = [('Info', 'info', info), ('Wi-Fi', 'wifi', rede), ('Metricas', 'metricas', metricas), ('Terminal', 'terminal', None),
             ('Teclas', 'teclas', keytest), ('Cartao SD', 'cartao', sdcard_menu), ('Reiniciar', 'reiniciar', reiniciar)]
    sel = 0
    while True:
        i = ui.icon_menu('Configuracoes' + sd_tag(), [(r, icons.ICONES.get(n) or icons.ICONES['info']) for r, n, _ in itens],
                         sel=sel, foot='Setas movem  Enter abre  Esc volta')
        if i is None:
            return None
        sel = i
        if itens[i][2] is None:
            return 'terminal'
        itens[i][2]()


def categoria(titulo, itens):
    """Submenu de icones do menu principal. itens = [(rotulo, icone, modulo, outros modulos a recarregar), ...]"""
    import icons
    sel = 0
    while True:
        i = ui.icon_menu(titulo + sd_tag(), [(r, icons.ICONES.get(n) or icons.ICONES['info']) for r, n, _, _ in itens],
                         sel=sel, cols=min(4, len(itens)), foot='Setas movem  Enter abre  Esc volta')
        if i is None:
            return
        sel = i
        _, _, nome, junto = itens[i]
        for m in (nome,) + junto:                         # abre sempre a versao gravada mais recente
            sys.modules.pop(m, None)
        __import__(nome).run()


CATEGORIAS = {
    'Estudo': [('Python', 'python', 'estudo', ()), ('Cartoes', 'cartoes', 'cartoes', ('painel',)),
               ('Contas', 'contas', 'contas', ('quiz', 'painel')), ('Terminal', 'terminal', 'comandos', ('cartoes', 'painel')),
               ('Morse', 'morse', 'morse', ('quiz', 'painel')), ('Circuitos', 'circuitos', 'circuitos', ('quiz', 'painel')),
               ('SQL', 'sql', 'sql', ('sqlmini', 'quiz', 'painel')),
               ('Concursos', 'concursos', 'concursos', ('quiz', 'painel')),
               ('Pentest', 'pentest', 'pentest', ('pentest_lab', 'cartoes', 'quiz', 'painel'))],
    'Brasilia': [('Rotas', 'gps', 'gps', ('gps_online', 'mapas', 'bussola', 'ciclovias', 'telas')),
                 ('Onibus', 'onibus', 'onibus', ('onibus_dados', 'telas')),
                 ('SOS DF', 'sos', 'emergencia', ('emergencia_dados', 'painel', 'onibus_dados', 'gps', 'gps_online', 'mapas',
                                                  'bussola', 'telas'))],
}


def _salvar_hora(forcar=False):
    try:
        import relogio
        relogio.salvar() if forcar else relogio.salvar_se_preciso()
    except Exception:
        pass


def main():
    sel = 0
    while True:
        _salvar_hora()                                    # guarda a ultima hora conhecida na flash
        try:
            import icons
            def I(n):                                     # icone que faltar vira o generico
                return icons.ICONES.get(n) or icons.ICONES['info']
            itens = ['Arquivos', 'Novo', 'Amiibo', 'Web', 'Tempo', 'Tarefas', 'Estudo', 'Brasilia', 'Config']
            ic = {'Amiibo': 'nfc'}
            i = ui.icon_menu(APP + sd_tag(), [(n, I(ic.get(n, n.lower()))) for n in itens], sel=sel,
                             idle_ms=OCIOSO_MIN * 60_000 if OCIOSO_MIN else None, on_idle=protetor, inicio=True)
            if i is None:
                continue
            sel = i
            nome = itens[i]
            if nome == 'Arquivos':
                files()
            elif nome == 'Novo':
                new_program()
            elif nome == 'Amiibo':
                import amiibo
                amiibo.run()
            elif nome == 'Web':
                for m in [m for m in sys.modules if m == 'web' or m.startswith('web_')]:
                    del sys.modules[m]            # abre sempre a versao gravada mais recente (paginas novas sem reiniciar)
                import web
                web.run()
            elif nome == 'Tempo':
                import tempo
                tempo.run()
            elif nome == 'Tarefas':
                import tarefas
                tarefas.run()
            elif nome in CATEGORIAS:
                categoria(nome, CATEGORIAS[nome])
            elif nome == 'Config':
                if config() == 'terminal':                # Terminal fica dentro de Config
                    T.TERM.clear()
                    print('Terminal Python. menu() volta ao menu.')
                    return
        except KeyboardInterrupt:      # Ctrl+C perdido (ex.: panico fora de hora) nao derruba o menu
            ui.flush_keys()