# Design system do Mirim

Como são as telas do Mirim e como fazer uma tela nova no mesmo estilo: fundo quase preto, linhas finas, rótulos em cinza e **um verde só para o que está ativo**.

![Telas do Mirim no novo estilo](../images/design-system.png)

*Telas geradas no PC. No Mirim a letra é a fonte 8×8 do MicroPython.*

## Cores

Todas as cores ficam em [`system/tema.py`](../system/tema.py). Mudar uma cor ali muda o sistema inteiro, menos o app Tempo.

| Nome | RGB | Para que serve |
|---|---|---|
| `FUNDO` | 11, 16, 19 | fundo de todas as telas |
| `PAINEL` | 8, 12, 16 | dentro dos quadros: mapa, gráfico, campo de texto |
| `GRADE` | 28, 44, 46 | pontinhos dos quadros e trilho das barras |
| `SEL` | 16, 44, 36 | fundo do item escolhido |
| `LINHA` | 40, 58, 62 | linhas finas e contornos |
| `BRANCO` | 219, 239, 234 | título da tela, título do item, número principal |
| `TXT` | 196, 214, 212 | texto comum |
| `DIM` | 112, 138, 140 | rótulo, rodapé e detalhe |
| `CINZA` | 90, 122, 126 | número ou barra em segundo plano |
| `VERDE` | 80, 242, 173 | escolhido, ativo, certo |
| `VERDE_ESC` | 28, 104, 78 | contorno ativo e rastro |
| `LARANJA` | 242, 186, 104 | atenção e espera |
| `AMARELO` | 250, 224, 80 | dado em destaque |
| `VERMELHO` | 240, 100, 84 | erro, atraso, perigo |
| `AZUL` | 90, 176, 224 | informação, segunda série de um gráfico |
| `ROXO` | 176, 130, 226 | terceira série |

O display e o `Canvas` guardam os bytes da cor em ordens diferentes:

```python
import tema, ui
ui.lcd().text(6, 40, 'direto no display', tema.VERDE, tema.FUNDO)

VERDE = tema.tela(tema.VERDE)        # para desenhar num Canvas
c.text('no Canvas', 6, 40, VERDE)
```

Cor errada (verde que vira roxo, por exemplo) quase sempre é um `tema.tela()` faltando ou sobrando.

## A tela (320 × 240)

| Faixa | y | O que tem |
|---|---|---|
| Topo | 4 a 14 | `MIRIM / ` em `DIM`, título em maiúsculas em `BRANCO`, estado à direita (bateria, página, contagem) e uma linha fina |
| Conteúdo | 17 a 223 | 38 letras de largura, margem de 6 px |
| Rodapé | 224 a 237 | linha fina, teclas da tela em `DIM` e a posição na lista (`3/12`) à direita |

## Componentes

**`ui.py`**: desenha direto no display. Para menus, avisos e formulários.

| Função | O que faz |
|---|---|
| `ui.screen(titulo, rodape, right)` | limpa e desenha topo e rodapé; sem `right`, mostra a bateria |
| `ui.menu(titulo, itens, ...)` | lista com barra de rolagem; `spacing=2` afasta os itens |
| `ui.icon_menu(titulo, itens, ...)` | grade de ícones |
| `ui.message(titulo, linhas)` | aviso num quadro, primeira linha em destaque; título `Erro` fica vermelho |
| `ui.confirm(titulo, pergunta)` | pergunta com Enter e Esc |
| `ui.prompt(titulo, rotulo, inicial)` | campo de texto |
| `ui.linha(y, texto, cor)` | uma linha de texto, apagando a anterior |
| `ui.quadro`, `ui.contorno`, `ui.barra` | quadro, retângulo vazado e barra de progresso |

**`telas.py`**: listas de duas linhas, tabelas e textos coloridos (GPS e Ônibus): `escolher`, `aviso`, `erro`, `tabela`.

**`painel.py`**: tela inteira num `Canvas`, para painéis com números e gráficos: `moldura`, `quadro`, `digitos`, `barra`, `lista`, `aviso`. Solte a memória com `painel.soltar()` ao sair.

**`espera.py`**: a tela de espera, com losangos que andam enquanto o Mirim conecta, busca, baixa ou calcula.

```python
import espera
e = espera.abrir('Meu app', 'Ligando o Wi-Fi', 'Esc cancela')   # título, o que está fazendo, rodapé
e('baixando a lista', 0.5)                                      # novo passo; 0.5 = 50% na barra
e.feito('lista falhou', False)                                  # resultado na lista: + certo, ! errado
ui.message('Pronto', ['Lista baixada'])                         # a próxima tela encerra a espera
```

- `abrir` com uma espera já na tela continua nela: cada função pode abrir a sua sem piscar.
- `atraso=250` só mostra a espera se ela passar de 250 ms.
- `espera.mini()` põe três losangos no canto, sem trocar de tela; encerre com `.fim()`.

## No app Web

As páginas usam as mesmas cores: o `web.py` converte o `tema.py` para `#rrggbb`, então mudar uma cor lá muda a placa e o navegador.

- **CSS e SVG:** `var(--verde)`, `var(--painel)`, `var(--linha)`... (os nomes do `tema.py` em minúsculas).
- **JavaScript (canvas):** `COR.verde`, `COR.painel`...
- **Página:** `web.pagina(titulo, corpo, '/rota', script)` já traz o topo `MIRIM / TÍTULO`, a bateria, o menu e o rodapé.
- **Classes:** `card` (quadro), `grid` e `tile` (cartões), `msg` e `msg e` (aviso e erro), `k` (detalhe), `ok` (verde), `bar` (barra), `row` (linha de botões); botões `p` (principal), `d` (apagar) e `s` (pequeno).
- **Espera:** no JavaScript, `el.innerHTML = ESP + 'buscando'` mostra os losangos andando.
- **Cartão no início:** `web.TILES_EXTRA.append(('/rota', 'gps', 'Nome', 'legenda'))`; o segundo item é um ícone do `icons.py`.

## Regras

1. Verde é para uma coisa por vez: o item escolhido, o valor atual ou o estado ativo.
2. Rótulo em maiúsculas e `DIM`; o valor logo abaixo ou à direita, mais claro.
3. No máximo três números grandes por tela. O principal em `VERDE`, os outros em `BRANCO` e `CINZA`.
4. Laranja pede atenção e vermelho é problema; a cor vem sempre com um texto que diz o que é.
5. Linhas de texto a cada 11 ou 12 px. Oito só em tela técnica, como o editor e o diagnóstico de tag.
6. O rodapé diz as teclas que funcionam naquela tela, em até 38 letras, sem acento.
7. Nada de tela parada: o que demora mais de meio segundo usa o `espera.py`.
8. Não escreva cor em número no app: use o `tema.py`.

## Exceções

- **Abertura e tela inicial**: mantêm o desenho original, com o friso amazônico. Só as cores são as do tema.
- **Tempo**: mantém o desenho e as cores próprias. Só os formulários (cidade, fuso) e os avisos usam os componentes comuns.

## Tela nova, exemplo

```python
import ui, painel as P

def run():
    P.moldura('MEU APP', 'ATIVO', rodape='Esc volta')
    P.quadro(8, 28, 194, 132)
    P.texto('PASSOS', 8, 170, P.DIM)
    P.digitos('042', 8, 182, P.VERDE)
    P.texto('META', 212, 28, P.DIM)
    P.barra(212, 42, 100, 0.42, P.VERDE)
    P.mostra()
    while ui.getkey() != 'esc':
        pass
    P.soltar()
```
