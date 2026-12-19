# GPS pela UART: nada chega no D6

Registro da falha encontrada em 19 de dezembro de 2026 com um módulo GPS ligado pela UART: sintomas, medições, causa e correção.

## Sintoma

- O app **Rotas** e o botão de teste do módulo (app Web → GPS → Configuração) mostravam **0 byte** e "Nada chegou".
- A configuração estava certa: UART, pino D6 (GPIO 43), 9600 baud.
- A fiação estava certa: TX do módulo no D6, com 1 kΩ em série, VCC no 3V3 e GND no GND.

Zero byte já descarta duas suspeitas comuns:

| Suspeita | O que apareceria |
| --- | --- |
| Baud errado | Bytes embaralhados, sem frase válida |
| Sem satélites | Frases NMEA válidas com os campos vazios, uma vez por segundo |

## Causa

O D6 (GPIO 43) é também o **U0TXD**, a saída da UART0. O firmware `ESP32_GENERIC_S3`, usado no Mirim, é compilado com `MICROPY_HW_ENABLE_UART_REPL` ligado: além do USB, o console do MicroPython usa a UART0, e o D6 começa como **saída**.

O `gps.py` abria a UART1 com `rx=Pin(43)`, mas `Pin(43)` sem o modo não muda a direção do pino. O console continuava segurando a linha em nível alto e encobria o sinal do módulo, que chega pelo resistor de 1 kΩ.

## Como foi confirmado

1. Teste do módulo, duas vezes, com o código antigo: 0 byte.
2. Um teste temporário pôs o D6 como entrada (`Pin.IN`) para medir a linha. O sinal apareceu, e a UART passou a receber frases NMEA a 9600 baud.
3. Com o pino já solto, o teste do módulo original funcionou 8 vezes seguidas, com cerca de 50 frases válidas em 5 segundos, **sem mexer nos fios**.
4. Com a correção no `gps.py`, o teste temporário apagado e a placa reiniciada: 4 leituras seguidas, com 48 a 50 frases válidas cada.

## Correção

Em [`system/gps.py`](../system/gps.py), o pino vira entrada antes de a UART abrir:

```python
Pin(rx, Pin.IN, Pin.PULL_UP)
self.u = UART(UART_ID, baudrate=baud, tx=Pin(tx), rx=Pin(rx), rxbuf=2048, txbuf=1024)
```

O pull-up mantém a linha em repouso (nível alto) se o módulo estiver desligado ou desconectado. O REPL pelo USB não é afetado; só a cópia do console que saía pelo D6 deixa de sair.

## Se acontecer de novo

1. Rode o teste do módulo no app Web e olhe os **bytes** e as **frases**:

   | Resultado | Próximo passo |
   | --- | --- |
   | 0 byte | Conferir TX → D6, GND, 3V3 e a solda dos pinos; depois o teste abaixo |
   | Bytes, mas 0 frase | Baud errado: usar "Detectar o baud do módulo" no app |
   | Frases, mas 0 satélite | O módulo está bom: ir para céu aberto e conferir a antena |

2. Para medir a linha sem a UART, no REPL pelo USB, depois de um reinício e com o app GPS fechado:

   ```python
   from machine import Pin
   p = Pin(43, Pin.IN, Pin.PULL_DOWN)
   sum(p.value() for _ in range(200000)) / 200000
   ```

   Perto de **1**: o módulo está segurando a linha, como deve ser. Perto de **0**: nada chega, e o problema é fio, alimentação ou módulo.

## O que fica de regra

- Pino que o firmware usa no boot precisa ter a **direção definida pelo app** antes do uso. No XIAO isso vale para o D6 (GPIO 43, TX) e o D7 (GPIO 44, RX) da UART0.
- "0 byte" e "sem satélite" são problemas diferentes. A tela de teste mostra os dois separados.
- LED apagado não prova defeito: em muitos módulos ele só pisca depois de achar satélites.
