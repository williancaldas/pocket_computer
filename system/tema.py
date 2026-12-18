# tema.py — design system do Mirim: a unica fonte das cores de todas as telas (guia em docs/design-system.md)
#
#     import tema
#     ui.lcd().text(6, 40, 'ola', tema.VERDE, tema.FUNDO)       # direto no display: cor normal
#     VERDE = tema.tela(tema.VERDE)                             # num Canvas/FrameBuffer: bytes trocados
#
# Nao importa nada: o term.py depende dele para ligar a tela. Se faltar na placa, o Mirim nao abre.


def c565(r, g, b):
    """RGB (0-255) -> RGB565, como o display recebe no ui.text e no fill_rect."""
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


def tela(cor):
    """Converte uma cor do tema para o Canvas (o framebuf guarda os dois bytes trocados)."""
    return ((cor & 0xFF) << 8) | (cor >> 8)


# fundos
FUNDO = c565(11, 16, 19)             # fundo de todas as telas
PAINEL = c565(8, 12, 16)             # dentro dos quadros (mapa, lista, campo de texto)
GRADE = c565(28, 44, 46)             # pontinhos do quadro e trilho das barras
SEL = c565(16, 44, 36)               # item escolhido
LINHA = c565(40, 58, 62)             # linhas finas e contornos
# textos
BRANCO = c565(219, 239, 234)         # titulo do item e numero principal
TXT = c565(196, 214, 212)            # texto comum
DIM = c565(112, 138, 140)            # rotulo, rodape e detalhe
CINZA = c565(90, 122, 126)           # numero ou barra em segundo plano
# destaques
VERDE = c565(80, 242, 173)           # a cor do Mirim: escolhido, ativo, certo
VERDE_ESC = c565(28, 104, 78)        # verde em segundo plano: contorno ativo, rastro
LARANJA = c565(242, 186, 104)        # atencao, espera
AMARELO = c565(250, 224, 80)         # dado em destaque
VERMELHO = c565(240, 100, 84)        # erro, atraso, perigo
AZUL = c565(90, 176, 224)            # informacao, segunda serie de um grafico
ROXO = c565(176, 130, 226)           # terceira serie
