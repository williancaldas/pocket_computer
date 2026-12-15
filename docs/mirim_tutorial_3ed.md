# Mirim pocket computer: XIAO ESP32-S3 + display ST7789 + CardKB + microSD + NFC + Wi-Fi + bateria

5 de dezembro de 2026 · willian lira · 3ª edição (2ª em 18 de novembro, 1ª em 31 de outubro de 2026)

## 1. O que vamos construir

Um computador de bolso em MicroPython chamado **Mirim**: liga com tela de abertura e barra de progresso, cai num menu de ícones com moldura e barras decoradas com um friso amazônico, tem gerenciador de arquivos, editor de código no estilo do nano, terminal Python interativo, cartão microSD, tocador de música (WAV por I²S), gravador de amiibo (NFC com PN532), servidor web estilo Flask e uma tela de informações no estilo do neofetch. Tudo roda no próprio ESP32, sem PC. Este tutorial reconstrói passo a passo o que foi montado e testado, incluindo os erros encontrados e como contornar cada um.

**Hardware usado**

| Peça | Modelo | Função |
| --- | --- | --- |
| Microcontrolador | Seeed Studio XIAO ESP32-S3 (8 MB flash, 8 MB PSRAM octal) | Roda o MicroPython |
| Display | GMT020-02-7P, 2,0", 240×320, controlador ST7789V, SPI, 7 pinos (CS, DC, RST, SDA, SCL, VCC, GND) | Tela |
| Teclado | M5Stack CardKB (I²C, endereço 0x5F, conector Grove) | Entrada de texto |
| Leitor microSD | Módulo mini SPI de 6 pinos (3V3, CS, MOSI, CLK, MISO, GND), sem regulador | Armazenamento extra |
| Bateria | Li-Po 3,7 V / 2000 mAh de 3 fios (com NTC) + chave liga/desliga | Uso sem USB; carga, tensão e temperatura na tela (o áudio saiu na 3ª edição) |
| Leitor NFC | PN532 V3 (chaves DIP em I²C: SW1 ON, SW2 OFF), endereço 0x24 | Ler/gravar tags NTAG215 (amiibo) |
| Tags | NTAG215 originais NXP em branco | Uma por amiibo |
| Protoboard e jumpers | — | Ligações |
| Cabo USB-C | — | Alimentação e gravação |

**Software**: Ubuntu (ou derivado), Thonny, esptool, firmware MicroPython v1.29.0 variante SPIRAM\_OCT, e os arquivos `.py` do sistema Mirim (seção 6), todos no pacote `mirim.zip` que acompanha este tutorial.

**Conceitos que aparecem o tempo todo**

- **MicroPython** é uma versão reduzida do Python feita para microcontroladores. Você grava um firmware uma única vez e, a partir daí, a placa executa arquivos `.py` diretamente, sem compilar.
- **REPL** (Read-Eval-Print Loop) é o prompt interativo `>>>` do Python: ele lê uma linha, executa e imprime o resultado. No MicroPython o REPL roda dentro da placa e normalmente é acessado pela porta USB; aqui vamos redirecioná-lo para o display e o teclado físico.
- **Firmware** é o programa gravado na memória flash do chip; no nosso caso, o próprio MicroPython.
- **SPI** e **I²C** são os dois barramentos usados: o display fala SPI (rápido, 4 fios de sinal) e o teclado fala I²C (2 fios, vários dispositivos no mesmo par).
- **GPIO** é o número do pino visto pelo chip. O XIAO imprime rótulos D0–D10 na placa, mas o código usa o número GPIO correspondente, e os dois não coincidem — a tabela da seção 4 faz a conversão.

## 2. Preparar o Ubuntu

Três coisas precisam estar no lugar: o Thonny, um `esptool` completo e a permissão de acesso à porta serial.

**2.1 Thonny**

O Thonny é um IDE Python leve que já traz gerenciador de arquivos da placa e REPL integrado. Instale pelo gerenciador de pacotes:

```bash
sudo apt install thonny
```

Abra-o e vá em `Ferramentas → Opções → Interpretador`, escolha **MicroPython (ESP32)**. Deixe a porta em "Tente detectar a porta automaticamente".

**2.2 esptool completo (pipx)**

O `esptool` é o programa que grava firmware em chips Espressif. O pacote do Debian/Ubuntu (`apt install esptool`) **não serve**: a distribuição remove os arquivos `stub_flasher_*.json` e a gravação falha com `FileNotFoundError: ... stub_flasher_32s3.json`. Use a versão completa do PyPI:

```bash
sudo apt remove esptool      # se já tiver instalado o do apt
sudo apt install pipx
pipx install esptool
pipx ensurepath              # depois feche e reabra o terminal
esptool version              # deve responder com a versão
```

O Thonny procura o `esptool` no PATH, então depois disso o botão "Install or update MicroPython" dele também passa a funcionar.

**2.3 Permissão da porta serial**

O XIAO aparece como `/dev/ttyACM0` ou `/dev/ttyACM1`. Para usar sem `sudo`, adicione seu usuário ao grupo `dialout` e faça logout/login:

```bash
sudo usermod -aG dialout $USER
```

(Em Arch e derivados o grupo é `uucp`.) Para descobrir a porta com a placa plugada: `ls /dev/ttyACM*`.

## 3. Baixar e gravar o MicroPython

**3.1 Qual arquivo baixar**

Acesse a página do ESP32-S3 genérico: [micropython.org/download/ESP32\_GENERIC\_S3](https://micropython.org/download/ESP32_GENERIC_S3/). Role até a seção **Firmware (Support for Octal-SPIRAM)** e baixe o **\[.bin\]** da versão estável mais recente (usamos a v1.29.0, de 2026-08-24).

Por que essa variante: o XIAO ESP32-S3 tem 8 MB de PSRAM do tipo octal. A variante padrão não enxerga essa memória e você fica com \~200 KB de RAM em vez de \~8 MB.

Não confunda com os outros links da mesma linha:

- `.uf2` serve para placas com bootloader UF2 (como a Raspberry Pi Pico); o XIAO ESP32-S3 não tem.
- `[.app-bin]` é só a aplicação, sem bootloader; serve para atualizar um MicroPython já instalado, não para a primeira gravação.

**3.2 Colocar o XIAO em modo de gravação**

Segure o botão **BOOT** (B) do XIAO, plugue o cabo USB e solte o botão. A placa aparece como `USB JTAG/serial debug unit` em `/dev/ttyACMx`.

**3.3 Gravar pelo terminal**

O instalador antigo do Thonny (janela "ESP32 firmware installer") grava no endereço `0x1000`, que é o do ESP32 original. O ESP32-S3 precisa do firmware em **`0x0`**; gravado no lugar errado, a placa entra em loop com a mensagem `invalid header: 0xffffffff` e o USB fica caindo. Por isso grave pelo terminal:

```bash
esptool --chip esp32s3 --port /dev/ttyACM1 erase_flash
esptool --chip esp32s3 --port /dev/ttyACM1 write_flash -z 0x0 ~/Downloads/ESP32_GENERIC_S3-SPIRAM_OCT-20260824-v1.29.0.bin
```

Ajuste a porta (`ls /dev/ttyACM*`) e o nome do arquivo. A saída esperada termina com `Hash of data verified.` Se estiver com o esptool v5, os subcomandos usam hífen (`erase-flash`, `write-flash`).

**3.4 Primeiro contato**

Aperte **RESET** no XIAO (o reset automático via RTS nem sempre funciona pelo USB nativo do S3). No Thonny, clique em **Stop/Restart**; se a porta mudou de nome, selecione-a em `Opções → Interpretador`. O shell deve mostrar:

```
MicroPython v1.29.0 on 2026-08-24; Generic ESP32S3 module with Octal-SPIRAM with ESP32-S3
>>>
```

Confirme a PSRAM:

```python
import gc; gc.mem_free()
```

Resultado esperado: um número na casa dos 8 milhões (obtivemos 8312576). Perto de 200 mil significa variante errada.

## 4. Ligações

Display, teclado, cartão e XIAO trabalham em 3,3 V — **nunca ligue 5V neles**. Na 3ª edição tudo é alimentado pelo 3V3, inclusive o PN532: quando o Mirim roda na bateria o pino 5V do XIAO fica desligado (ele só existe com o USB conectado).

**4.1 Rótulo do XIAO × número GPIO**

O XIAO tem duas fileiras de 7 pinos. Os rótulos impressos na placa (D0–D10) não são os números que o código usa; esta tabela faz a conversão.

| Rótulo | GPIO | Fileira | Uso neste projeto (3ª edição) |
| --- | --- | --- | --- |
| D0 | 1 | D0–D6 | NTC da bateria (temperatura), com pull-up de 10 kΩ ao 3V3 |
| D1 | 2 | D0–D6 | Tensão da bateria pelo divisor 100 kΩ / 100 kΩ (VBAT ÷ 2) |
| D2 | 3 | D0–D6 | DC do display |
| D3 | 4 | D0–D6 | CS do display |
| D4 | 5 | D0–D6 | SCL do CardKB e do PN532 |
| D5 | 6 | D0–D6 | SDA do CardKB e do PN532 |
| D6 | 43 | D0–D6 | CS do cartão SD |
| D7 | 44 | 5V…D7 | livre (reservado para o backlight PWM de um display sem placa) |
| D8 | 7 | 5V…D7 | SCK → SCL do display e CLK do cartão |
| D9 | 8 | 5V…D7 | MISO → MISO do cartão |
| D10 | 9 | 5V…D7 | MOSI → SDA do display e MOSI do cartão |
| 3V3 | — | 5V…D7 | VCC do display, do CardKB, do cartão, do PN532 e RST do display |
| GND | — | 5V…D7 | GND de todos |
| 5V | — | 5V…D7 | nada: sem USB este pino fica desligado |

Essa é a ligação da montagem em protoboard/placa perfurada. A placa de circuito impresso da seção 12 troca três pinos (MOSI no D9, MISO no D7, CS do SD no D10) e inverte D0/D1 para simplificar as trilhas; a tabela dela está lá.

**4.2 Display ST7789 (7 pinos)**

| Pino do display | XIAO | GPIO | Por quê |
| --- | --- | --- | --- |
| CS | D3 | 4 | Chip select. **Este módulo exige CS pulsando** a cada transação; ligado fixo no GND ele não inicializa (tela branca). |
| DC | D2 | 3 | Data/Command: nível baixo = comando, alto = dados. |
| RST | 3V3 | — | Ligado direto no 3,3 V (`LCD_RES = None` no `term.py`): o driver faz o reset por software (`SWRESET`) e o pino D1 fica livre para o áudio. Se preferir reset de hardware, ligue em D1 e ponha `LCD_RES = 2`. |
| SDA | D10 | 9 | É o MOSI do SPI (dados do XIAO para o display). O nome "SDA" é só convenção do fabricante. |
| SCL | D8 | 7 | Clock do SPI (SCK). |
| VCC | 3V3 | — | O módulo é 3,3 V, sem regulador. |
| GND | GND | — | — |

O módulo não tem pino de backlight: o transistor `Q1` na placa mantém a luz de fundo sempre acesa. Os cinco resistores `103` (10 kΩ) em série com os sinais limitam a velocidade do SPI; começamos com 4 MHz e, depois de testar, o display ficou estável a **20 MHz** (`LCD_BAUD`), o que deixou as animações fluidas. O cartão SD não acompanha: `storage.py` baixa o SPI para 4 MHz a cada acesso ao cartão e devolve os 20 MHz ao display.

**4.3 CardKB (Grove I²C)**

| Pino Grove | Cor padrão | XIAO | GPIO |
| --- | --- | --- | --- |
| GND | preto | GND | — |
| VCC | vermelho | 3V3 | — |
| SDA | branco | D5 | 6 |
| SCL | amarelo | D4 | 5 |

O I²C usa só dois fios e endereços: o CardKB responde no `0x5F` (95 em decimal). A ordem dos pinos no conector é GND, VCC, SDA, SCL; cabos de terceiros podem ter cores diferentes, então siga a posição e não a cor.

**4.4 Leitor microSD (SPI compartilhado)**

| Pino do leitor | XIAO | GPIO | Observação |
| --- | --- | --- | --- |
| 3V3 | 3V3 | — | Módulo de 3,3 V puro, sem regulador |
| CS | D0 | 1 | Chip select próprio do cartão |
| MOSI | D10 | 9 | **Mesmo furo** do SDA do display |
| CLK | D8 | 7 | **Mesmo furo** do SCL do display |
| MISO | D9 | 8 | Só o cartão usa (o display não devolve dados) |
| GND | GND | — | — |

SPI é um barramento: vários dispositivos dividem CLK, MOSI e MISO, e cada um tem o seu CS. Quem está com o CS em nível baixo é quem está "ouvindo"; os outros ignoram o tráfego. Por isso o cartão custa só dois pinos novos (CS e MISO); D1, D6 e D7 ficaram para o áudio I²S.

Dois cuidados: o módulo não tem resistores de pull-up, então use fios curtos (SPI longo em protoboard dá erro de leitura); e o cartão precisa estar em **FAT32** (ou FAT16) — exFAT, padrão em cartões acima de 32 GB, não é lido pelo MicroPython.

**4.5 Amplificador I²S MAX98357A (áudio)**

**Removido na 3ª edição.** O amplificador saiu do projeto para liberar pinos para a bateria (D1 e D0) e o CS do cartão (D6). A tabela abaixo fica só como referência para quem quiser o áudio de volta; `player.py` e `audio.py` continuam na pasta `exemplos/`.

| Pino do módulo | XIAO | GPIO |
| --- | --- | --- |
| VIN | 5V | — |
| GND | GND | — |
| BCLK | D1 | 2 |
| LRC | D6 | 43 |
| DIN | D7 | 44 |
| GAIN / SD | sem ligar | — |

Alto-falante de 4 a 8 Ω nos terminais `+`/`−`. O I²S manda áudio digital (clock, seleção de canal e dados); o módulo converte, amplifica e o ESP32 não precisa de DAC. Como o D1 era o RST do display, o RST passou a ficar no 3V3 (tabela 4.2).

**4.6 Leitor NFC PN532 (I²C compartilhado com o teclado)**

| Pino do módulo | XIAO | GPIO |
| --- | --- | --- |
| VCC | 5V (ou 3V3) | — |
| GND | GND | — |
| SDA | D5 | 6 |
| SCL | D4 | 5 |

Chaves DIP do módulo em **I²C**: SW1 ON, SW2 OFF. O PN532 responde no endereço `0x24`, e o CardKB no `0x5F`, no mesmo par de fios. Como o teclado é lido por um timer a cada 30 ms, o `term.py` tem uma trava (`I2C_LOCK`) que impede o teclado de usar o barramento no meio de uma transação do PN532. Scan esperado: `[36, 95]`.

**4.7 Dicas de protoboard**

- Monte o XIAO **em pé, sobre o canal central**, com uma fileira de pinos de cada lado. Deitado, pinos vizinhos caem em furos interligados e entram em curto.
- D3, D4 e D5 ficam colados; um jumper deslocado uma casa foi a causa de dois dos problemas encontrados.
- Confira cada ligação com o scan I²C e o teste do vermelho da seção 5 antes de rodar o programa.

**4.8 Bateria Li-Po (3 fios) com medição de carga e temperatura**

A bateria é uma Li-Po de 3,7 V / 2000 mAh com três fios: vermelho (+), preto (−) e amarelo (NTC, o termistor de 10 kΩ que mede a temperatura da célula). O XIAO ESP32-S3 já tem carregador e dois pads **BAT+ / BAT−** no verso; o vermelho e o preto vão neles e o XIAO carrega a bateria pelo USB (LED amarelo aceso enquanto carrega). **Confira a polaridade antes de soldar**: invertida, o XIAO não liga e o 3V3 cai para \~3,0 V.

| Fio / sinal | Liga em | Observação |
| --- | --- | --- |
| vermelho (BAT+) | pad BAT+ do XIAO e no resistor R1 (100 kΩ) | R1 + R2 (100 kΩ, ao GND) formam o divisor; o meio vai ao **D1** |
| preto (BAT−) | pad BAT− do XIAO (= GND) | — |
| amarelo (NTC) | **D0** e num resistor R3 de 10 kΩ ao 3V3 | o NTC não vai ao XIAO; sem o pull-up o pino lê ruído |

O módulo `bateria.py` lê os dois pinos com o ADC (`ATTN_11DB`, `read_uv`), converte a tensão em porcentagem pela curva da Li-Po (3,0 V = 0 %, 4,2 V = 100 %) e a resistência do NTC em °C (β = 3435, 25 °C = 10 kΩ). A barra superior da tela mostra o ícone da bateria no lugar da memória, e o menu **Config → Info** mostra tensão, porcentagem e temperatura. Dois cuidados: abaixo de \~3,0 V o ESP32 reinicia por *brownout* (é a hora de carregar) e, na bateria, o pino 5V fica morto, então **nada pode ser alimentado por ele**. A figura `esquema_bateria.png` (na pasta `docs/`) mostra a ligação.

**4.9 Relógio com o Mirim desligado (RTC PCF8563, opcional)**

A chave SW1 corta a energia do XIAO, e o relógio interno do ESP32 volta para o ano 2000 a cada vez que o Mirim é ligado. Sem correção, a hora só voltava quando o app Tempo ou o app Web acertavam pelo NTP, e o alarme das tarefas disparava em horários errados.

A solução que ocupa menos espaço é um **PCF8563** (chip SOIC-8 com cristal de 32,768 kHz, ou um módulo pequeno sem suporte de pilha) no mesmo I²C do teclado, alimentado **direto pela Li-Po, antes da chave**, do mesmo jeito que o R1 do divisor. Não precisa de pilha de botão nem de pino novo no XIAO.

![Esquema de ligação do RTC PCF8563](../images/ligacao_pcf8563.svg)

| Pino do PCF8563 | Liga em | Observação |
| --- | --- | --- |
| VDD | BAT+ (antes da SW1) | ~0,25 µA com o Mirim desligado, menos que o divisor R1/R2 (~21 µA) |
| GND | GND | — |
| SDA | D5 (GPIO 6) | Mesmo fio do CardKB e do PN532 |
| SCL | D4 (GPIO 5) | Mesmo fio do CardKB e do PN532 |

Com o chip em até 4,2 V, o nível alto mínimo do I²C é cerca de 0,7 × VDD ≈ 2,9 V; os 3,3 V do barramento ficam acima disso, então não é preciso conversor de nível. O endereço `0x51` não conflita com o PN532 (`0x24`) nem com o CardKB (`0x5F`): o scan esperado passa a ser `[36, 81, 95]`.

O módulo `relogio.py` restaura a hora no boot (etapa "Acertando relogio" da abertura), nesta ordem:

1. **PCF8563**, se responder e o bit VL (queda de alimentação) estiver limpo;
2. **NTP em segundo plano**, quando a hora não é confiável e existe `wifi.json`: um `machine.Timer(1)` espera a conexão por até 20 s sem travar o menu e desliga o Wi-Fi depois;
3. **Última hora gravada na flash** (`/relogio.json`, a cada 10 min e antes de reiniciar), mostrada como *aprox.*

Toda vez que o NTP acerta a hora, o PCF8563 é regravado. O chip e o relógio interno guardam **UTC**; o fuso continua vindo do `tempo.json`. A tela **Config → Info** mostra a hora e a fonte (`RTC`, `NTP`, `aprox.` ou `sem hora`). O RTC é opcional: sem ele, o Mirim usa só o NTP e a hora da flash. Se a Li-Po descarregar por completo, o PCF8563 perde a hora e o NTP corrige na próxima conexão.

## 5. Testes no REPL antes do programa

Cada teste isola uma parte. Rode todos no shell do Thonny, na ordem; só passe ao programa quando os três estiverem ok.

**5.1 PSRAM** (já feito na seção 3): `gc.mem_free()` ≈ 8 milhões.

**5.2 Teclado**

```python
from machine import I2C, Pin
I2C(0, sda=Pin(6), scl=Pin(5)).scan()
```

| Resultado | Significado |
| --- | --- |
| `[95]` | CardKB encontrado. Pode seguir. |
| `[]` | Nada no barramento: SDA/SCL trocados, VCC ou GND solto, ou pino errado. Teste `sda=Pin(5), scl=Pin(6)`. |
| Lista de números aleatórios | Barramento flutuando: GND do teclado não conectado ou jumper com mau contato. |

O LED do CardKB pisca a cada leitura I²C — com o programa rodando ele pisca o tempo todo, e isso é normal.

**5.3 Display: teste do vermelho**

Com o `term.py` já no Thonny (basta estar aberto no editor e ter sido executado uma vez com F5), rode:

```python
from term import ST7789, W, H
lcd = ST7789()
lcd.fill_rect(0, 0, W, H, 0xF800)   # tela toda vermelha
```

| Tela | Significado |
| --- | --- |
| Vermelha | Fios e driver corretos. |
| Branca (acesa, vazia) | Controlador não recebeu os comandos: CS, RST, DC, SDA ou SCL. Foi o nosso caso até o CS passar a pulsar. |
| Preta sem nada | Recebeu reset mas não dados: SDA/SCL. |
| Apagada | VCC ou GND. |

Se os pinos do display estiverem sob suspeita, um truque: mova SCL e SDA temporariamente para os pinos do teclado (GPIO 5 e 6, já comprovados) e repita o teste com `SoftSPI`. Assim você separa "pino do XIAO" de "módulo".

## 6. Os módulos do sistema

O Mirim é um conjunto de arquivos Python que se apoiam uns nos outros. A ideia central continua a mesma: o MicroPython já tem um REPL pronto; nós trocamos a "tela" e o "teclado" que ele usa com `os.dupterm()`, e por cima disso construímos a interface.

| Arquivo | Papel |
| --- | --- |
| `term.py` | Driver do ST7789 (texto, retângulos, bitmaps), terminal de texto, leitor do CardKB e redirecionamento do REPL |
| `ui.py` | Componentes de interface: moldura, barras com friso amazônico, menu em lista e menu de ícones, mensagens, confirmação, campo de texto, leitura de teclas (`getkey`, `key_available`) |
| `edit.py` | Editor de código no estilo do nano: atalhos com Esc, buscar, ir para linha, cortar/colar linha, salvar, rodar |
| `shell.py` | O "sistema": tela de abertura, menu de ícones, gerenciador de arquivos, cartão SD, Informações, teste de teclas |
| `icons.py` | Ícones 24×24 do menu, desenhados em ASCII e convertidos em bitmap na carga |
| `player.py` | Tocador de WAV por I²S com tela "tocando agora" (capa, barra de progresso, volume) |
| `pn532.py` | Driver I²C do PN532: detecção de tag, leitura/escrita NTAG e MIFARE Classic, PWD\_AUTH, GET\_VERSION |
| `amiitool.py` | Criptografia dos amiibo portada para MicroPython (AES-CTR, HMAC-SHA256, troca de UID) |
| `amiibo.py` | App Amiibo: navega `/sd/amiibo`, grava `.bin`/`.nfc` em NTAG215, lê, diagnostica, repara e sela tags |
| `nfc.py` | App NFC genérico (UID, bloco de MIFARE Classic, registro em CSV); use pelo terminal com `import nfc; nfc.run()` |
| `web.py` | App Web: Wi-Fi (ou ponto de acesso próprio) + servidor HTTP com painel, editor pelo navegador, API JSON |
| `microdot.py` | Biblioteca Microdot (o "Flask do MicroPython") usada pelo `web.py` |
| `storage.py` | Monta e desmonta o microSD no mesmo SPI do display |
| `sdcard.py` | Driver SPI de cartão SD (adaptado da micropython-lib, MIT) |
| `logo.py` | A logo do Mirim como bitmap de 88×104 px, 1 bit por pixel |
| `main.py` | Roda no boot: pisca o LED, inicia o terminal, mostra a abertura e abre o menu |
| `boot.py` | Criado pelo próprio MicroPython; não mexemos |

Abaixo, o que vale entender em cada um.

**6.1 `term.py` — constantes de pinos e cores**

```python
LCD_SCK, LCD_MOSI = 7, 9              # D8, D10
LCD_RES, LCD_DC, LCD_CS = None, 3, 4  # RST no 3V3 (None), D2, D3
LCD_BAUD = 20_000_000                 # se aparecer lixo na tela, baixe para 10 ou 4 MHz
KB_SDA, KB_SCL = 6, 5                 # D5, D4
KB_ADDR = 0x5F
SCALE = 1                             # fonte 8x8 -> 40 colunas x 30 linhas
FG, BG = 0x07E0, 0x0000               # verde-fosforo sobre preto (RGB565)
ACCENT, DIM = 0x0340, 0x03C0          # barras e molduras
PANIC_PRESSES, PANIC_WINDOW_MS = 3, 1500   # Esc 3x em 1,5 s interrompe um programa
```

Tudo que depende da fiação ou do gosto fica no topo. Para outra cor de texto, troque `FG` (branco `0xFFFF`, âmbar `0xFD20`). O pino do cartão SD (`SD_CS = 1`) fica em `storage.py`; os do áudio (`PIN_BCLK, PIN_LRC, PIN_DIN = 2, 43, 44`) em `player.py`.

**Tecla de pânico**: enquanto um programa roda, apertar **Esc três vezes em 1,5 s** injeta um Ctrl+C e o programa é interrompido com `KeyboardInterrupt` — é o jeito de sair de uma animação infinita. O `CardKB.poll()` implementa isso e só fica ativo durante a execução de programas (`panic_enabled`).

**6.2 Classe `ST7789` — o driver do display**

Um driver mínimo, sem biblioteca externa. No `__init__` ele configura o SPI, faz o pulso de reset no RST e manda a sequência de inicialização do controlador: `SWRESET` (0x01), `SLPOUT` (0x11, sair do modo dormir), `COLMOD` (0x3A = 16 bits por pixel), `MADCTL` (0x36, orientação paisagem), `INVON` (0x21, inversão de cores, necessária em painéis IPS), `NORON` e `DISPON`.

Os métodos que fazem o trabalho:

- `cmd(c, data)` baixa o CS, manda um byte de comando com DC em nível baixo, depois os dados com DC alto, e sobe o CS. **O CS pulsando a cada transação foi o que fez este módulo funcionar.**
- `blit(x, y, w, h, buf)` define a janela de destino (`CASET`/`RASET`) e despeja um bloco de pixels RGB565.
- `fill_rect(x, y, w, h, cor)` preenche um retângulo (molduras, barras, limpeza).
- `text(x, y, s, fg, bg, scale)` desenha texto em qualquer posição e cor com a fonte 8×8 do `framebuf`; cada glifo é convertido uma vez e guardado num cache, o que, junto com os 20 MHz, deixou as animações rápidas.
- `bitmap(x, y, w, h, data, fg, bg)` desenha um bitmap de 1 bit por pixel — é como a logo aparece.

**6.3 Classe `Terminal` — a tela de texto**

Mantém uma lista de linhas de texto (`self.lines`) e o cursor, e redesenha só a linha alterada usando `LCD.text()`. É o que o REPL e o `print()` dos programas usam. Serve também de base para a interface: `clear()` limpa tudo e `set_line()` escreve uma linha inteira.

O método `write(data)` é chamado pelo REPL a cada caractere impresso. Ele trata `\n`, `\r`, backspace, rola a tela quando chega ao fim e ignora sequências ANSI que o REPL emite (como `ESC[K`, que apaga até o fim da linha — essa ele executa).

**6.4 Classe `CardKB` — o teclado**

Um `Timer` lê o CardKB pelo I²C a cada 30 ms. O CardKB devolve 1 byte: 0 significa "nenhuma tecla", qualquer outro valor é o código ASCII da tecla. As setas vêm como códigos próprios (0xB4–0xB7) e são convertidas nas sequências ANSI que o REPL entende (`ESC[A` etc.), por isso ↑ e ↓ navegam no histórico.

Cada tecla vai para uma fila e `os.dupterm_notify(None)` avisa o REPL que há entrada disponível.

**6.5 Classe `Console` — a cola com o REPL**

O `os.dupterm()` aceita qualquer objeto "tipo arquivo" (`io.IOBase`) com três métodos: `write()` (o REPL imprime por aqui → vai para o `Terminal`), `readinto()` (o REPL lê por aqui → tiramos da fila do teclado) e `ioctl()` (o REPL pergunta se há dado disponível). Um detalhe de MicroPython: `bytearray` não aceita `del q[:n]`, por isso a fila é consumida com `q[n:]`.

**6.6 `start()`**

Espera 0,8 s para o display estabilizar na partida a frio, cria os objetos, guarda-os nas variáveis de módulo `LCD`, `TERM` e `KB` (que `ui.py` e os outros usam) e chama `os.dupterm(con)`. No ESP32 existe só um slot de dupterm (índice 0). A partir daí, tudo que o REPL imprime aparece na tela **e** na porta USB; teclas vêm do CardKB **e** do USB.

**6.7 `ui.py` — a interface**

Todos os menus do Mirim são feitos com meia dúzia de funções: `screen(titulo, rodape)` desenha moldura, barra de título (com a RAM livre à direita) e rodapé; `menu(titulo, itens)` mostra uma lista com seleção invertida, setas, Enter e Esc; `message()`, `confirm()` e `prompt()` cobrem avisos, perguntas sim/não e campos de texto. A função `getkey()` lê o teclado pelo `sys.stdin` (que o `dupterm` alimenta) e devolve **sempre `str`**: um caractere para teclas normais ou `'up'`, `'down'`, `'left'`, `'right'`, `'enter'`, `'esc'`. `key_available()` diz se há tecla esperando sem bloquear (é o que permite sair de animações) e `flush_keys()` descarta teclas pendentes. O conteúdo útil é 38 colunas × 26 linhas dentro da moldura.

As barras de título e rodapé preenchem o espaço livre com um **friso amazônico** (losangos em escada, `FRISO`, tile 32×12 px), o mesmo que enche a barra de progresso da abertura. `icon_menu()` desenha a grade de ícones do menu principal (4 colunas, tile selecionado em vídeo reverso, setas com rolagem circular).

**6.8 `edit.py` — o editor (estilo nano)**

Desenha dentro da moldura com nome do arquivo (e `*` se modificado) e linha:coluna na barra de status; as duas últimas linhas mostram os atalhos como no nano, onde `^` é a tecla **Esc**: `^S` salvar, `^X` sair, `^R` salvar e rodar, `^W` buscar, `^G` ir para a linha, `^K` cortar linha, `^U` colar linha, `^C` posição do cursor. Enter mantém a indentação e acrescenta 4 espaços depois de `:`; Backspace sobre um bloco de 4 espaços remove os 4; Tab insere 4 espaços. A função `run_file()` executa um `.py` com `exec()`, com a tecla de pânico ativa, mostra a saída no terminal e espera Enter para voltar.

**6.9 `shell.py` — o sistema**

`splash(passos)` mostra a logo, o nome e uma barra de progresso que avança a cada passo (cada passo é um texto e, opcionalmente, uma função real, como montar o cartão). `main()` é o menu principal em grade de ícones (`ui.icon_menu`); `files()` lista os `.py` da flash e do cartão com tamanho e local, e cada arquivo tem Editar / Executar / Renomear / Apagar / Copiar; `info()` é a tela estilo neofetch (logo à esquerda, dados à direita, barra de cores). Os arquivos do sistema ficam ocultos na lista e protegidos contra sobrescrita.

**6.10 `storage.py` — o cartão**

`mount()` recria o SPI do display com o pino MISO (ele foi criado sem, porque o display não devolve dados), inicializa o cartão com o driver `sdcard.py` e monta em `/sd`. Um pequeno invólucro (`_SD`) troca o clock do SPI para 4 MHz a cada leitura/escrita de bloco do cartão e devolve os 20 MHz do display em seguida — foi o que resolveu os travamentos ao abrir arquivos do cartão depois de acelerar o display. Nunca levanta exceção: se não houver cartão, devolve `False` e guarda a mensagem em `storage.error`.

**6.11 `main.py`**

```python
from machine import Pin
import time
led = Pin(21, Pin.OUT)
for _ in range(3):
    led(0); time.sleep_ms(150); led(1); time.sleep_ms(150)   # 3 piscadas = main.py rodou

import term
term.start(2000)
import ui, edit, shell, storage

shell.splash([
    ('Carregando interface', None),
    ('Verificando arquivos', lambda: __import__('os').listdir()),
    ('Montando cartao SD', storage.mount),
    ('Preparando terminal', lambda: __import__('gc').collect()),
    ('Pronto', None),
])

def menu():  shell.main()        # atalhos para o Terminal Python
def ed(name): edit.run(name)
def ls():
    for n in sorted(__import__('os').listdir()): print(n)

shell.main()
```

O MicroPython executa `boot.py` e depois `main.py` automaticamente ao ligar. As três piscadas do LED laranja do XIAO (GPIO21, ativo em nível baixo) são a prova de vida independente do display. O `2000` é a espera em ms antes de inicializar o display — e também a janela em que o Thonny consegue interromper o boot com Ctrl+C (seção 7.5).

**6.12 `player.py` — tocador de música (removido do sistema na 3ª edição; fica em exemplos/)**

O ESP32 não decodifica MP3 com folga em MicroPython, então o tocador toca **WAV**: PCM 16 bits, mono ou estéreo, qualquer taxa (22 050 Hz mono é o melhor custo-benefício). Converta no PC com `ffmpeg -i musica.mp3 -ar 22050 -ac 1 musica.wav` e copie para `/sd/musicas/`. Nomeie como `Artista - Titulo.wav` para a tela mostrar artista e título separados.

A classe `Player` abre o arquivo, lê o cabeçalho (`cabecalho_wav`), configura `machine.I2S` com os pinos do amplificador e manda blocos de áudio; o volume é aplicado por uma função `@micropython.viper` que atenua as amostras. A tela "tocando agora" imita uma tela de bloqueio: capa (disco de vinil desenhado), título em fonte 16 px, barra de progresso com botão, ⏮ ⏯ ⏭ e barras de volume. Setas ← → trocam a faixa, ↑ ↓ volume, Enter pausa, Esc volta à lista.

**6.13 `pn532.py`, `amiitool.py` e `amiibo.py` — NFC e amiibo**

O PN532 fala um protocolo de quadros pelo I²C (preâmbulo, tamanho, checksum, ACK). O driver implementa só o necessário: `firmware()`, `sam_config()`, `read_uid()` (InListPassiveTarget), `ntag_read/ntag_write` (via InDataExchange), `ntag_pwd_auth` e `ntag_get_version` (via InCommunicateThru, porque o PN532 não conhece esses comandos) e `mifare_*` para cartões MIFARE Classic.

Um amiibo é uma tag **NTAG215** (135 páginas de 4 bytes = 540 bytes) com dados cifrados e assinados pela Nintendo. Para gravar um `.bin` numa tag nova é preciso recriptografar os dados para o UID da tag nova, o que exige o arquivo de chaves `key_retail.bin` (160 bytes), que **não é distribuído com este projeto**. O `amiitool.py` é o porte do algoritmo do amiitool para MicroPython: derivação de chaves (DRBG com HMAC-SHA256), AES-128-CTR montado sobre o AES-ECB do `ucryptolib`, as duas assinaturas HMAC e a função `retarget()` que troca o UID e a senha. Na placa a recriptografia leva cerca de 50 ms.

O app `amiibo.py` navega as pastas de `/sd/amiibo/` (arquivos `.bin` ou `.nfc` do Flipper Zero), procura as chaves na pasta do arquivo, em `/sd/amiibo`, nas subpastas e na raiz do cartão, e grava em etapas seguras:

1. **Antes de tocar na tag**: confere a assinatura do arquivo com as chaves e ensaia a recriptografia; se qualquer coisa falhar, não grava.
2. Lê a tag, recusa o que não for NTAG215 ou já estiver travado, recriptografa para o UID dela.
3. Grava as páginas 3–129 **relendo e repetindo** o que não conferiu (até 4 passadas; Esc cancela), depois senha/PACK e configuração.
4. Relê a tag inteira e confere as duas assinaturas: "OK, amiibo valido na tag!".
5. **Não grava as travas** (`GRAVAR_TRAVAS = False`): a tag continua regravável. **Selar tag** é um item separado que relê tudo, confere assinaturas e senha e só então grava os bytes de trava — irreversível, mas necessário: o Switch só reconhece a tag selada.

Outros itens do menu: **Ler tag** (UID, ID do amiibo, assinaturas; S salva `.bin`, N salva `.nfc` em `/sd/amiibo/backup`), **Diagnostico da tag** (GET\_VERSION, número de páginas, CC, travas, configuração e um teste de escrita inofensivo que regrava cada página com o próprio conteúdo), **Autoteste da criptografia** (sem tag), **Tentar reparar tag** e **Selar tag**. Tudo que acontece fica em `/sd/amiibo/log.txt`.

**6.14 `web.py` e `microdot.py` — servidor estilo Flask**

O Flask não roda no MicroPython, mas o **Microdot** copia a API dele: `@app.route('/ola/<nome>')`, `req.args`, `req.form`, devolver um dicionário vira JSON. O `web.py` lê `wifi.json` (`{"ssid": "...", "senha": "..."}`) no cartão ou na flash — se não existir, pergunta na tela e salva — conecta no Wi-Fi e, se não conseguir, cria a rede própria **Mirim** (senha `mirim1234`). Mostra o IP na tela com um log das requisições; Esc desliga o servidor.

Páginas servidas em `http://<ip>/`: painel (RAM, cartão, arquivos da flash e do SD), **editar** (abre qualquer `.py` num `textarea` e salva na placa — teclado grande do celular), **tela** (o texto digitado aparece na tela do Mirim), **led** (liga/desliga o LED da placa) e `/api/info` (JSON). O servidor é assíncrono (`asyncio`): uma tarefa serve as conexões e outra vigia o Esc. O exemplo `meusite.py` mostra como fazer o seu próprio site em 20 linhas reaproveitando a conexão do `web.py`.

**6.15 Exemplos de programas**

Na pasta `exemplos` do pacote: `desenho.py` (primitivas gráficas), `wifi.py` (Wi-Fi + hora por NTP + previsão do tempo pela Open-Meteo), `matrix.py` (chuva de caracteres), `trem.py` (o trenzinho do `sl`) e `meusite.py`. Copie para a flash ou para o cartão e execute pelo menu Arquivos; Esc (ou Esc 3× para os que não leem o teclado) sai.

## 7. Gravar os arquivos e rodar sozinho

**7.1 F5 não grava.** No Thonny, F5 envia o conteúdo do editor pela serial e executa na RAM; ao desligar a placa, some. Foi por isso que o `main.py` falhou com `ImportError: no module named 'term'` na primeira tentativa de boot autônomo.

**7.2 Salvar no dispositivo**

1. Abra o arquivo no Thonny (`Arquivo → Abrir → Este computador`).
2. `Arquivo → Salvar como…` e, na pergunta "Onde salvar?", escolha **Dispositivo MicroPython**, mantendo o mesmo nome. **Confira a aba antes de salvar**: salvar o conteúdo de `term.py` com o nome `edit.py` foi um erro real desta montagem.
3. Repita para todos os arquivos da pasta `sistema` do pacote: `term.py`, `ui.py`, `edit.py`, `shell.py`, `storage.py`, `sdcard.py`, `logo.py`, `icons.py`, `player.py`, `pn532.py`, `amiitool.py`, `amiibo.py`, `nfc.py`, `web.py`, `microdot.py` e `main.py` (o `boot.py` já existe). O `microdot.py` é grande; na primeira execução a placa leva alguns segundos compilando.
4. Confirme no shell: `import os; os.listdir()` deve listar todos.

Alternativa pelo terminal, com `mpremote` (`pipx install mpremote`):

```bash
cd sistema
mpremote connect /dev/ttyACM0 cp *.py :
mpremote connect /dev/ttyACM0 ls
```

**7.3 Rodar sem o Thonny**

O Thonny, enquanto conectado, despeja código auxiliar no REPL e o deixa em "modo raw", sem eco. Com o `dupterm` ativo isso aparece como **tela cheia de texto e teclado que não ecoa**. Não é defeito: é o Thonny ocupando o REPL.

Para usar o aparelho: `Executar → Desconectar` (ou feche o Thonny) e aperte **RESET** no XIAO. O LED pisca três vezes, aparece a tela de abertura com a barra de progresso e em seguida o menu principal.

**7.4 Fluxo de edição recomendado**

- Abra os arquivos **do dispositivo** (`Arquivo → Abrir → Dispositivo MicroPython`). Assim o Ctrl+S salva direto na placa e o que roda no boot é o que você editou.
- Depois de editar: desconecte e RESET para o teste real com o teclado físico.
- Se o `main.py` travar a placa no boot a ponto de o Thonny não conectar, segure BOOT ao plugar o USB e grave o firmware de novo (seção 3).

**7.5 Recuperar o controle quando o Thonny não conecta**

Com o sistema rodando, o Thonny pode falhar com `Could not get raw-paste confirmation` — o `dupterm` e o teclado disputam o REPL. Para retomar: deixe o Thonny conectado (ou em Stop/Restart) e aperte **RESET** no XIAO. O Thonny manda um Ctrl+C assim que vê a placa; como o `main.py` espera 2 s antes de iniciar o terminal, o Ctrl+C interrompe ali e você cai num REPL normal pelo USB, com a tela apagada. Daí é só salvar os arquivos. Se não pegar de primeira, repita o RESET.

## 8. Problemas encontrados e soluções

Tudo isto aconteceu de verdade nesta montagem, na ordem em que apareceu. Use como checklist quando algo não funcionar.

| Sintoma | Causa | Solução |
| --- | --- | --- |
| Thonny: "Can't find esptool" | Thonny do apt não inclui o esptool | `pipx install esptool` (seção 2.2) |
| `FileNotFoundError: stub_flasher_32s3.json` | Pacote esptool do Debian/Ubuntu sem os stubs | Remover o do apt e instalar pelo pipx; ou usar `--no-stub` |
| Após gravar, shell mostra `invalid header: 0xffffffff` e `No such device` | Firmware gravado em 0x1000 (instalador antigo do Thonny) | Regravar pelo terminal com `write_flash -z 0x0` |
| `gc.mem_free()` ≈ 200 mil | Variante de firmware sem PSRAM octal | Gravar a variante SPIRAM\_OCT |
| `I2C.scan()` → `[]` | SDA e SCL trocados ou pino deslocado | Testar a combinação invertida no código; conferir D4/D5 |
| `I2C.scan()` → lista de números aleatórios | Barramento flutuando (GND solto, mau contato) | Reencaixar jumpers, conferir GND |
| `ValueError: invalid dupterm index` | ESP32 só tem o slot 0 | `os.dupterm(con)` sem índice |
| `TypeError: 'bytearray' object doesn't support item deletion` | MicroPython não implementa `del` em fatia de bytearray | Consumir a fila com `q = q[n:]` |
| Display branco com fiação correta | Este módulo exige CS pulsando; CS fixo no GND não funciona | CS em um GPIO, baixar antes e subir depois de cada transação |
| Display branco, backlight ok, nada muda | SPI rápido demais para os resistores de 10 kΩ em série | `LCD_BAUD = 4_000_000` (ou menos) |
| Tela cheia de texto e teclado sem eco | Thonny conectado ocupa o REPL em modo raw | Desconectar o Thonny e apertar RESET |
| Funciona com RESET, mas não ao ligar da fonte | Display inicializado antes de estabilizar; ou `term.py` não gravado | Espera em `start()`; salvar os arquivos no dispositivo |
| `ImportError: no module named 'term'` no boot | Arquivo só rodou via F5, nunca foi salvo na placa | `Salvar como → Dispositivo MicroPython` |
| `AttributeError: 'str' object has no attribute 'ljust'` | MicroPython não tem `str.ljust` | Função `pad()` própria em `ui.py` |
| Tela inunda com "Warning: Comparison between bytes and str" | Comparar `k == 'up'` quando `k` é bytes gera um aviso a cada tecla | Separar com `isinstance(k, str)` antes de comparar |
| `AttributeError: 'module' object has no attribute 'run'` ao chamar `ed()` | Arquivo errado salvo com o nome `edit.py` | Conferir a aba do Thonny antes de "Salvar como"; `dir(edit)` mostra o que foi gravado |
| Thonny: `Could not get raw-paste confirmation` | `dupterm` ativo disputa o REPL com o Thonny | RESET com o Thonny conectado: o Ctrl+C pega na espera de 2 s do `main.py` (seção 7.5) |
| Cartão SD: "no SD card" ou ENODEV | Fio CS/MISO solto, cartão ausente, ou formatado em exFAT | Conferir fios curtos; formatar em FAT32; menu Config → Cartao SD mostra o erro |
| Animações lentas e impossível sair do programa | SPI a 4 MHz e `getkey()` bloqueante | `LCD_BAUD = 20_000_000`, cache de glifos, `ui.key_available()` nos loops e tecla de pânico (Esc 3×) |
| Sistema trava ao abrir arquivo do cartão depois de acelerar o display | Cartão não acompanha 20 MHz | Invólucro `_SD` em `storage.py` troca para 4 MHz a cada acesso ao cartão |
| `UnicodeError` ao listar pasta do cartão | Nome de arquivo com acento | `listar_seguro()` ignora e avisa; renomeie sem acentos |
| `KeyError: 'nfc'` no menu | `icons.py` antigo na placa | Salvar o `icons.py` novo; o menu usa um ícone genérico se faltar |
| Amiibo: "erro de escrita 0x01" em páginas variadas | Tag longe/instável no rádio, ou PWD\_AUTH mandado para tag sem senha (a recusa derruba a tag) | Tag apoiada no centro da antena, PN532 no 5V; o app só autentica se o AUTH0 da tag indicar senha |
| Amiibo gravado, Switch mostra X e nada acontece | Tag sem os bytes de trava | **Selar tag** depois de "Verificacao: OK" |
| NFC Tools diz "Ultralight C" para uma NTAG215 | Identificação errada do app do celular | O **Diagnostico da tag** do Mirim consulta o GET\_VERSION e mostra o chip real |
| Tag ficou inutilizável | Travas gravadas com dados errados (versão antiga do app) | Irreversível. Hoje o app confere tudo antes e nunca trava por padrão |
| Web: a página não abre | Celular em outra rede, ou `wifi.json` errado | Conectar na mesma rede; sem rede, o Mirim cria a rede "Mirim" (senha `mirim1234`) |

**Ordem de diagnóstico que funcionou**

1. Confirme o firmware (`gc.mem_free()`).
2. Confirme o teclado (`I2C.scan()` → `[95]`).
3. Confirme o display com o teste do vermelho.
4. Só então rode o programa — e sempre com o Thonny desconectado no teste final.

Uma regra que economizou tempo: quando um pino é duvidoso, troque no **código** antes de trocar o **fio**. Testar `sda=Pin(5), scl=Pin(6)` e depois `sda=Pin(6), scl=Pin(5)` leva segundos; mexer na protoboard cria novas dúvidas.

## 9. Usando o Mirim

Ao ligar: três piscadas do LED, logo com "MIRIM pocket computer" e a barra de progresso com o friso, e o menu principal em grade de ícones. Em todas as telas: **setas** movem, **Enter** escolhe, **Esc** volta; a barra de título mostra a RAM livre e `[SD]` quando o cartão está montado; o rodapé lembra as teclas válidas. Dentro de um programa que não responde, **Esc três vezes** interrompe.

| Item do menu | O que faz |
| --- | --- |
| Arquivos | Lista os `.py` da flash e do cartão com tamanho e local. Enter abre: Editar, Executar, Renomear, Apagar, Copiar para o outro meio |
| Novo | Pergunta onde salvar (se há cartão) e o nome, e abre o editor |
| Terminal | O REPL `>>>` em tela cheia. `menu()` volta ao menu; `ed("x.py")` abre o editor; `ls()` lista arquivos |
| Musica | Lista os `.wav` de `/sd/musicas` (ou da raiz do cartão) e abre a tela "tocando agora" |
| Amiibo | Arquivos (gravar/verificar/excluir), Ler tag, Diagnostico da tag, Autoteste, Reparar, Selar |
| Web | Duas opções: **Conectar na rede** (a do `wifi.json`) ou **Modo offline**, em que o Mirim cria a rede própria `Mirim` e fica em `192.168.4.1`. A tela mostra o endereço e, no modo offline, o nome e a senha da rede para o celular/PC entrar. Serve o painel/editor pelo navegador; Esc desliga |
| Estudo | Exercícios de Python por nível. Escolha o exercício, escreva a função no editor e rode os testes; o enunciado completo está no app Web, em **Estudo** |
| Config | Submenu de ícones com as quatro opções abaixo. Esc volta ao menu principal |
| Config → Info | Logo + dados do sistema no estilo neofetch: versão, placa, CPU, RAM, flash, cartão, uptime, hora e fonte (Clock), número de programas |
| Config → Teclas | Mostra o código de cada tecla; útil para mapear Fn/Sym do CardKB |
| Config → Cartao SD | Montar (se o cartão foi inserido depois de ligar) ou desmontar antes de retirar |
| Config → Reiniciar | Salva a hora na flash e reinicia a placa |

**No editor**: a barra de status mostra o arquivo (com `*` se há alterações) e linha:coluna; as duas linhas de baixo listam os atalhos, com `^` = Esc: `^S` salvar, `^X` sair, `^R` salvar e rodar, `^W` buscar, `^G` ir para linha, `^K` cortar linha, `^U` colar, `^C` posição. Enter indenta sozinho; Tab insere 4 espaços. Ao rodar, a saída aparece no terminal e Enter volta.

**Gravando um amiibo** (resumo): copie `key_retail.bin` e os `.bin`/`.nfc` para `/sd/amiibo/<pasta>/`; Amiibo → Arquivos → escolha o arquivo → Gravar na tag → aproxime uma NTAG215 em branco até "Verificacao: OK, amiibo valido na tag!" → Ler tag para confirmar as assinaturas → Selar tag → testar no Switch. Uma tag selada fica para sempre com aquele amiibo.

**Música**: converta no PC com `ffmpeg -i x.mp3 -ar 22050 -ac 1 "Artista - Titulo.wav"` e copie para `/sd/musicas/`.

**Web**: crie `/sd/wifi.json` com `{"ssid": "MinhaRede", "senha": "..."}` (ou responda na tela na primeira vez), abra o app Web e acesse o endereço mostrado no celular ou PC.

**Retirando o cartão**: use Config → Cartao SD → Desmontar antes de puxar o cartão, para não corromper o FAT.

## 10. O que mais dá para implementar

O Mirim já é um computador completo para escrever e rodar Python. Daqui em diante, em ordem de esforço:

**Pequenos ajustes (minutos)**

- Cores: `FG`/`BG`/`ACCENT`/`DIM` no topo do `term.py` aceitam qualquer RGB565; dá para oferecer temas no menu.
- Teclas Fn do CardKB: hoje só as setas são traduzidas; use Teste de teclas para descobrir os códigos e mapeie em `ui.getkey()` (Home/End, Page Up/Down, atalhos de salvar).
- Editor: desfazer e realce de sintaxe simples (palavras-chave em outra cor) — o driver já desenha texto em qualquer cor.

**Aplicativos**

Com `ui.py` como base, um app novo é uma função que chama `ui.screen()` e `ui.getkey()`: calculadora, bloco de notas em `.txt`, relógio/cronômetro, jogos simples (snake, 2048) usando `LCD.fill_rect()`. Uma pasta `apps/` no cartão, lida pelo menu, deixaria o sistema extensível sem mexer no `shell.py`.

**Arquivos**

Subpastas no cartão, abrir `.txt` além de `.py`, e um "executar ao ligar": escolher um programa que roda automaticamente no boot em vez do menu.

**Hardware**

- Bateria: o XIAO tem pads BAT+/BAT− com carregador embutido para célula Li-Po de 3,7 V; com 1000 mAh dá várias horas, já que o backlight (\~60 mA) é o maior consumo. Dá para ler a tensão com um divisor resistivo num pino livre e mostrar na barra de título.
- Caixa impressa em 3D, com display, CardKB e leitor de cartão fixos.

**Conectividade**

O app Web já serve um editor e uma API; a partir dele dá para fazer um bloco de notas sincronizado, controle do tocador pelo celular, ou publicar leituras de sensores. O **WebREPL** do MicroPython é outra opção para programar a placa pelo navegador. Bluetooth (BLE) continua sem uso.

**Outras linguagens**

O mesmo hardware roda uLisp (que já traz editor e REPL de Lisp) ou Forth, se quiser experimentar; basta trocar o firmware.

## 11. Novidades da 3ª edição

Entre a 2ª e a 3ª edição o Mirim ganhou bateria, relógio com previsão do tempo, lista de tarefas com alarme, um editor com autocompletar e cores, uma interface web nova e uma placa de circuito impresso. O áudio saiu. Esta seção resume cada mudança; os arquivos estão em `sistema/` dentro do `mirim.zip`.

**11.1 Áudio removido, bateria adicionada.** Veja 4.8. `bateria.py` expõe `pct()`, `temperatura()` e `linhas()`; `ui.py` desenha o ícone na barra superior e `shell.py` mostra os números em **Info**.

**11.2 canvas.py — desenho rápido.** O display é lento quando cada retângulo vai pelo SPI separado. `canvas.py` cria um *framebuffer* RGB565 de tela inteira na PSRAM (`Canvas(framebuf.FrameBuffer)`), você desenha nele com as primitivas do `framebuf` e manda tudo de uma vez com `show()` (\~60 ms a 20 MHz, uns 15 quadros/s). As cores passam por `canvas.rgb(r, g, b)`, que já troca os bytes como o ST7789 espera. O `matrix.py` foi reescrito assim e ficou fluido. O ESP32-S3 tem dois núcleos, mas o MicroPython usa só um para o seu código (o outro cuida do Wi-Fi); a fluidez vem do framebuffer, não de paralelismo.

**11.3 tempo.py — relógio e previsão do tempo.** Ícone **Tempo** no menu. Conecta no Wi-Fi gravado em `/sd/web.json`, acerta o relógio por NTP, localiza a cidade pela geocodificação da Open-Meteo (`/sd/tempo.json` guarda cidade, latitude, longitude e fuso) e busca condições atuais + 4 dias. Desenha com o `canvas.py`: céu em gradiente, sol/lua, nuvens coloridas em movimento, chuva, neve e raio animados, hora grande, umidade, bateria no canto. Teclas: **C** cidade, **R** atualizar, **Esc** sai. Depois de 3 min sem teclado o sistema abre o Tempo como protetor de tela (`OCIOSO_MIN` em `shell.py`); qualquer tecla volta. Nomes com acento aparecem sem acento (`ui.sem_acento`), porque a fonte não tem acentos. Se a cidade não é encontrada, digite só o nome (sem "Coari, AM") ou informe latitude/longitude à mão.

**11.4 tarefas.py — lista de tarefas com alarme.** Ícone **Tarefas** no menu; a lista fica em `/sd/tarefas.json` e pode ser editada no Mirim (**N** nova, **D** concluída, **T** apaga, setas, Enter) ou pela web. Dois modos: calendário do mês (pontinhos azul = pendente, verde = feita, vermelho = atrasada; fim de semana em amarelo) e agenda em lista. Um `machine.Timer` checa a cada 20 s as tarefas na memória; na hora marcada aparece um aviso piscando na barra superior **em qualquer programa** (o driver do display desenha o aviso depois de cada operação) e um `Esc`-código especial é injetado na fila do teclado: o próximo `ui.getkey()` devolve `'alarme'` e abre a janela. A janela nasce **amarela** com um triângulo de exclamação; **Enter** marca como concluída (fica **verde** e fecha sozinha); **Esc** deixa pendente (fica **vermelha**) e um segundo **Esc** fecha. Regra importante aprendida à força: o callback do timer **nunca toca o cartão SD** (o SPI é compartilhado com o display e trava tudo) — o fuso e a lista ficam em memória, o SD só é lido/gravado pelo programa principal.

**11.5 edit.py — autocompletar e cores.** **Tab** completa a palavra: palavras-chave do Python, builtins, identificadores do próprio arquivo, `modulo.` lista o `dir()` do módulo e ` import  ` + Tab lista os módulos disponíveis; com mais de um candidato abre um popup para escolher. As linhas são coloridas por um tokenizador simples (palavra-chave laranja, string amarela, comentário cinza, número ciano, função/classe/decorador em tons próprios). Os atalhos do rodapé (^S salvar, ^X sair…) ficam brancos sobre vermelho. Detalhe de MicroPython: `str.isalnum()` não existe, por isso o helper `_idc()`.

**11.6 web.py — interface nova.** Continua em Microdot (estilo Flask), mas com: página inicial com a logo; gerenciador de arquivos do SD com pastas, criar/renomear/apagar, download e **arrastar-e-soltar** para enviar (por exemplo os `.bin` dos amiibo); editor com Tab-autocompletar e Ctrl+S; calendário de tarefas; escrever na tela; configurações (Wi-Fi editável, cidade/fuso do Tempo, piscar o LED, reiniciar) e página de informações. Limites de upload subiram para 1 MB (antes um arquivo com 300 linhas derrubava o servidor). Sem rede conhecida o Mirim cria o ponto de acesso **Mirim** (senha `mirim1234`, endereço 192.168.4.1), que costuma ser mais rápido que o Wi-Fi de casa; `pm=PM_NONE` desliga a economia de energia do rádio para a página não travar.

**11.7 Métricas do Claude Code.** O app **Metricas** mostra, em cinco telas, o uso de tokens/custo lido de `/sd/metricas.json`. O Mirim não consegue puxar isso sozinho da conta: a única via direta é o Claude Code exportar por OpenTelemetry (`CLAUDE_CODE_ENABLE_TELEMETRY=1`, `OTEL_METRICS_EXPORTER=otlp`, protocolo `http/json`) para um endpoint no próprio Mirim. O script `pc/metricas_claude.py` gera o JSON a partir dos arquivos locais `~/.claude/projects` e envia para a web do Mirim.

**11.8 Display de 2,4" sem placa (ST7789, 10 pinos).** Serve com os mesmos 7 fios; a diferença é o backlight: o painel nu precisa de \~3,0 V com resistor em série ou de um transistor controlado por PWM no **D7** (livre). Nas constantes do `term.py` ajuste 240×320 e os offsets.

**11.9 estudo.py — exercícios de Python.** Ícone **Estudo** no menu (livro aberto). São 30 exercícios em três níveis: **Iniciante** (operadores, `return`, `if`), **Intermediário** (laços, textos, listas) e **Avançado** (Fibonacci, primos, MDC, ordenação, recursão, busca binária). Tudo fica no cartão, em `/sd/estudo`: um JSON por nível com título, descrição, modelo, testes, dica e solução; as respostas em `respostas/<id>.py`; o progresso em `progresso.json`. O app Web ganhou a página **Estudo**, com a lista por nível (✅ nos concluídos), o enunciado com acentos, os exemplos tirados dos testes, a resposta que você digitou, a dica e a solução escondida. A digitação é sempre no Mirim: *Escrever solucao* cria o arquivo com o enunciado em comentários (sem acento, para a fonte 8×8) e abre o editor; *Testar* executa o arquivo num dicionário separado, chama a função com cada caso e compara o resultado (números com vírgula aceitam diferença de 0,0001). O `print()` do aluno é capturado e mostrado no fim, para não desenhar por cima da tela, e **Esc três vezes** interrompe um laço infinito.

## 12. Placa de circuito impresso (50 × 50 mm) e gabaritos para caneta

A montagem em placa perfurada funciona, mas é frágil. A 3ª edição traz uma placa de fenolite **face simples, 50 × 50 mm**, desenhada pelo script `pcb/pcb_mirim.py`, que gera o cobre espelhado (`pcb_cobre.pdf`, imprimir a 100 %), a vista dos componentes (`pcb_componentes.png`) e a lista de material, e faz uma checagem automática (DRC) de cruzamentos e folgas. Trilhas de **0,9 mm**, folga de 0,4 mm, pads em passo 2,54 mm. Os pads são **reforçados**: cada um cresce o quanto a folga deixa (redondos de até 2,5 mm ou ovais de até 2,5 × 4,3 mm), com prioridade para os que levam esforço: J5 da bateria, chave SW1, R1, R2, R3 e os fios XB+/XB−. Na faixa livre de 4 mm vai o texto **MIRIM v0.2** em cobre (espelhado no `pcb_cobre.pdf`, legível na placa pronta).

**Disposição (vista de cima):** chave liga/desliga em cima à esquerda; XIAO no centro sobre duas barras fêmea 1×7, USB-C para cima; duas barras 1×4 para o I²C (CardKB e PN532) em cima à direita; barra 1×7 do display na borda direita; barra 1×6 do cartão SD embaixo à esquerda; barra 1×3 da bateria embaixo à direita; R1/R2 (100 kΩ) e R3 (10 kΩ) à esquerda.

| Conector | Pinos (na ordem da placa) |
| --- | --- |
| J1 display 1×7 | CS DC RST SDA SCL VCC GND |
| J2 cartão SD 1×6 | 3V3 CS MOSI CLK MISO GND |
| J3 CardKB / J4 PN532 1×4 | GND VCC SDA SCL |
| J5 bateria 1×3 | NTC BAT− BAT+ |
| SW1 chave 1×3 | BAT+ · COM · livre (COM vai ao pad **XB+**, fio para o BAT+ do verso do XIAO; **XB−** vai ao BAT−) |

Como a placa tem só uma face, dois **jumpers** de fio isolado ficam do lado dos componentes: JP1 do GND do XIAO ao GND do J1 e JP2 entre RST e VCC do J1. Para o roteamento fechar sem mais fios, três constantes mudam no software (o ESP32-S3 aceita qualquer pino para SPI pela matriz de GPIO, sem perda de velocidade):

```python
# term.py
LCD_SCK, LCD_MOSI = 7, 8        # MOSI passa para o D9
# storage.py
SD_CS = 9                       # D10
SD_MISO = 44                    # D7
# bateria.py
PIN_BAT, PIN_NTC = 1, 2         # divisor no D0, NTC no D1
```

**Transferindo o desenho para o cobre.** Duas formas:

1. **Transferência térmica:** imprima `pcb_cobre.pdf` em impressora laser, papel glossy, a 100 % (confira com régua: pinos a 2,54 mm), passe com ferro quente sobre o cobre lixado e limpo, retire o papel na água e corroa em percloreto de ferro.
2. **Gabarito impresso em 3D + caneta** (`gabarito_stl.py`): o script gera gabaritos de PLA que encaixam por cima da placa (aba de 2,5 mm em volta, folga de 0,3 mm) com ranhuras de 1,0 mm no lugar das trilhas e aberturas com o formato de cada pad (todos os pads são pintados, inclusive os ligados só por fio, como o BAT+ e o XB−). Como paredes finas de PLA se soltam na impressão, as trilhas são divididas automaticamente em **3 gabaritos**, de modo que dentro de cada um nenhuma parede fique mais fina que 1 mm; entalhes na borda indicam o número (1, 2 ou 3) e um entalhe redondo marca o canto da chave. Imprima os três na Bambu Lab A1 (bico 0,2 ou 0,4, camada 0,1 mm, 3 paredes, 100 % de preenchimento, sem suporte; os arquivos `.3mf` já vêm centrados na mesa). Depois encaixe um de cada vez e pinte as ranhuras e furos com caneta permanente de ponta 0,5–0,7 mm (Staedtler Lumocolor 313/318 ou Sharpie Fine), duas demãos; retire, reforce os pads se quiser e corroa. O `gabarito_previa.png` mostra os três gabaritos com o nome de cada pino e rede, para conferir antes de pintar.

O texto MIRIM v0.2 não entra nos gabaritos (as letras são pequenas demais para as paredes de PLA): escreva à mão na faixa livre com a caneta fina, espelhado. Depois de corroer: tire a tinta com acetona, fure com broca de 0,9–1,0 mm, solde primeiro as barras fêmea do XIAO (use o XIAO encaixado para manter o alinhamento), depois os resistores, barras, chave e jumpers. Os fios da bateria vão em J5 e os dois fios curtos XB+/XB− no verso do XIAO. Sem furos de fixação: a placa é fixada na caixa com fita dupla-face ou espaçadores colados.

**Adendo: porta USB-C externa só para carga.** Para carregar o Mirim com a caixa fechada, uma placa USB-C fêmea de 4 pinos (V, D−, D+, G) pode ficar presa na caixa com a entrada para cima. Ligue só dois fios:

| Placa USB-C | XIAO ESP32-S3 |
| --- | --- |
| V | pino **5V** (livre na placa: nenhuma trilha usa) |
| G | **GND** |
| D− e D+ | não ligar |

- A porta nova **só carrega**. Gravar o MicroPython, enviar arquivos e usar o REPL continuam pelo USB-C do próprio XIAO, porque o XIAO ESP32-S3 não expõe os pinos D+/D− (GPIO 19/20) fora do conector dele.
- O 5V do XIAO alimenta o carregador da bateria, então a carga funciona igual à do USB do XIAO (LED amarelo aceso enquanto carrega). Como a chave SW1 fica entre a bateria e o XIAO, a bateria **só carrega com a chave ligada**.
- **Não ligue os dois cabos ao mesmo tempo** (o da porta nova e o do XIAO): as duas fontes de 5 V ficariam ligadas uma na outra.
- Placas de 4 pinos muitas vezes não têm os resistores de 5,1 kΩ nos pinos CC (procure dois resistores marcados `512` ou `5K1` perto do conector). Sem eles, carregadores **USB-C → USB-C** não liberam os 5 V; use um cabo **USB-A → USB-C**.
- Use fio de pelo menos 26 AWG, confira a polaridade antes de ligar e prenda a placa com cola quente ou parafusos M2, sem deixar cola entrar no conector.

## Fontes

- [MicroPython — downloads para ESP32\_GENERIC\_S3](https://micropython.org/download/ESP32_GENERIC_S3/)
- [Makerguides — interface do GMT020-02 com ESP32](https://www.makerguides.com/interface-gmt020-02-display-with-esp32/) (confirma 3,3 V, sem regulador, backlight fixo)
- [Seeed Studio Wiki — XIAO ESP32-S3 pinout](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/)
- [M5Stack — CardKB](https://docs.m5stack.com/en/unit/cardkb_1.1) (endereço I²C 0x5F, códigos das teclas)
- [Documentação do MicroPython — `os.dupterm`](https://docs.micropython.org/en/latest/library/os.html#os.dupterm)
- [micropython-lib — driver `sdcard.py`](https://github.com/micropython/micropython-lib/tree/master/micropython/drivers/storage/sdcard) (MIT)
- [Microdot](https://github.com/miguelgrinberg/microdot) (MIT) — servidor web estilo Flask para MicroPython
- [3dbrew — Amiibo](https://www.3dbrew.org/wiki/Amiibo) — formato da tag e bytes de configuração exigidos pelo console
- [NXP NTAG213/215/216 — datasheet](https://www.nxp.com/docs/en/data-sheet/NTAG213_215_216.pdf) — páginas, OTP, PWD\_AUTH, GET\_VERSION
- [NXP UM0701-02 — PN532 User Manual](https://www.nxp.com/docs/en/user-guide/141520.pdf) — protocolo de quadros I²C
- Arquivos desta montagem: pacote `mirim.zip` (pastas `sistema`, `exemplos`, `pc`, `docs`) e a planilha `pinagem_xiao_esp32s3.xlsx`.
