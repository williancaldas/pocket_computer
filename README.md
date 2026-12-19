<div align="center">

<img src="images/logo_mirim.svg" alt="Logo do Mirim" width="176"/>

# Mirim — Pocket Computer

### 🌿 Um computador de bolso em MicroPython, do protoboard à placa de circuito impresso

[![MicroPython](https://img.shields.io/badge/MicroPython-1.29.0-2B2728.svg?logo=micropython&logoColor=white)](https://micropython.org/)
[![ESP32-S3](https://img.shields.io/badge/Seeed_XIAO-ESP32--S3-E7352C.svg?logo=espressif&logoColor=white)](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/)
[![Python](https://img.shields.io/badge/python-3.13-blue.svg?logo=python&logoColor=white)](https://www.python.org/)
[![Tutorial](https://img.shields.io/badge/tutorial-3ª_edição-2E9E5B.svg)](docs/mirim_tutorial_3ed.md)
[![Status](https://img.shields.io/badge/status-active-success.svg)]()

<img src="images/foto_00.jpeg" alt="Mirim mostrando o menu principal de ícones" width="720"/>

*O menu principal do Mirim, montado numa latinha de metal*

O **Mirim** liga com tela de abertura e cai num menu de ícones. Traz gerenciador de arquivos, editor de código no estilo do *nano*, terminal Python, cartão microSD, relógio com previsão do tempo, lista de tarefas com alarme, leitor/gravador NFC e servidor web no estilo do Flask. Tudo roda no próprio **ESP32-S3**, sem PC.

[Instalação](#-instalação-rápida) •
[Documentação](#-documentação) •
[Características](#-características) •
[Fotos](#-fotos) •
[Hardware](#-hardware) •
[Placa e gabaritos](#-placa-de-circuito-impresso-e-gabaritos) •
[Apoie](#-apoie-o-projeto)

</div>

---

## 📋 Índice

- [Visão Geral](#-visão-geral)
  - [Tecnologias](#tecnologias-utilizadas)
  - [Características](#-características)
  - [Fotos](#-fotos)
  - [Telas](#%EF%B8%8F-telas)
- [Hardware](#-hardware)
  - [Ligações](#ligações-montagem-em-protoboard)
- [Pré-requisitos](#-pré-requisitos)
- [Instalação Rápida](#-instalação-rápida)
- [Configuração](#%EF%B8%8F-configuração)
- [Uso](#-uso)
- [Estrutura do Projeto](#-estrutura-do-projeto)
- [Arquitetura do Sistema](#-arquitetura-do-sistema)
- [Placa de Circuito Impresso e Gabaritos](#-placa-de-circuito-impresso-e-gabaritos)
- [Documentação](#-documentação)
- [Troubleshooting](#-troubleshooting)
- [Roadmap](#-roadmap)
- [Apoie o Projeto](#-apoie-o-projeto)
- [Créditos](#-créditos)
- [Autor](#-autor)

## 🎯 Visão Geral

<div align="center">

```mermaid
graph LR
    K[⌨️ CardKB<br/>I²C 0x5F] --> X
    N[📡 PN532 NFC<br/>I²C 0x24] <--> X
    X[🧠 XIAO ESP32-S3<br/>MicroPython] -->|SPI 20 MHz| D[🖥️ Display ST7789<br/>320×240]
    X <-->|SPI 4 MHz| S[💾 microSD<br/>FAT32]
    B[🔋 Li-Po 2000 mAh<br/>NTC + divisor] --> X
    X <-->|Wi-Fi| W[🌐 Navegador<br/>celular / PC]
    X -->|HTTPS| M[🌦️ Open-Meteo]
```

</div>

O projeto reúne **firmware, hardware e documentação** para montar um computador de bolso completo:

1. 🧠 **Sistema**: menu de ícones, terminal Python redirecionado para a tela e o teclado físico, editor com realce de sintaxe e autocompletar
2. 💾 **Armazenamento**: flash interna + cartão microSD dividindo o mesmo barramento SPI do display
3. 🌐 **Conectividade**: servidor web (Microdot) com gerenciador de arquivos, editor e tarefas no navegador; NTP e previsão do tempo
4. 🔋 **Portátil**: bateria Li-Po com porcentagem, tensão e temperatura na barra de título
5. 🛠️ **Hardware aberto**: placa face simples de 50 × 50 mm e gabaritos impressos em 3D para desenhar as trilhas com caneta

### Tecnologias Utilizadas

<table>
  <tr>
    <td align="center"><b>🐍 MicroPython 1.29</b><br/><sub>firmware SPIRAM_OCT</sub></td>
    <td align="center"><b>🧠 ESP32-S3</b><br/><sub>8 MB flash · 8 MB PSRAM</sub></td>
    <td align="center"><b>🌐 Microdot</b><br/><sub>servidor web estilo Flask</sub></td>
    <td align="center"><b>🌦️ Open-Meteo</b><br/><sub>previsão e geocodificação</sub></td>
    <td align="center"><b>🖨️ STL / 3MF</b><br/><sub>case e gabaritos impressos em 3D</sub></td>
  </tr>
</table>

### ✨ Características

<table>
  <tr>
    <td>
      <h4>📝 Editor estilo nano</h4>
      Realce de sintaxe, autocompletar com <b>Tab</b> (palavras-chave, builtins, <code>dir()</code> de módulos) e <b>^R</b> para salvar e rodar.
    </td>
    <td>
      <h4>💻 Terminal Python</h4>
      O REPL <code>&gt;&gt;&gt;</code> na tela, digitado no CardKB. <code>menu()</code>, <code>ed()</code> e <code>ls()</code> como atalhos.
    </td>
  </tr>
  <tr>
    <td>
      <h4>🌐 Interface Web</h4>
      Arquivos com arrastar e soltar, editor, calendário de tarefas, configurações e informações da placa, tudo pelo navegador.
    </td>
    <td>
      <h4>🌦️ Tempo</h4>
      Relógio grande, céu animado e previsão de 4 dias. Também serve de protetor de tela depois de 3 min parado.
    </td>
  </tr>
  <tr>
    <td>
      <h4>⏰ Tarefas com alarme</h4>
      Calendário do mês e agenda. O aviso pisca na barra superior em qualquer programa.
    </td>
    <td>
      <h4>📡 NFC</h4>
      Leitura, diagnóstico (GET_VERSION) e gravação de tags NTAG215 com o PN532.
    </td>
  </tr>
  <tr>
    <td>
      <h4>🎨 Canvas</h4>
      Framebuffer de tela inteira na PSRAM (~15 quadros/s) para animações e jogos.
    </td>
    <td>
      <h4>🔋 Bateria e relógio</h4>
      Porcentagem pela curva da Li-Po, temperatura pelo NTC e indicação de USB. Data e hora preservadas com o RTC PCF8563 opcional.
    </td>
  </tr>
</table>

### 📸 Fotos

<div align="center">

**Editor de código**

<img src="images/foto_03.jpeg" alt="Editor do Mirim com um programa Python aberto" width="720"/>

*Editor estilo nano com realce de sintaxe, editando um programa direto no cartão SD*

</div>

<details>
<summary>🔧 Ver a montagem por dentro</summary>

<div align="center">

<table>
  <tr>
    <td align="center"><img src="images/foto_02.jpeg" alt="Montagem aberta: placa perfurada com XIAO, leitor microSD e display na tampa" width="360"/></td>
    <td align="center"><img src="images/foto_01.jpeg" alt="Montagem com a bateria Li-Po e o display ligado na tampa" width="360"/></td>
  </tr>
  <tr>
    <td align="center"><sub>Placa perfurada com o XIAO ESP32-S3 e o leitor microSD, e o display na tampa</sub></td>
    <td align="center"><sub>Com a bateria Li-Po de 2000 mAh, a chave liga/desliga e o sistema rodando</sub></td>
  </tr>
</table>

</div>

</details>

### 🖥️ Telas

<div align="center">

**App Tempo**

<img src="images/tela_tempo.png" alt="App Tempo com céu animado e previsão de 4 dias" width="720"/>

*Relógio, condição atual e previsão de 4 dias. O fundo muda com o tempo: tempestade, céu limpo, noite e chuva*

---

**App Tarefas**

<img src="images/tudo_list.webp" alt="App Tarefas: calendário do mês e agenda" width="720"/>

*Calendário do mês (azul = pendente, verde = feita, vermelho = atrasada) e agenda com as tarefas por dia*

---

**Interface Web**

<img src="images/tela_web.png" alt="Interface web do Mirim no celular: início e tarefas" width="640"/>

*Página inicial e calendário de tarefas, abertos no navegador do celular*

</div>

## 🔩 Hardware

| Peça | Modelo | Função |
| --- | --- | --- |
| Microcontrolador | Seeed Studio XIAO ESP32-S3 (8 MB flash, 8 MB PSRAM octal) | Roda o MicroPython |
| Display | 2,0" 240×320, ST7789V, SPI, 7 pinos | Tela |
| Teclado | M5Stack CardKB (I²C, `0x5F`) | Entrada de texto |
| Leitor microSD | Módulo SPI de 6 pinos, 3,3 V | Armazenamento extra |
| Leitor NFC | PN532 V3 em I²C (SW1 ON, SW2 OFF), `0x24` | Tags NTAG215 |
| Bateria | Li-Po 3,7 V / 2000 mAh, 3 fios (com NTC) + chave | Uso sem USB |
| Resistores | 2 × 100 kΩ (divisor) + 1 × 10 kΩ (pull-up do NTC) | Medição da bateria |
| RTC (opcional) | PCF8563 (I²C, `0x51`) + cristal 32,768 kHz | Data e hora com o Mirim desligado |

> ⚠️ Display, teclado, cartão e XIAO trabalham em **3,3 V**. Nunca ligue 5 V neles.

### Ligações (montagem em protoboard)

| Rótulo XIAO | GPIO | Uso |
| --- | --- | --- |
| D0 | 1 | NTC da bateria (pull-up 10 kΩ) |
| D1 | 2 | Tensão da bateria (divisor ÷ 2) |
| D2 | 3 | DC do display |
| D3 | 4 | CS do display |
| D4 | 5 | SCL do CardKB e do PN532 |
| D5 | 6 | SDA do CardKB e do PN532 |
| D6 | 43 | CS do cartão SD |
| D8 | 7 | SCK: SCL do display e CLK do cartão |
| D9 | 8 | MISO do cartão |
| D10 | 9 | MOSI: SDA do display e MOSI do cartão |

As tabelas de cada módulo e a explicação de cada ligação estão na [seção 4 do tutorial](docs/mirim_tutorial_3ed.md#4-ligações).

<details>
<summary>🔌 Ver os esquemas de ligação de cada módulo</summary>

<div align="center">

**Display ST7789**

<img src="images/esquema_display.png" alt="Ligação do display ST7789 no XIAO" width="820"/>

---

**Teclado CardKB**

<img src="images/esquema_teclado.png" alt="Ligação do teclado CardKB no XIAO" width="820"/>

---

**Leitor microSD**

<img src="images/esquema_sd.png" alt="Ligação do leitor microSD no XIAO" width="820"/>

*O esquema mostra o CS no D0; com o NTC da bateria no D0 (3ª edição), o CS vai para o D6 (`SD_CS = 43`)*

---

**Leitor NFC PN532**

<img src="images/esquema_nfc.png" alt="Ligação do leitor NFC PN532 no XIAO" width="820"/>

---

**GPS NEO-6M (GY-GPS6MV2)**

<img src="images/esquema_gps.png" alt="Ligação do GPS NEO-6M no XIAO" width="820"/>

*Opcional. O GPS usa o D6: vale para a [placa de circuito impresso](#-placa-de-circuito-impresso-e-gabaritos), em que o CS do cartão fica no D10. Na protoboard, com o CS do cartão no D6, os dois não funcionam juntos*

</div>

</details>

### Relógio com o Mirim desligado (RTC PCF8563)

A chave SW1 corta toda a energia do XIAO, e o relógio interno do ESP32 zera. Para manter a data e a hora, o Mirim aceita um **PCF8563** no mesmo I²C do teclado, alimentado **direto pela Li-Po, antes da chave** (como o R1 do divisor), sem pilha de botão:

<div align="center">

<img src="images/ligacao_pcf8563.svg" alt="Esquema de ligação do RTC PCF8563 no Mirim" width="900"/>

*VDD do PCF8563 no BAT+ antes da chave SW1; SDA e SCL no mesmo barramento do CardKB e do PN532*

</div>

| PCF8563 | Liga em | Observação |
| --- | --- | --- |
| VDD | BAT+ (antes da SW1) | Consome ~0,25 µA com o Mirim desligado |
| GND | GND | — |
| SDA | D5 (GPIO 6) | Mesmo fio do CardKB e do PN532 |
| SCL | D4 (GPIO 5) | Mesmo fio do CardKB e do PN532 |

O módulo [`system/relogio.py`](system/relogio.py) escolhe a melhor fonte no boot:

1. **RTC PCF8563**, se encontrado em `0x51` e com a hora válida;
2. **NTP em segundo plano**, se houver `wifi.json` e a hora não for confiável (não atrasa o boot; o Wi-Fi desliga sozinho depois);
3. **Última hora salva na flash** (`/relogio.json`), marcada como *aprox.*

Sempre que o NTP acerta a hora (no boot, no app Tempo ou no app Web), o PCF8563 é atualizado. O RTC é opcional: sem ele, valem só as opções 2 e 3. A fonte atual aparece em **Config → Info → Clock**. Com o RTC instalado, o scan I²C esperado passa a ser `[36, 81, 95]`.

## 🔧 Pré-requisitos

- **Linux** (Ubuntu ou derivado, recomendado) ou macOS
- **Python 3** com `pipx`
- **esptool** e **mpremote** (ou o editor [Thonny](https://thonny.org/))

```bash
pipx install esptool
```

```bash
pipx install mpremote
```

- Firmware **MicroPython v1.29.0**, seção *Support for Octal-SPIRAM* em [micropython.org/download/ESP32_GENERIC_S3](https://micropython.org/download/ESP32_GENERIC_S3/)

O passo a passo está nas seções [2. Preparar o Ubuntu](docs/mirim_tutorial_3ed.md#2-preparar-o-ubuntu) e [3. Baixar e gravar o MicroPython](docs/mirim_tutorial_3ed.md#3-baixar-e-gravar-o-micropython).

## 🚀 Instalação Rápida

**1. Clone o repositório**

```bash
git clone https://github.com/williancaldas/pocket_computer.git
```

**2. Grave o firmware** (segure **BOOT** ao conectar o USB; ajuste a porta com `ls /dev/ttyACM*`; no esptool v5 use `erase-flash` / `write-flash`)

```bash
esptool --chip esp32s3 --port /dev/ttyACM0 erase_flash
```

```bash
esptool --chip esp32s3 --port /dev/ttyACM0 write_flash -z 0x0 ESP32_GENERIC_S3-SPIRAM_OCT-20260824-v1.29.0.bin
```

**3. Copie o sistema para a flash** e renomeie o Microdot:

```bash
mpremote connect /dev/ttyACM0 cp system/*.py :
```

```bash
mpremote connect /dev/ttyACM0 mv :mycrodot.py :microdot.py
```

**4. Prepare o cartão microSD** (formatado em **FAT32**) copiando o conteúdo de `sd/` para a raiz.

**5. Desconecte o Thonny/mpremote e aperte RESET.** O LED pisca 3 vezes, aparece a tela de abertura e, em seguida, o menu.

**Atualizações pela rede (sem cabo).** Depois da primeira gravação, abra o app **Web** no Mirim e envie do PC só os scripts que mudaram:

```bash
python3 descktop/atualizar_mirim.py <IP-do-Mirim> --reiniciar
```

O script usa a própria API do app Web (`/api/upload`), checa a sintaxe antes de enviar, grava `mycrodot.py` como `microdot.py` e deixa `term.py`, `main.py` e `boot.py` por último. Ele lembra o que já foi enviado em `descktop/.mirim_enviados.json` (local, no `.gitignore`). Outras formas: `--git main` (o que mudou em relação a uma branch), `--todos`, nomes de arquivos (`relogio.py shell.py`), `--simular` e `--marcar` (registra a placa como atualizada depois de gravar por USB). Se uma atualização deixar a placa sem ligar, regrave por USB com o `mpremote`.

> 💡 No Thonny, **F5 não grava** o arquivo na placa. Use *Salvar como → Dispositivo MicroPython* ([seção 7](docs/mirim_tutorial_3ed.md#7-gravar-os-arquivos-e-rodar-sozinho)).

## ⚙️ Configuração

### Wi-Fi

No Mirim, abra **Config → Wi-Fi**, escolha a rede e digite a senha. Ela só é guardada depois que a conexão dá certo, e a última rede conectada é a usada pelos outros apps.

Também dá para preparar o cartão no computador. As credenciais **não são versionadas**: copie o modelo e edite com os dados da sua rede:

```bash
cp sd/wifi.example.json sd/wifi.json
```

```json
{"ssid": "sua-rede", "senha": "sua-senha"}
```

As redes usadas antes ficam na lista `redes` do mesmo arquivo, para conectar sem pedir a senha de novo. O arquivo pode ficar em `/sd/wifi.json` ou `/wifi.json`. Sem rede conhecida, o app **Web** cria o ponto de acesso `Mirim` (endereço `192.168.4.1`) com a senha padrão de `AP_SENHA` em [system/web.py](system/web.py). **Troque essa senha** antes de usar o modo AP em locais públicos.

### Estudo de Python

Os exercícios, as descrições, as suas respostas e o progresso ficam **no cartão SD**, em `/sd/estudo` (vêm de [`sd/estudo/`](sd/estudo/), copiada junto com o resto de `sd/`):

| Arquivo | Conteúdo |
| --- | --- |
| `1_iniciante.json`, `2_intermediario.json`, `3_avancado.json` | Um nível por arquivo: título, descrição, modelo da função, testes, dica e solução de cada exercício |
| `respostas/<id>.py` | O código digitado no Mirim; começa com o enunciado em comentários |
| `progresso.json` | Exercícios concluídos (todos os testes passaram) |

Fluxo: abra o app **Web** e leia o exercício em **Estudo → Python** no celular ou PC. A página continua aberta mesmo depois que o servidor é desligado. Depois, no Mirim, vá em **Estudo → Python** → nível → exercício → *Escrever solucao*. Ao sair do editor, o app oferece rodar os testes, e o resultado mostra cada chamada, o que a sua função devolveu e o que era esperado. Laços infinitos são interrompidos com **Esc três vezes**. Para criar exercícios novos, acrescente itens nos JSON ou um arquivo `4_meu_nivel.json` com o mesmo formato.

### Cartões de memória

Cada baralho é um arquivo de texto em `/sd/cartoes` (vêm de [`sd/cartoes/`](sd/cartoes/)). Para criar outro, de qualquer assunto, faça um arquivo `.txt` nessa pasta, no Mirim ou pelo app Web:

```text
# titulo: Capitais
# frente: Estado
# verso: Capital

[Centro-Oeste]
Goiás | Goiânia
Mato Grosso | Cuiabá
```

Cada linha é `frente | verso | exemplo | tradução do exemplo`; os exemplos são opcionais, e várias respostas certas se separam com `;`. Acentos, maiúsculas e artigos não contam na correção. Cada acerto faz o cartão demorar mais a voltar (1, 3, 7, 15, 30, 60 e 120 dias), e o erro o traz de volta na mesma sessão. O progresso fica em `/sd/cartoes/progresso`, gravado a cada resposta. O app usa a data do Mirim, então ligue o Wi-Fi uma vez se a hora não estiver certa.

Os comandos do app **Terminal** ficam em `/sd/comandos`, no mesmo formato. A linha `# correcao: exata` faz maiúsculas, traços e símbolos contarem, e uma barra vertical dentro do comando se escreve `\|`.

As perguntas do app **Circuitos** ficam em `/sd/perguntas/circuitos.txt` (vêm de [`sd/perguntas/`](sd/perguntas/)). Para acrescentar uma:

```text
[Tema]
? A pergunta
+ A resposta certa
- Uma errada
- Outra errada
= A explicação
```

O app **SQL** lê as tabelas de `/sd/sql/banco.json` e os exercícios de `/sd/sql/N_nivel.json` (vêm de [`sd/sql/`](sd/sql/)). Cada exercício tem `id`, `titulo`, `pergunta`, `tabelas`, `dica`, `solucao` e, se a ordem das linhas contar, `"ordem": true`.

As questões do app **Concursos** ficam em `/sd/concursos` (vêm de [`sd/concursos/`](sd/concursos/)), um arquivo por matéria, no mesmo formato e com `# nome: Matéria` no começo: um arquivo novo entra sozinho no menu. As de lei citam o artigo, e a linha `# confere: lei artigo | trecho` guarda o texto oficial que sustenta a resposta, comparado em 19/12/2026. As questões são próprias, não de bancas. A lei muda: confira sempre o edital.

O laboratório do app **Pentest** está em `/sd/perguntas/pentest_lab.json`: aparelhos, portas, missões e achados de uma rede que não existe. O "terminal" só lê esse arquivo. As perguntas ficam em `/sd/perguntas/pentest.txt` e os cartões de comandos em `/sd/pentest`. Use o que aprender somente em redes suas ou com autorização por escrito: invadir aparelho alheio é crime (Código Penal, art. 154-A).

### Acesso ao app Web

O app Web só atende aparelhos aprovados. Na primeira vez, o navegador mostra um código de 4 dígitos, e o mesmo código aparece na tela do Mirim com o IP de quem pediu. **Enter** permite e **Esc** nega. O aparelho aprovado recebe um cookie e não pede de novo; o Mirim lembra os 8 últimos. Em **Config → Aparelhos com acesso** dá para tirar o acesso de todos.

O `atualizar_mirim.py` faz o mesmo pedido na primeira vez e guarda o cookie em `descktop/.mirim_acesso.json`, que não vai para o Git.

A conexão é HTTP, sem cifra: quem captura o tráfego da rede pode copiar o cookie. Use o app Web só em rede sua.

### Estudo no app Web

A aba **Estudo** do app Web tem os mesmos apps da categoria no Mirim. Dá para ver o progresso, ler os exercícios de Python e SQL, buscar nos baralhos e treinar as questões com correção na própria página. Também dá para **criar baralhos, cartões, matérias e questões** sem editar o arquivo à mão. O progresso só muda quando você estuda no Mirim.

### Amiibo (NFC)

Gravar amiibo exige o arquivo de chaves `key_retail.bin` (160 bytes), que **não é distribuído** com este projeto por questões de direitos autorais. Coloque o seu na raiz do cartão SD. Chaves e `.bin` de amiibo estão no `.gitignore`.

### Métricas do Claude Code (opcional)

```bash
python3 descktop/metricas_claude.py --mirim <IP-do-Mirim>
```

Lê os registros locais em `~/.claude/projects`, gera `metricas.json` e envia para o cartão do Mirim (com o app Web no ar). O arquivo gerado tem dados pessoais de uso e está no `.gitignore`.

## 🕹️ Uso

Em todas as telas: **setas** movem, **Enter** escolhe, **Esc** volta. Num programa que não responde, **Esc três vezes** interrompe.

| Menu | O que faz |
| --- | --- |
| Arquivos | Lista os `.py` da flash e do cartão: editar, executar, renomear, apagar, copiar |
| Novo | Cria um arquivo e abre o editor |
| Tempo | Relógio e previsão (**C** cidade, **R** atualiza) |
| Tarefas | Calendário e agenda (**N** nova, **D** concluída, **T** apaga) |
| Estudo | Categoria com os apps de estudo: **Python**, **Cartões**, **Contas**, **Terminal**, **Morse**, **Circuitos**, **SQL**, **Concursos** e **Pentest** |
| Estudo → Python | 30 exercícios de Python em 3 níveis (Iniciante, Intermediário, Avançado). Leia o enunciado no app Web (**Estudo → Python**), digite a função no Mirim e rode os testes |
| Estudo → Cartões | Cartões de memória com repetição espaçada, sem internet. Vem com dois baralhos de inglês (básico e para programar): digite a tradução ou só vire o cartão (**S** inverte o sentido, **N** novos por dia, **L** lista) |
| Estudo → Contas | Matemática rápida: 60 segundos, três níveis e recorde. A resposta certa passa sozinha; **Enter** desiste da conta e custa 2 segundos |
| Estudo → Terminal | "Qual comando faz isto?": 80 comandos de terminal e Git no mesmo esquema dos cartões. Só compara o texto, não executa nada |
| Estudo → Morse | Ler o código piscando na tela e transmitir com as setas (← ponto, → traço). Cinco velocidades, ajuda que deixa os sinais na tela, e duas letras novas a cada rodada com 13 certas em 15 |
| Estudo → Circuitos | Lei de Ohm, resistor para LED, divisor de tensão, cores do resistor, pinos do XIAO com o que o Mirim usa em cada um, e rodadas de 10 perguntas |
| Estudo → SQL | 30 exercícios em 3 níveis, num banco pequeno que roda no próprio Mirim e corrigidos pelo resultado, e um modo livre. Tem `JOIN`, grupos, subconsultas, `INSERT`, `UPDATE` e `DELETE` |
| Estudo → Concursos | 130 questões de português, lógica, direito constitucional e administrativo, Lei Orgânica do DF e LC 840: rodadas de 10 por matéria, simulado de 20 e revisão do que você errou |
| Estudo → Pentest | Segurança de rede, só para estudar: laboratório **simulado** com 11 missões e relatório, 50 perguntas, treino de portas e cartões de comandos. O app não varre nem conecta em nada |
| Amiibo | Ler, diagnosticar, gravar, verificar e selar tags |
| Brasília | Categoria com os apps da cidade: **Rotas**, **Ônibus** e **SOS DF** |
| Brasília → Rotas | Navegação de bicicleta com o GPS: mapa offline, rotas com curvas, ciclovias do DF, busca de destino e passeios gravados |
| Brasília → Ônibus | Linhas de ônibus do DF (dados abertos da Semob-DF): busca por linha, bairro ou perto de mim, horários, paradas, mapa do trajeto, ônibus ao vivo e **Acompanhar a viagem** com o GPS, que avisa a hora de descer |
| Brasília → SOS DF | Emergência no DF sem internet: UPA, hospital, delegacia e bombeiros **mais perto** com distância, seta e rota pelo GPS, **telefones** de emergência e **ocorrências** da sua região (SSP-DF). Com Wi-Fi, **alertas da cidade**: avisos do INMET, qualidade do ar, UV, dengue e nível dos reservatórios (Descoberto, Santa Maria e Paranoá) |
| Web | Escolha entre **conectar na rede** salva ou o **modo offline**, em que o Mirim cria a rede própria `Mirim` (IP `192.168.4.1`). A tela mostra o endereço para abrir no navegador e, no modo offline, a rede e a senha. Enquanto o servidor está no ar, mostra ao vivo CPU, memória, aparelhos conectados, sinal, pedidos e tempo de resposta; ← → trocam a lista de baixo (registro, aparelhos, sistema e recado) e ↑ ↓ rolam |
| Config | Submenu de configurações com **Info**, **Wi-Fi**, **Métricas**, **Terminal**, **Teclas**, **Cartão SD** e **Reiniciar** |
| Config → Info | Dados do sistema no estilo do *neofetch*, incluindo a fonte da hora (RTC, NTP ou aprox.) |
| Config → Wi-Fi | Lista as redes por perto com sinal e cadeado: escolha uma, digite a senha (**Tab** mostra) e o Mirim conecta, testa a internet e guarda a rede. Também desconecta, troca a senha, esquece a rede e aceita nome oculto; **R** procura de novo |
| Config → Métricas | Uso da IA: tokens, sessões e custo estimado (dados enviados do computador) |
| Config → Terminal | REPL em tela cheia: `menu()`, `ed("x.py")`, `ls()` |
| Config → Teclas | Mostra o código de cada tecla do CardKB |
| Config → Cartão SD | Montar ou desmontar antes de retirar |
| Config → Reiniciar | Reinicia a placa (salva a hora antes) |

**Atalhos do editor** (`^` = Esc): `^S` salvar · `^X` sair · `^R` salvar e rodar · `^W` buscar · `^G` ir para linha · `^K` cortar · `^U` colar.

O guia completo está em [9. Usando o Mirim](docs/mirim_tutorial_3ed.md#9-usando-o-mirim).

## 📁 Estrutura do Projeto

```
pocket_computer/
├── system/                  # gravado na flash da placa
│   ├── main.py              # boot: splash, SD, alarme, menu
│   ├── tema.py              # design system: as cores de todas as telas (docs/design-system.md)
│   ├── term.py              # driver ST7789 + terminal + CardKB + REPL na tela
│   ├── ui.py                # componentes de interface (menus, telas, prompts)
│   ├── shell.py             # menu principal e gerenciador de arquivos
│   ├── edit.py              # editor estilo nano com cores e autocompletar
│   ├── canvas.py            # framebuffer de tela inteira (PSRAM)
│   ├── storage.py, sdcard.py# cartão microSD no SPI compartilhado
│   ├── web.py, meusite.py   # servidor web e exemplo de site próprio
│   ├── mycrodot.py          # Microdot (gravar como microdot.py)
│   ├── tempo.py             # relógio + previsão (Open-Meteo)
│   ├── tarefas.py           # tarefas com alarme
│   ├── amiibo.py, amiitool.py, pn532.py   # NFC
│   ├── bateria.py           # nível, temperatura e USB
│   ├── relogio.py           # data e hora: RTC PCF8563, NTP e flash
│   ├── player.py            # tocador WAV via I²S (legado da 2ª edição)
│   ├── metricas.py          # painel de uso do Claude Code
│   ├── gps.py, mapas.py     # GPS de bicicleta: mapa offline, rotas, curvas e passeios gravados
│   ├── gps_online.py        # A-GPS (AssistNow), busca de destino e rota enviada pelo celular
│   ├── bussola.py           # bússola QMC5883 (módulos como o BZ-251): rumo certo mesmo parado
│   ├── ciclovias.py         # ciclovias do DF por cima do mapa do GPS e tela para passear por elas
│   ├── web_gps.py           # aba GPS do app Web: baixar mapas, montar rotas, configurar o módulo
│   ├── onibus.py            # app Ônibus: linhas do DF, horários, paradas, acompanhar a viagem com o GPS
│   ├── onibus_dados.py      # download dos dados abertos da Semob-DF e consultas (linhas, paradas, horários)
│   ├── web_onibus.py        # aba Ônibus do app Web: busca, mapa da linha, horários e ônibus ao vivo
│   ├── web_estudo.py        # aba Estudo do app Web: progresso, baralhos, questões, SQL e Python
│   ├── acesso.py            # quem pode usar o app Web: cada aparelho novo é aprovado na tela do Mirim
│   ├── telas.py             # listas, avisos e cores do texto usados pelos apps GPS e Ônibus
│   ├── emergencia.py        # app SOS DF: perto de mim, telefones, alertas da cidade e ocorrências por região
│   ├── emergencia_dados.py  # dados do SOS DF: CNES, INMET, Open-Meteo, InfoDengue, ANA e consultas
│   ├── painel.py            # telas no estilo painel (moldura, números em blocos, barras e listas)
│   ├── espera.py            # tela de espera animada: conexões, buscas, downloads e contas demoradas
│   ├── cartoes.py           # app Cartões: baralhos em texto no cartão SD e repetição espaçada
│   ├── comandos.py          # app Terminal: comandos de terminal e Git, com o motor do app Cartões
│   ├── contas.py            # app Contas: matemática rápida contra o relógio
│   ├── morse.py             # app Morse: receber e transmitir
│   ├── circuitos.py         # app Circuitos: calculadoras, cores do resistor, pinos e perguntas
│   ├── sql.py, sqlmini.py   # app SQL: exercícios e o interpretador de SQL em memória
│   ├── concursos.py         # app Concursos: questões, simulado e revisão dos erros
│   ├── pentest.py, pentest_lab.py # app Pentest: menu e laboratório simulado
│   ├── quiz.py              # perguntas de múltipla escolha, sorteio e recordes dos apps de estudo
│   ├── wifi.py              # app Wi-Fi (Config): procurar redes, senha, conectar e redes salvas
│   ├── monitor.py           # painel ao vivo do app Web: CPU, memória, aparelhos, sinal e registro
│   └── icons.py, logo.py    # bitmaps 1 bpp
├── sd/                      # exemplos para o cartão microSD
│   ├── clima_local.py, matrix.py, locomotiva.py, sol.py
│   ├── estudo/              # exercícios de Python (um JSON por nível) e suas respostas
│   ├── cartoes/             # baralhos dos cartões de memória (um .txt por baralho) e o seu progresso
│   ├── comandos/            # baralhos do app Terminal: terminal e Git
│   ├── perguntas/           # perguntas de múltipla escolha dos apps de estudo
│   ├── concursos/           # questões do app Concursos, um arquivo por matéria
│   ├── pentest/             # cartões de comandos do app Pentest
│   ├── sql/                 # tabelas e exercícios do app SQL
│   ├── mapas/               # mapa de exemplo de Brasília (.map, .gra), a rota de bicicleta e as ciclovias do DF
│   ├── emergencia/          # SOS DF: locais de emergência e ocorrências da SSP-DF (gerados no PC)
│   └── wifi.example.json    # modelo de configuração do Wi-Fi
├── descktop/                # scripts do PC: atualizar pela rede, métricas do Claude Code, mapas do GPS
├── stl/                     # case do Mirim: case_pocket_computer_mirim (.stl, .3mf e .f3d do Fusion)
│   └── gabaritos/           # gabaritos 3D (STL / 3MF) + gerador
├── docs/                    # tutorial completo (MD e PDF) e notas técnicas
└── images/                  # logo, fotos, telas, esquemas e placa
```

## 🏗️ Arquitetura do Sistema

<div align="center">

```mermaid
graph TD
    BOOT[main.py] --> TERM[term.py<br/>display + teclado + REPL]
    BOOT --> STO[storage.py<br/>microSD]
    BOOT --> TAR[tarefas.py<br/>timer de alarme]
    BOOT --> SH[shell.py<br/>menu de ícones]
    TERM --> UI[ui.py<br/>screen · menu · getkey]
    UI --> SH
    SH --> ED[edit.py]
    SH --> WEB[web.py + microdot]
    SH --> TEM[tempo.py]
    SH --> AMI[amiibo.py → pn532 · amiitool]
    SH --> MET[metricas.py]
    TEM --> CAN[canvas.py]
    UI --> BAT[bateria.py]
    BOOT --> REL[relogio.py<br/>PCF8563 · NTP · flash]
```

</div>

- **Um único barramento SPI** para display (20 MHz) e cartão (4 MHz). `storage.py` troca a velocidade a cada acesso.
- **Um único barramento I²C** para CardKB, PN532 e o RTC opcional. Uma trava (`I2C_LOCK`) impede que o teclado, lido a cada 30 ms, interrompa uma transação NFC.
- **O timer de alarme nunca acessa o SD**. A lista de tarefas fica em memória, e só o programa principal lê e grava o cartão.

Detalhes de cada módulo em [6. Os módulos do sistema](docs/mirim_tutorial_3ed.md#6-os-módulos-do-sistema).

## 🛠️ Placa de Circuito Impresso e Gabaritos

<div align="center">

<img src="images/esquema_componentes.png" alt="Placa do Mirim, vista dos componentes" width="480"/>

*Placa face simples de 50 × 50 mm, vista de cima (cobre em cinza). Imprimir a 100 %, com pinos a 2,54 mm.*

</div>

A 3ª edição troca a placa perfurada por uma placa de fenolite **face simples** com trilhas de 0,9 mm e dois jumpers de fio (JP1 e JP2). Para fechar o roteamento, três pinos mudam no software:

```python
# term.py
LCD_SCK, LCD_MOSI = 7, 8        # MOSI passa para o D9
# storage.py
SD_CS = 9                       # D10
SD_MISO = 44                    # D7
# bateria.py
PIN_BAT, PIN_NTC = 1, 2         # divisor no D0, NTC no D1
```

<details>
<summary>🖨️ Ver os gabaritos para desenhar as trilhas com caneta</summary>

<div align="center">

<img src="images/gabarito_previa.png" alt="Os três gabaritos com o nome de cada rede" width="900"/>

*Gabaritos 1, 2 e 3 com as redes de cada um. As trilhas são divididas para que nenhuma parede de PLA fique mais fina que 1 mm.*

</div>

Os arquivos ficam em [stl/gabaritos/](stl/gabaritos/) (`.stl` e `.3mf`, já centrados na mesa) e são gerados por [gabarito_stl.py](stl/gabaritos/gabarito_stl.py).

**Impressão sugerida:** camada 0,1 mm, 3 paredes, 100 % de preenchimento, sem suporte.
**Pintura:** caneta permanente de ponta 0,5–0,7 mm, duas demãos, um gabarito de cada vez. Depois é só corroer, furar com broca de 0,9–1,0 mm e soldar.

</details>

**Adendo: porta USB-C só para carga.** Uma placa USB-C fêmea de 4 pinos (V, D−, D+, G) presa na caixa, com a entrada para cima, carrega o Mirim com a caixa fechada. Ligue só **V → 5V** e **G → GND** do XIAO; D+ e D− ficam soltos. Essa porta não grava nem dá acesso ao REPL, a bateria só carrega com a chave ligada e os dois cabos (o dela e o do XIAO) não devem ser ligados juntos. Detalhes no [tutorial, seção 12](docs/mirim_tutorial_3ed.md#12-placa-de-circuito-impresso-50--50-mm-e-gabaritos-para-caneta).

O processo completo (transferência térmica ou caneta, corrosão e solda) está em [12. Placa de circuito impresso](docs/mirim_tutorial_3ed.md#12-placa-de-circuito-impresso-50--50-mm-e-gabaritos-para-caneta).

## 📚 Documentação

O [**tutorial do Mirim (3ª edição)**](docs/mirim_tutorial_3ed.md) reconstrói passo a passo toda a montagem, incluindo os erros encontrados. Também está disponível em [PDF](docs/mirim_tutorial_3ed.pdf).

| Seção | Conteúdo |
| --- | --- |
| [1. O que vamos construir](docs/mirim_tutorial_3ed.md#1-o-que-vamos-construir) | Visão geral, hardware, conceitos (MicroPython, REPL, SPI, I²C) |
| [2. Preparar o Ubuntu](docs/mirim_tutorial_3ed.md#2-preparar-o-ubuntu) | Thonny, esptool, permissões da porta serial |
| [3. Baixar e gravar o MicroPython](docs/mirim_tutorial_3ed.md#3-baixar-e-gravar-o-micropython) | Escolha da variante e gravação do firmware |
| [4. Ligações](docs/mirim_tutorial_3ed.md#4-ligações) | Pinagem do XIAO, display, CardKB, SD, NFC e bateria |
| [5. Testes no REPL](docs/mirim_tutorial_3ed.md#5-testes-no-repl-antes-do-programa) | Scan I²C, teste do vermelho, validação antes do sistema |
| [6. Os módulos do sistema](docs/mirim_tutorial_3ed.md#6-os-módulos-do-sistema) | Como funciona cada arquivo `.py` |
| [7. Gravar os arquivos](docs/mirim_tutorial_3ed.md#7-gravar-os-arquivos-e-rodar-sozinho) | Thonny, mpremote e boot sem o PC |
| [8. Problemas e soluções](docs/mirim_tutorial_3ed.md#8-problemas-encontrados-e-soluções) | Checklist de erros reais e como resolver |
| [9. Usando o Mirim](docs/mirim_tutorial_3ed.md#9-usando-o-mirim) | Menus, editor, amiibo, web, cartão |
| [10. O que mais dá para implementar](docs/mirim_tutorial_3ed.md#10-o-que-mais-dá-para-implementar) | Ideias de apps, hardware e conectividade |
| [11. Novidades da 3ª edição](docs/mirim_tutorial_3ed.md#11-novidades-da-3ª-edição) | Bateria, canvas, Tempo, Tarefas, editor e web novos |
| [12. Placa e gabaritos](docs/mirim_tutorial_3ed.md#12-placa-de-circuito-impresso-50--50-mm-e-gabaritos-para-caneta) | PCB 50 × 50 mm e gabaritos 3D |

Os problemas com tarefas em segundo plano (o NTP do boot disputando o Wi-Fi e a tentativa de manter a web do Estudo no ar durante a digitação) estão em [**Tarefas em segundo plano**](docs/segundo_plano.md): sintomas, causas, correções e o que ficou em aberto.

A falha em que o GPS pela UART não recebia nada no D6 está em [**GPS pela UART: nada chega no D6**](docs/gps_pino_d6.md): sintoma, medições, causa, correção e como diagnosticar.

## 🩺 Troubleshooting

<details>
<summary>Ver os problemas mais comuns</summary>

| Sintoma | Solução |
| --- | --- |
| `invalid header: 0xffffffff` após gravar | Regravar com `write_flash -z 0x0` |
| `gc.mem_free()` ≈ 200 mil | Gravar a variante **SPIRAM_OCT** |
| `I2C.scan()` → `[]` | SDA/SCL trocados ou pino deslocado: conferir D4/D5 |
| Display branco com a fiação correta | CS precisa ir a um GPIO (não fixo no GND); baixar `LCD_BAUD` |
| Tela cheia de texto e teclado sem eco | Thonny ocupando o REPL: desconectar e apertar RESET |
| `ImportError: no module named 'term'` no boot | O arquivo só rodou via F5; salvar no dispositivo |
| Cartão SD: "no SD card" / ENODEV | Fios curtos, cartão em **FAT32** (exFAT não funciona) |
| Thonny: `Could not get raw-paste confirmation` | RESET com o Thonny conectado; o Ctrl+C pega na espera de 2 s do `main.py` |
| A página web não abre | Mesma rede no celular; sem rede, conectar no AP `Mirim` |
| GPS pela UART: 0 byte, com a fiação certa | O console serial do firmware segurava o D6; o `gps.py` agora solta o pino. Detalhes em [GPS pela UART: nada chega no D6](docs/gps_pino_d6.md) |
| "Conectar na rede" cai sempre na rede própria | Ler as linhas `Motivo:` e `Rede vista:` no log do app Web. Detalhes em [Tarefas em segundo plano](docs/segundo_plano.md#2-problema-1-o-ntp-do-boot-disputando-o-wi-fi) |

Ordem de diagnóstico: **firmware** (`gc.mem_free()`) → **teclado** (`I2C.scan()` → `[95]`) → **display** (teste do vermelho) → **programa**.

Lista completa em [8. Problemas encontrados e soluções](docs/mirim_tutorial_3ed.md#8-problemas-encontrados-e-soluções).

</details>

## 🗺️ Roadmap

- [x] Terminal, editor e gerenciador de arquivos
- [x] Cartão microSD no SPI compartilhado
- [x] Servidor web com gerenciador de arquivos
- [x] Bateria com medição de carga e temperatura
- [x] Tempo, Tarefas e Canvas (3ª edição)
- [x] Placa de circuito impresso e gabaritos 3D
- [x] Data e hora preservadas ao desligar (RTC PCF8563 + NTP)
- [x] App GPS Bike: mapa offline, rotas com curvas, A-GPS, busca de destino, recálculo, vento e subidas
- [x] GPS: voltas cronometradas por trecho na rota, recorde e comparação das voltas no app Web
- [x] GPS: ciclovias do DF inteiro no mapa (dados abertos da Semob-DF), sem internet
- [x] Design system: cores e telas padronizadas em todos os apps ([guia](docs/design-system.md))
- [x] App Ônibus: linhas, paradas e horários do DF sem internet, ônibus ao vivo e aviso da hora de descer
- [x] App SOS DF: emergência perto de mim, telefones, alertas da cidade e ocorrências por região
- [x] App Cartões: repetição espaçada com baralhos de inglês, e baralhos próprios em arquivos de texto
- [x] Apps Contas (matemática rápida) e Terminal (comandos de terminal e Git)
- [x] Apps Morse (receber e transmitir) e Circuitos (eletrônica)
- [x] App SQL: exercícios com um interpretador de SQL no próprio Mirim
- [x] App Concursos: base geral do DF, com simulado e revisão dos erros
- [x] App Pentest: laboratório de rede simulado, perguntas, portas e comandos
- [ ] GPS: mapa sob demanda (baixar a próxima região perto da borda do mapa e ao longo da rota)
- [ ] GPS: localização ao vivo para a família e alerta de possível queda (liga e desliga)
- [ ] GPS: passeio sincronizado ao chegar (PC, servidor próprio ou Strava)
- [ ] Pasta `apps/` no cartão, lida pelo menu
- [ ] Temas de cores e teclas Fn do CardKB
- [ ] Caixa impressa em 3D
- [ ] Bluetooth (BLE)

Mais ideias em [10. O que mais dá para implementar](docs/mirim_tutorial_3ed.md#10-o-que-mais-dá-para-implementar).

## 💚 Apoie o Projeto

Se o Mirim foi útil para você e quiser ajudar no desenvolvimento (peças, placas e novas edições do tutorial), qualquer contribuição via **Pix** é muito bem-vinda.

<div align="center">

<img src="images/pix_qrcode.png" alt="QR Code Pix para apoiar o projeto" width="220"/>

**Chave Pix (aleatória)**

`2cd33554-0433-46ab-9498-ff43917ec5b2`

<sub>Escaneie o QR Code no app do seu banco ou copie a chave acima. O valor fica a seu critério.</sub>

<details>
<summary>Pix Copia e Cola</summary>

```
00020126580014br.gov.bcb.pix01362cd33554-0433-46ab-9498-ff43917ec5b25204000053039865802BR5914WILLIAN CALDAS6006BRASIL62070503***6304660F
```

</details>

</div>

## 🙏 Créditos

- [Microdot](https://github.com/miguelgrinberg/microdot), de Miguel Grinberg (licença MIT), incluído em [system/mycrodot.py](system/mycrodot.py)
- Porte do algoritmo do [amiitool](https://github.com/socram8888/amiitool) para MicroPython em [system/amiitool.py](system/amiitool.py)
- Previsão do tempo e geocodificação: [Open-Meteo](https://open-meteo.com/)
- [MicroPython](https://micropython.org/) e [Seeed Studio XIAO ESP32-S3](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/)

## 👤 Autor

<div align="center">

**Willian Lira**

[![GitHub](https://img.shields.io/badge/GitHub-williancaldas-181717.svg?logo=github)](https://github.com/williancaldas)

<img src="images/logo_mirim.svg" alt="Mirim" width="64"/>

</div>
