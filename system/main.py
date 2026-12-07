from machine import Pin
import time
led = Pin(21, Pin.OUT)
for _ in range(3):
    led(0); time.sleep_ms(150); led(1); time.sleep_ms(150)   # 3 piscadas = main.py rodou

import term
term.start(2000)
import ui, edit, shell, storage

def _fs():
    import os; os.listdir()

def _relogio():                 # restaura a hora (RTC PCF8563, NTP ou flash)
    try:
        import relogio
        relogio.iniciar()
    except Exception as e:
        print('relogio:', e)

shell.splash([
    ('Carregando interface', None),
    ('Verificando arquivos', _fs),
    ('Montando cartao SD', storage.mount),
    ('Acertando relogio', _relogio),
    ('Preparando terminal', lambda: __import__('gc').collect()),
    ('Pronto', None),
])

try:
    import tarefas
    tarefas.iniciar_alarme()        # alarme das tarefas (timer a cada 20 s)
except Exception as e:
    print('tarefas:', e)

# atalhos disponíveis no Terminal Python:
def menu():          # volta ao menu do sistema
    shell.main()
def ed(name):        # abre o editor direto:  ed("meu.py")
    edit.run(name)
def ls():            # lista os arquivos da placa
    for n in sorted(__import__('os').listdir()):
        print(n)

shell.main()