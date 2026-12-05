# meusite.py — exemplo: seu proprio site estilo Flask rodando no Mirim
# Executar no menu Arquivos. Esc (na tela do Mirim) desliga.
# Use como modelo: troque as rotas abaixo pelas suas.

import asyncio, ui, web
from microdot import Microdot

app = Microdot()
visitas = [0]


@app.route('/')
def inicio(req):
    visitas[0] += 1
    return ('<h1 style="font-family:monospace;color:#0f0;background:#000">Meu site no Mirim!</h1>'
            '<p>Visitas: %d</p><p>Tente <a href="/ola/Willian">/ola/&lt;nome&gt;</a> '
            'e <a href="/soma?a=2&b=3">/soma?a=2&amp;b=3</a></p>' % visitas[0])


@app.route('/ola/<nome>')
def ola(req, nome):
    web.log('ola para ' + nome)             # aparece na tela do Mirim
    return 'Ola, %s!' % nome


@app.route('/soma')
def soma(req):
    a = int(req.args.get('a', 0))
    b = int(req.args.get('b', 0))
    return {'a': a, 'b': b, 'soma': a + b}      # dicionario vira JSON automaticamente


# ---- daqui para baixo e o "motor": conecta no Wi-Fi, mostra o IP e roda ate apertar Esc ----
async def teclado():
    while True:
        if ui.key_available() and ui.getkey() == 'esc':
            app.shutdown()
            return
        await asyncio.sleep_ms(100)


async def principal():
    t = asyncio.create_task(teclado())
    try:
        await app.start_server(port=80)
    finally:
        t.cancel()

ui.screen('Meu site', 'Esc desliga')
cfg = web.config_wifi()
ip, modo = web.conectar(cfg)
ui.text(0, 0, ui.pad('http://%s/  (%s)' % (ip, modo), ui.COLS))
web.log('No ar!')
asyncio.run(principal())