# wifi.py — app "Wi-Fi" (Config > Wi-Fi): ve as redes por perto, pede a senha e conecta, como num celular
#
# As redes ficam no wifi.json (cartao ou flash). A ultima conectada e a principal, a que os outros
# apps usam ("ssid" e "senha"); as anteriores vao para "redes" e conectam sem pedir a senha de novo:
#     {"ssid": "casa", "senha": "...", "redes": [{"ssid": "trabalho", "senha": "..."}]}
# A senha so e guardada depois que a conexao da certo. Sair do app nao desliga o Wi-Fi.

import os, json, time
import ui, tema, storage

ESPERA_S = 25                 # tempo maximo tentando conectar
MAX_REDES = 20                # redes lembradas
ABERTA, WEP, OWE = 0, 1, 9    # tipos de seguranca do scan; os outros pedem senha de 8 letras ou mais
EMPRESA = (5, 10, 13, 14, 15, 16)     # com usuario e senha (802.1X): o MicroPython nao conecta
OCIOSO, CONECTANDO, CONECTADO = 1000, 1001, 1010


# ---------------- redes salvas ----------------
def _arquivos():
    return (storage.MOUNT + '/wifi.json', '/wifi.json')


def _le(p):
    try:
        with open(p) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _lista(d):
    """[(ssid, senha), ...] de um wifi.json, a principal primeiro."""
    out = []
    for r in [d] + list(d.get('redes') or []):
        if r.get('ssid') and r['ssid'] not in [s for s, _ in out]:
            out.append((r['ssid'], r.get('senha', '')))
    return out


def _grava(p, d, lista):
    d = dict(d)
    for k in ('ssid', 'senha', 'redes'):
        d.pop(k, None)
    if lista:
        d['ssid'], d['senha'] = lista[0]
        if len(lista) > 1:
            d['redes'] = [{'ssid': s, 'senha': k} for s, k in lista[1:MAX_REDES]]
    with open(p + '.novo', 'w') as f:          # so troca o arquivo depois de escrever tudo
        json.dump(d, f)
    try:
        os.remove(p)
    except OSError:
        pass
    os.rename(p + '.novo', p)


def salvas():
    """{ssid: senha} de todas as redes lembradas."""
    out = {}
    for p in _arquivos():
        for s, k in _lista(_le(p)):
            out.setdefault(s, k)
    return out


def salvar(ssid, senha):
    """Guarda a rede como principal; as outras continuam lembradas."""
    p = _arquivos()[0 if storage.mounted() else 1]
    d = _le(p)
    _grava(p, d, [(ssid, senha)] + [r for r in _lista(d) if r[0] != ssid])


def esquecer(ssid):
    for p in _arquivos():
        d = _le(p)
        ls = _lista(d)
        if ssid in [s for s, _ in ls]:
            _grava(p, d, [r for r in ls if r[0] != ssid])


# ---------------- radio ----------------
def _sta():
    import network
    sta = network.WLAN(network.STA_IF)
    sta.active(True)
    return sta


def rede_atual(sta):
    """Nome da rede conectada ou ''."""
    try:
        if sta.isconnected():
            s = sta.config('ssid')
            return s if isinstance(s, str) else s.decode('utf-8', 'replace')
    except (OSError, ValueError):
        pass
    return ''


def procurar(sta):
    """[(ssid, sinal, canal, seguranca), ...], a mais forte primeiro, uma linha por nome. Nomes ocultos ficam fora."""
    melhor = {}
    for r in sta.scan():
        try:
            s = r[0].decode('utf-8')
        except ValueError:                     # nome fora do UTF-8: nao da para guardar no json
            continue
        if s and (s not in melhor or r[3] > melhor[s][1]):
            melhor[s] = (s, r[3], r[2], r[4])
    return sorted(melhor.values(), key=lambda r: -r[1])


def motivo(st):
    """Status do radio -> (texto, a culpa pode ser da senha?)."""
    if st in (202, 15, 204, 2):
        return 'Senha errada ou recusada pela rede.', True
    if st in (201, 212):
        return 'A rede sumiu ou o sinal esta muito fraco.', False
    if st in (210, 211):
        return 'A seguranca desta rede nao e aceita.', False
    if st in (200, 203):
        return 'O roteador nao respondeu.', False
    if st in (OCIOSO, CONECTANDO):
        return 'A rede demorou demais para responder.', False
    return 'Nao conectou (codigo %s).' % st, False


def ligar(sta, ssid, senha, espera_s=ESPERA_S):
    """Conecta. Devolve ('', False), ('cancelado', False) ou (motivo, culpa_da_senha)."""
    import relogio
    try:
        sta.disconnect()
        time.sleep_ms(200)
    except OSError:
        pass
    try:
        sta.config(reconnects=2)               # com senha errada, desiste em vez de insistir para sempre
    except (OSError, ValueError):
        pass
    try:
        erro = relogio.conectar_sta(sta, ssid, senha)
        if erro:
            return 'Erro no Wi-Fi: ' + erro, False
        t0 = time.ticks_ms()
        ruim, desde = None, t0
        while time.ticks_diff(time.ticks_ms(), t0) < espera_s * 1000:
            if sta.isconnected():
                return '', False
            st = sta.status()
            if st in (OCIOSO, CONECTANDO, CONECTADO):
                ruim = None
            elif st != ruim:
                ruim, desde = st, time.ticks_ms()
            elif time.ticks_diff(time.ticks_ms(), desde) > 4000:       # o mesmo erro por 4 s: nao vai mais
                break
            if ui.key_available() and ui.getkey() == 'esc':
                return 'cancelado', False
            time.sleep_ms(200)
        return motivo(sta.status())
    finally:
        try:
            sta.config(reconnects=-1)
        except (OSError, ValueError):
            pass


# ---------------- telas ----------------
def _barras(x, y, dbm, bg):
    """Sinal em quatro barrinhas."""
    n = 4 if dbm >= -55 else 3 if dbm >= -67 else 2 if dbm >= -78 else 1
    for i in range(4):
        h = 3 + i * 3
        ui.lcd().fill_rect(x + i * 4, y + 12 - h, 3, h,
                           (tema.VERDE if n > 1 else tema.LARANJA) if i < n else tema.LINHA if bg != tema.SEL else tema.VERDE_ESC)


def _cadeado(x, y, cor, bg):
    d = ui.lcd()
    d.fill_rect(x + 2, y, 6, 6, cor)
    d.fill_rect(x + 4, y + 2, 2, 4, bg)
    d.fill_rect(x, y + 5, 10, 7, cor)


def lista(redes, atual, guardadas, sel=0):
    """Lista das redes. Devolve o indice (len(redes) = outra rede), 'r' ou None (Esc)."""
    d = ui.lcd()
    n_it = len(redes) + 1
    y0, alt = ui.Y0 + 16, 18
    linhas = (ui.Y_FIM - y0) // alt
    topo = 0
    feito = {}

    def base():
        ui.screen('Wi-Fi', 'Enter escolhe   R procura   Esc volta')
        s = 'Conectado em ' + ui.sem_acento(atual) if atual else 'Nao conectado'
        d.text(ui.X0, ui.Y0 + 1, s[:ui.COLS], tema.VERDE if atual else tema.DIM, tema.FUNDO)
        d.fill_rect(4, ui.Y0 + 12, ui.W - 8, 1, tema.LINHA)
        feito.clear()

    def linha(i, n):
        y = y0 + i * alt
        bg = tema.SEL if n == sel else tema.FUNDO
        d.fill_rect(4, y, ui.W - 14, alt - 1, bg)
        if n >= n_it:
            return
        if n == sel:
            d.fill_rect(4, y, 3, alt - 1, tema.VERDE)
        if n == n_it - 1:
            d.text(34, y + 5, 'Outra rede (nome oculto)...', tema.VERDE if n == sel else tema.DIM, bg)
            return
        s, dbm, _, seg = redes[n]
        _barras(13, y + 2, dbm, bg)
        d.text(34, y + 5, ui.sem_acento(s)[:22], tema.VERDE if n == sel or s == atual else tema.TXT, bg)
        marca = 'conectada' if s == atual else 'salva' if s in guardadas else ''
        if marca:
            d.text(286 - 8 * len(marca), y + 5, marca, tema.VERDE if s == atual else tema.DIM, bg)
        if seg != ABERTA and seg != OWE:
            _cadeado(294, y + 3, tema.DIM, bg)
    base()
    while True:
        antes = topo
        topo = min(max(topo, sel - linhas + 1), sel)
        for i in range(linhas):
            n = topo + i
            if feito.get(i) != (n, n == sel):
                linha(i, n)
                feito[i] = (n, n == sel)
        if n_it > linhas and (antes != topo or 'barra' not in feito):
            h = linhas * alt - 1
            hb = max(8, h * linhas // n_it)
            d.fill_rect(ui.W - 7, y0, 3, h, tema.GRADE)
            d.fill_rect(ui.W - 7, y0 + (h - hb) * topo // (n_it - linhas), 3, hb, tema.DIM)
            feito['barra'] = True
        k = ui.getkey()
        if k == 'up':
            sel = (sel - 1) % n_it
        elif k == 'down':
            sel = (sel + 1) % n_it
        elif k == 'enter':
            return sel
        elif k == 'esc':
            return None
        elif k in ('r', 'R'):
            return 'r'
        elif k == 'alarme':
            base()


def pede_senha(ssid, inicial='', minimo=8):
    """Campo da senha, escondida como no celular; Tab mostra. Devolve o texto ou None (Esc)."""
    d = ui.lcd()
    buf, ver, aviso = inicial, False, ''
    y, n = ui.Y0 + 46, ui.COLS - 2

    def base():
        ui.screen('Wi-Fi', 'Enter conecta  Tab mostra  Esc volta')
        d.text(ui.X0, ui.Y0 + 10, 'Rede', tema.DIM, tema.FUNDO)
        d.text(ui.X0 + 40, ui.Y0 + 10, ui.sem_acento(ssid)[:ui.COLS - 5], tema.BRANCO, tema.FUNDO)
        d.text(ui.X0, y - 14, 'Senha', tema.DIM, tema.FUNDO)
        ui.quadro(4, y, ui.W - 8, 22, tema.VERDE_ESC)
    base()
    while True:
        s = (buf if ver else '*' * len(buf))[-(n - 1):]        # senha longa: mostra o fim
        d.text(12, y + 7, ui.pad(s, n), tema.BRANCO, tema.PAINEL)
        d.text(12 + len(s) * 8, y + 7, ' ', tema.FUNDO, tema.VERDE)
        d.text(ui.X0, y + 30, ui.pad(aviso or '%d letras' % len(buf), ui.COLS),
               tema.LARANJA if aviso else tema.DIM, tema.FUNDO)
        aviso = ''
        k = ui.getkey()
        if k == 'enter':
            if len(buf) >= minimo:
                return buf
            aviso = 'A senha tem pelo menos %d letras.' % minimo if minimo > 1 else 'Digite a senha.'
        elif k == 'esc':
            return None
        elif k == '\t':
            ver = not ver
        elif k in ('\x08', '\x7f'):
            buf = buf[:-1]
        elif k == 'alarme':
            base()
        elif ui.is_char(k) and len(buf) < 64:
            buf += k


def detalhes(sta, ssid):
    ip, _, porta, dns = sta.ifconfig()
    ls = ['Conectado em ' + ssid, '', 'Endereco IP: ' + ip, 'Roteador: ' + porta, 'DNS: ' + dns]
    try:
        ls.append('Sinal: %d dBm   Canal: %d' % (sta.status('rssi'), sta.config('channel')))
    except (OSError, ValueError):
        pass
    ui.message('Wi-Fi', ls)


def conectar(sta, ssid, senha, seg):
    """Conecta, pedindo a senha quando precisar (senha=None: ainda nao se sabe). Devolve True se conectou."""
    import espera
    anterior = rede_atual(sta)
    minimo = 0 if seg in (ABERTA, OWE) else 1 if seg == WEP else 8
    if senha is None and minimo:
        senha = pede_senha(ssid, '', minimo)
        if senha is None:
            return False
    while True:
        e = espera.abrir('Wi-Fi', 'Conectando em ' + ssid, 'Esc cancela')
        erro, da_senha = ligar(sta, ssid, senha or '')
        if not erro:
            nota = ''
            try:
                salvar(ssid, senha or '')
            except OSError as x:
                nota = 'Nao consegui salvar a senha: ' + str(x)
            e('Testando a internet')
            import relogio
            net = relogio.ntp()                # de quebra, acerta o relogio
            ui.message('Wi-Fi', ['Conectado em ' + ssid, '', 'Endereco IP: ' + sta.ifconfig()[0],
                                 'Internet: ok' if net else 'Internet: sem resposta. A rede pode pedir um login no navegador.',
                                 '', nota or 'Rede salva. O Mirim passa a usar esta rede nos outros apps.'])
            return True
        if erro != 'cancelado':
            ui.message('Erro', [erro, '', ssid] + (['', 'Enter para digitar a senha de novo.'] if da_senha and minimo else []))
            if da_senha and minimo:
                nova = pede_senha(ssid, senha or '', minimo)
                if nova is not None:
                    senha = nova
                    continue
        try:                                   # desistiu: para de tentar e volta para a rede de antes
            sta.disconnect()
            velha = salvas().get(anterior) if anterior else None
            if velha is not None:
                time.sleep_ms(200)
                sta.connect(anterior, velha)
        except OSError:
            pass
        return False


def _abre(sta, rede, atual, guardadas):
    """Enter numa rede da lista."""
    ssid, dbm, canal, seg = rede
    cab = 'Sinal %d dBm   Canal %d' % (dbm, canal)
    if ssid == atual:
        i = ui.menu(ssid, ['Ver detalhes', 'Desconectar', 'Esquecer esta rede', 'Voltar'], spacing=2, header='Conectada   ' + cab)
        if i == 0:
            detalhes(sta, ssid)
        elif i == 1:
            sta.disconnect()
            time.sleep_ms(300)
        elif i == 2 and ui.confirm('Wi-Fi', 'Esquecer %s? A senha sera apagada do Mirim.' % ssid):
            esquecer(ssid)
            sta.disconnect()
            time.sleep_ms(300)
    elif seg in EMPRESA:
        ui.message('Wi-Fi', [ssid, '', 'Esta rede pede usuario e senha (rede de empresa ou faculdade). O Mirim ainda nao conecta nesse tipo.'])
    elif ssid in guardadas:
        i = ui.menu(ssid, ['Conectar', 'Trocar a senha', 'Esquecer esta rede', 'Voltar'], spacing=2, header='Salva   ' + cab)
        if i == 0:
            conectar(sta, ssid, guardadas[ssid], seg)
        elif i == 1:
            conectar(sta, ssid, None, seg)
        elif i == 2 and ui.confirm('Wi-Fi', 'Esquecer %s? A senha sera apagada do Mirim.' % ssid):
            esquecer(ssid)
    else:
        conectar(sta, ssid, None, seg)


def _outra(sta):
    ssid = ui.prompt('Wi-Fi', 'Nome da rede, igual ao do roteador:')
    if not ssid:
        return
    i = ui.menu('Wi-Fi', ['Com senha', 'Sem senha (aberta)', 'Voltar'], spacing=2, header=ssid)
    if i in (0, 1):
        conectar(sta, ssid, None, ABERTA if i else 3)


def run():
    import espera, relogio
    relogio.cancelar_ntp()                     # o acerto da hora no boot usa o mesmo radio
    redes, sel = None, 0
    try:
        sta = _sta()
    except OSError as e:
        ui.message('Erro', ['Nao consegui ligar o Wi-Fi.', str(e)])
        return
    while True:
        if redes is None:
            espera.abrir('Wi-Fi', 'Procurando redes')
            try:
                if not sta.isconnected():
                    sta.disconnect()           # o scan falha se o radio estiver tentando conectar
            except OSError:
                pass
            try:
                redes = procurar(sta)
            except OSError as e:
                redes = []
                ui.message('Erro', ['A busca falhou.', str(e), '', 'Aperte R na lista para tentar de novo.'])
        atual, guardadas = rede_atual(sta), salvas()
        redes.sort(key=lambda r: (r[0] != atual, r[0] not in guardadas, -r[1]))     # a conectada, as salvas, o resto
        i = lista(redes, atual, guardadas, min(sel, len(redes)))
        if i is None:
            return
        if i == 'r':
            redes, sel = None, 0
        elif i == len(redes):
            sel = i
            _outra(sta)
            redes, sel = None, 0
        else:
            sel = i
            _abre(sta, redes[i], atual, guardadas)
            if rede_atual(sta) != atual:
                sel = 0
