# Tarefas em segundo plano no Mirim: o que deu errado e o que aprendemos

Este documento registra dois problemas encontrados em dezembro de 2026 ao colocar o Mirim para fazer coisas "em segundo plano":

1. o **acerto de hora pelo NTP no boot**, que disputava o Wi-Fi com o app Web e o Tempo (corrigido);
2. o **Estudo com Web**, que tentava manter a página dos exercícios no ar enquanto o aluno digitava no Mirim (não funcionou e foi desfeito).

Os dois têm a mesma raiz: o Mirim tem **um único fluxo de execução** para o código Python, e o rádio Wi-Fi, o display e o cartão SD não aceitam bem dois "donos" ao mesmo tempo.

---

## 1. Como o Mirim executa as coisas

| Peça | Onde roda | Observação |
| --- | --- | --- |
| Seu código Python (menus, editor, apps) | Um núcleo do ESP32-S3 | O MicroPython usa **um núcleo só** para o Python. O outro cuida do Wi-Fi. |
| `machine.Timer` (teclado, alarme, NTP) | Callback chamado "por cima" do programa | Pode interromper o programa em qualquer ponto. Por isso **nunca** acessa o SD, o display ou a flash. |
| `asyncio` (servidor web do app Web) | Mesmo fluxo do Python | É cooperativo: uma tarefa só roda quando outra devolve o controle com `await`. |
| Rádio Wi-Fi | Firmware do ESP32 | Uma interface de estação (`STA_IF`) e uma de ponto de acesso (`AP_IF`). Um `connect()` de cada vez. |

Os timers em uso:

| Timer | Dono | Período | O que faz |
| --- | --- | --- | --- |
| `Timer(0)` | `term.py` | 30 ms | Lê o teclado CardKB (I²C) |
| `Timer(1)` | `relogio.py` | 1 s, só no boot | Espera o Wi-Fi conectar e acerta a hora pelo NTP |
| `Timer(2)` | `tarefas.py` | 20 s | Confere os alarmes das tarefas (só dados em memória) |

---

## 2. Problema 1: o NTP do boot disputando o Wi-Fi

### Sintoma

- No app **Web**, a opção **Conectar na rede** mostrava "Conectando em ..." e, depois de uns 15 s, "Nao conectou; criando rede propria".
- O **Modo offline**, em que o Mirim cria a própria rede `Mirim`, funcionava normalmente.
- Antes, o mesmo código conectava sem problema. A falha começou a aparecer depois de reinícios seguidos da placa.
- Mesmo com o Mirim ao lado do roteador, a falha continuava. Sinal fraco estava descartado.

### Causa provável

O recurso de relógio (`relogio.py`) faz o seguinte a cada boot, quando não há o RTC PCF8563 ou a hora dele não é confiável:

1. Liga a interface de estação e chama `sta.connect()` com os dados do `wifi.json`.
2. Arma o `Timer(1)`, que a cada segundo confere se conectou. Quando conecta, acerta a hora pelo NTP. Depois de 20 s sem conexão, desiste e desliga a interface.

Se o app Web (ou o Tempo) fosse aberto nesse intervalo, ele pedia **outro** `sta.connect()` com o rádio ainda ocupado pela conexão do boot. O timer também podia desligar a interface no meio da conexão do app. Nenhum dos dois apps sabia da existência do outro.

> **O que não foi provado.** Num dos testes, esperamos 30 s depois de ligar, quando o NTP já devia ter terminado, e a conexão ainda falhou. A correção abaixo juntou três medidas ao mesmo tempo, e a placa também foi reiniciada no envio. Por isso não dá para afirmar qual delas resolveu. A disputa pelo rádio é a causa mais provável, mas instabilidade do roteador também pode ter contribuído (o Mirim chegou a trocar de IP, de `.9` para `.4`).

### Correção (commit `6f8f699`)

| Arquivo | Mudança |
| --- | --- |
| `relogio.py` | `cancelar_ntp()` para o `Timer(1)` sem mexer no rádio. `conectar_sta(sta, ssid, senha)` cancela o NTP, chama `connect()` e, se o rádio estiver ocupado (`OSError`), desconecta e tenta de novo. Devolve `''` ou o texto do erro. |
| `web.py` | `conectar()` usa `relogio.conectar_sta()`. A espera pela conexão subiu de 15 para 20 s. Quando não conecta, `diagnostico_wifi()` mostra o motivo na tela. |
| `tempo.py` | `conectar()` também usa `relogio.conectar_sta()`. |

### Diagnóstico na tela

Quando a conexão falha, o log do app Web mostra duas linhas antes de "Nao conectou":

| Linha | Significado | O que fazer |
| --- | --- | --- |
| `Motivo: senha errada` | O roteador recusou a senha | Corrigir em **Web → Editar rede Wi-Fi** |
| `Motivo: rede nao encontrada` | O ESP32 não achou o SSID | Conferir o nome, se a rede é 2,4 GHz e o canal (1 a 11 é o mais seguro) |
| `Motivo: roteador recusou` | Associação negada | Filtro de MAC, limite de clientes ou rede só 5 GHz |
| `Motivo: sem resposta (senha?)` | O handshake não terminou | Senha errada ou sinal ruim |
| `Rede vista: canal X, sinal Y dBm` | A rede apareceu no scan | Abaixo de −80 dBm o sinal está fraco |
| `Rede "..." nao aparece no scan` | O rádio não enxerga a rede | Rede de 5 GHz, SSID oculto ou canal 12/13/14 |

### Regras que ficaram

- **Um dono para o rádio de cada vez.** Todo código que conecta na rede de casa deve usar `relogio.conectar_sta()`, e não chamar `sta.connect()` direto.
- **Quem liga o rádio desliga o que ligou.** O `_parar_ntp()` só desliga a estação se nenhum app que usa a rede (`web`, `tempo`) estiver carregado.
- **Ponto ainda em aberto:** o `_tick()` do `relogio.py` chama o NTP, que usa um socket, e grava o PCF8563 (I²C) **dentro do callback do timer**. Até agora isso não deu problema, mas vai contra o espírito da regra "callback de timer só mexe em memória". Se aparecer travamento no boot com Wi-Fi, o primeiro passo é trocar o callback por `micropython.schedule()` ou mover o NTP para o programa principal.

---

## 3. Problema 2: o Estudo com Web (desfeito)

### O que se queria

Ler o enunciado no celular **enquanto** o aluno digita a solução no editor do Mirim, com a página se atualizando sozinha: resposta salva, resultado do último teste e "editando no Mirim...".

### Por que não funciona "de graça"

- O servidor web (Microdot) é **assíncrono**: só atende o navegador quando o programa devolve o controle ao `asyncio`.
- O editor, os menus e todo o app Estudo são **síncronos**: ficam parados dentro de `ui.getkey()` esperando a próxima tecla.
- Enquanto o editor espera, ninguém roda o `asyncio`, e o servidor fica mudo.

### O que foi tentado

Revezamento sem threads:

1. Um gancho `ui.ocioso` dentro de `ui.getkey()`. Enquanto não chega tecla, o gancho é chamado repetidamente.
2. O gancho roda `asyncio.run(...)` por 30 ms. O servidor, criado com `asyncio.create_task(app.start_server(...))`, ficava na fila global do `asyncio` e devia avançar a cada fatia.
3. Um servidor Microdot separado (`estudo_web.py`), só de leitura, com as páginas do Estudo.
4. O gancho só era armado com **Estudo → Ligar a web** e sempre desarmado ao sair do app.

Threads (`_thread`) foram descartadas logo de início: o display e o cartão SD dividem o mesmo barramento SPI, e duas threads usando esse barramento podem corromper o cartão ou travar a placa.

### Erros encontrados

| # | Erro | Situação |
| --- | --- | --- |
| 1 | `asyncio.run(asyncio.sleep_ms(30))` falhava logo na primeira chamada. No MicroPython, `sleep_ms()` não devolve uma corrotina, e o `run()` só aceita corrotinas ("coroutine expected"). No CPython do PC funciona, por isso os testes no PC não pegaram. | Corrigido: a espera passou a ficar dentro de uma função `async`. |
| 2 | Com a web ligada, a tela mostrava o endereço, mas **ninguém** conseguia abrir a página: nem o PC na rede de casa, nem o celular conectado direto na rede `Mirim`. Na rede de casa, o Mirim parou de responder até ao ping e ao ARP. | Não resolvido. |

O servidor chegou a abrir a porta, porque o `ligar()` conferia isso antes de mostrar o endereço. O erro 2 aconteceu também no modo offline, que não passa pela disputa do Problema 1. Por isso ele não é explicado só pela instabilidade do Wi-Fi.

### Decisão

O recurso foi **desfeito** antes de qualquer commit. O código de `ui.py`, `estudo.py`, `web.py` e `shell.py` voltou à versão do commit `6eafdab`, e o `estudo_web.py` foi apagado do repositório e da placa. O app Estudo continua funcionando no modo sequencial: o aluno lê o exercício na página **Estudo** do app Web (a página continua aberta no celular mesmo depois que o servidor desliga) e depois digita no Mirim.

### Se alguém for tentar de novo

1. **Medir antes de corrigir.** Mostrar na tela do Estudo quantas fatias o gancho rodou, quantas requisições o servidor atendeu, o `sta.isconnected()` e o último erro capturado pelo `set_exception_handler`. Sem esses números, cada tentativa é um palpite.
2. **Testar o `asyncio` do MicroPython isoladamente**, no REPL pelo USB: criar uma tarefa que só conta, chamar `asyncio.run()` várias vezes com uma corrotina curta e ver se a tarefa continua avançando entre as chamadas.
3. **Alternativas** a avaliar:
   - transformar o laço de teclas do editor numa tarefa `async`, com `await asyncio.sleep_ms()` entre as teclas, para o servidor e o editor rodarem no mesmo `asyncio.run()` contínuo, como o app Web já faz com `_teclado()`;
   - mostrar o enunciado completo na própria tela do Mirim, com rolagem, e deixar a web só para consulta, que é o que existe hoje.

---

## 4. Lições gerais

- **O PC não substitui a placa** para `asyncio`, timers, Wi-Fi e SPI. O CPython se comporta diferente em pontos importantes, como o `sleep_ms` e a execução de páginas síncronas em threads dentro do Microdot.
- **Uma coisa de cada vez em cada recurso compartilhado:** o rádio Wi-Fi, o barramento SPI (display e SD) e o barramento I²C (CardKB, PN532 e PCF8563, este com o `I2C_LOCK`).
- **Callbacks de timer só mexem em memória.** O Problema 1 mostrou que até ligar o rádio a partir do boot, "em paralelo" ao resto, precisa de coordenação explícita.
- **Toda falha de rede deve dizer o motivo na tela.** O `diagnostico_wifi()` nasceu porque "Nao conectou" sozinho não deixava separar senha, sinal, canal e conflito.

---

## 5. Ferramentas usadas no diagnóstico

- **Pelo PC, para saber se o Mirim está na rede:** `ping 192.168.1.X` e `arp -an` (o endereço físico do Mirim aparece ou fica `incomplete`). Para testar o servidor: `curl http://IP/api/info`.
- **Atualizar a placa quando ela só funciona no modo offline:** deixar no PC um script que espera `http://192.168.4.1/api/info` responder e então envia os arquivos pela `/api/upload`. O Mac entra na rede `Mirim` por cerca de 1 minuto e volta. O script [`descktop/atualizar_mirim.py`](../descktop/atualizar_mirim.py) faz o envio normal, com o PC e o Mirim na mesma rede.
- **macOS:** se o Python não conseguir falar com o Mirim ("No route to host") enquanto `ping` e `curl` conseguem, falta a permissão de **Rede Local** para o terminal ou o Python (Ajustes do Sistema → Privacidade e Segurança → Rede Local).
