"""Gera todos os arquivos visuais a partir de assets/origem/simbolo.jpg.

Só é necessário rodar de novo quando o símbolo, o nome ou as cores mudarem.
Requer Pillow (`py -3 -m pip install pillow`); o Ikhnaie em si não precisa dele.

    py -3 tools/gerar_assets.py
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

RAIZ = Path(__file__).resolve().parent.parent
ASSETS = RAIZ / "assets"
FUNDO = (12, 12, 12)       # mesmo fundo que o console define via OSC 11
MARFIM = (242, 238, 228)
PRETO = (20, 20, 20)
LIMIAR = 128
DOURADO = (190, 166, 120)
CINZA = (138, 132, 122)
ESCALA_CABECALHO = 0.95  # parte da altura ocupada pela logo; o resto é respiro embaixo
FONTE = "C:/Windows/Fonts/candaral.ttf"  # Candara Light
NOME, SUBTITULO = "IKHNAIE", "RESOLUÇÃO DE PROBLEMAS"

Ponto = tuple[float, float]


# --- vetorização -----------------------------------------------------------

def contornos(img: Image.Image) -> list[list[Ponto]]:
    """Marching squares com interpolação: contornos com precisão subpixel."""
    img = img.convert("L").filter(ImageFilter.GaussianBlur(0.8))
    w, h = img.size
    px = img.load()
    segs: dict[tuple, tuple] = {}
    pos: dict[tuple, Ponto] = {}

    def corte(x0, y0, x1, y1):
        chave = (x0, y0, x1, y1)
        if chave not in pos:
            a, b = px[x0, y0], px[x1, y1]
            t = (LIMIAR - a) / (b - a)
            pos[chave] = (x0 + t * (x1 - x0), y0 + t * (y1 - y0))
        return chave

    for y in range(h - 1):
        for x in range(w - 1):
            c = ((px[x, y] < LIMIAR) | (px[x + 1, y] < LIMIAR) << 1
                 | (px[x + 1, y + 1] < LIMIAR) << 2 | (px[x, y + 1] < LIMIAR) << 3)
            if c in (0, 15):
                continue
            topo = lambda: corte(x, y, x + 1, y)
            dir_ = lambda: corte(x + 1, y, x + 1, y + 1)
            base = lambda: corte(x, y + 1, x + 1, y + 1)
            esq = lambda: corte(x, y, x, y + 1)
            # Orientação constante (tinta à direita), para encadear por dicionário.
            for de, para in {
                1: [(esq, topo)], 2: [(topo, dir_)], 3: [(esq, dir_)], 4: [(dir_, base)],
                5: [(esq, topo), (dir_, base)], 6: [(topo, base)], 7: [(esq, base)],
                8: [(base, esq)], 9: [(base, topo)], 10: [(topo, dir_), (base, esq)],
                11: [(base, dir_)], 12: [(dir_, esq)], 13: [(dir_, topo)], 14: [(topo, esq)],
            }[c]:
                segs[de()] = para()

    saida = []
    while segs:
        inicio, atual = segs.popitem()
        laco = [inicio]
        while atual != inicio:
            laco.append(atual)
            atual = segs.pop(atual)
        pts = [pos[k] for k in laco]
        if abs(area(pts)) > 12:  # descarta ruído de JPEG
            saida.append(simplificar(suavizar(pts), 0.06))
    return saida


def area(p: list[Ponto]) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1])) / 2


def suavizar(p: list[Ponto]) -> list[Ponto]:
    n = len(p)
    pesos = (1, 4, 6, 4, 1)
    return [tuple(sum(k * p[(i + j - 2) % n][e] for j, k in enumerate(pesos)) / 16
                  for e in (0, 1)) for i in range(n)]


def simplificar(p: list[Ponto], tol: float) -> list[Ponto]:
    """Douglas-Peucker iterativo em um contorno fechado."""
    meio = len(p) // 2
    q = p + [p[0]]
    manter = {0, meio, len(p)}
    pilha = [(0, meio), (meio, len(p))]
    while pilha:
        i, j = pilha.pop()
        (ax, ay), (bx, by) = q[i], q[j]
        comp = math.hypot(bx - ax, by - ay) or 1e-9
        pior, k = 0.0, i
        for m in range(i + 1, j):
            d = abs((bx - ax) * (ay - q[m][1]) - (ax - q[m][0]) * (by - ay)) / comp
            if d > pior:
                pior, k = d, m
        if pior > tol:
            manter.add(k)
            pilha += [(i, k), (k, j)]
    return [q[i] for i in sorted(manter)[:-1]]


# --- desenho ---------------------------------------------------------------

def mascara(formas: list[list[Ponto]], altura: int, ss: int = 8) -> Image.Image:
    """Símbolo recortado na altura pedida, com antialias por superamostragem."""
    xs = [x for f in formas for x, _ in f]
    ys = [y for f in formas for _, y in f]
    x0, y0 = min(xs), min(ys)
    esc = altura * ss / (max(ys) - y0)
    larg = math.ceil((max(xs) - x0) * esc / ss)
    total = Image.new("1", (larg * ss, altura * ss))
    for f in formas:  # XOR = regra par-ímpar: furos continuam furos
        camada = Image.new("1", total.size)
        ImageDraw.Draw(camada).polygon([((x - x0) * esc, (y - y0) * esc) for x, y in f], fill=1)
        total = ImageChops.logical_xor(total, camada)
    return total.convert("L").resize((larg, altura), Image.Resampling.BOX)


def colorir(m: Image.Image, cor: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGBA", m.size, cor + (0,))
    img.putalpha(m)
    return img


def quadrado(formas, lado: int, cor) -> Image.Image:
    m = mascara(formas, lado)
    if m.width > lado:
        m = mascara(formas, int(lado * lado / m.width))
    tela = Image.new("RGBA", (lado, lado), cor + (0,))
    tela.paste(colorir(m, cor), ((lado - m.width) // 2, (lado - m.height) // 2))
    return tela


def largura_texto(fonte, texto: str, espaco: float) -> float:
    return sum(map(fonte.getlength, texto)) + fonte.size * espaco * (len(texto) - 1)


def escrever(d, x: float, y: float, texto: str, fonte, espaco: float, cor) -> None:
    for letra in texto:
        d.text((x, y), letra, font=fonte, fill=cor, anchor="ls")
        x += fonte.getlength(letra) + fonte.size * espaco


def cabecalho(formas, linhas: int) -> Image.Image:
    """Estátua, nome, traço e subtítulo. No Sixel, cada célula vale 10x20 px."""
    h, ss = round(linhas * 20 * ESCALA_CABECALHO), 4
    H = h * ss
    estatua = mascara(formas, h)
    titulo = ImageFont.truetype(FONTE, round(H * 0.38))
    sub = ImageFont.truetype(FONTE, round(H * 0.08))
    com_sub = linhas >= 9  # menor que isso o subtítulo ficaria ilegível
    x = estatua.width * ss + H * 0.17
    total = x + largura_texto(titulo, NOME, 0.16) + H * 0.02
    w = math.ceil(total / ss / 10) * 10  # colunas inteiras
    tela = Image.new("RGB", (w * ss, H), FUNDO)
    d = ImageDraw.Draw(tela)
    base = H * (0.58 if com_sub else 0.645)
    escrever(d, x, base, NOME, titulo, 0.16, MARFIM)
    if com_sub:
        y = base + H * 0.105
        d.rectangle([x + H * 0.02, y, x + H * 0.25, y + max(H * 0.009, ss)], fill=DOURADO)
        escrever(d, x + H * 0.02, base + H * 0.25, SUBTITULO, sub, 0.2, CINZA)
    tela = tela.resize((w, h), Image.Resampling.LANCZOS)
    tela.paste(Image.new("RGB", estatua.size, MARFIM), mask=estatua)
    inteira = Image.new("RGB", (w, linhas * 20), FUNDO)
    inteira.paste(tela)
    return inteira


def sixel(img: Image.Image) -> str:
    """Codifica em Sixel; os pixels da cor de fundo ficam transparentes."""
    w, h = img.size
    paleta = img.quantize(128, dither=Image.Dither.NONE)
    cores = paleta.getpalette()
    dados = paleta.tobytes()
    total = max(dados) + 1
    fundo = min(range(total), key=lambda n: sum(abs(a - b) for a, b in
                                                zip(cores[n * 3:n * 3 + 3], FUNDO)))
    partes = [f'\x1bP0;1;0q"1;1;{w};{h}']
    for n in range(total):
        rgb = (round(v * 100 / 255) for v in cores[n * 3:n * 3 + 3])
        partes.append(f"#{n};2;" + ";".join(map(str, rgb)))
    for y0 in range(0, h, 6):
        bits: dict[int, bytearray] = {}
        for dy in range(min(6, h - y0)):
            for x, n in enumerate(dados[(y0 + dy) * w:(y0 + dy + 1) * w]):
                if n != fundo:
                    bits.setdefault(n, bytearray(w))[x] |= 1 << dy
        faixas = []
        for n, faixa in bits.items():
            out, i, fim = [f"#{n}"], 0, len(faixa.rstrip(b"\0"))
            while i < fim:
                j = i
                while j < fim and faixa[j] == faixa[i]:
                    j += 1
                ch = chr(63 + faixa[i])
                out.append(f"!{j - i}{ch}" if j - i > 3 else ch * (j - i))
                i = j
            faixas.append("".join(out))
        partes.append("$".join(faixas) + "-")
    partes.append("\x1b\\")
    return "".join(partes)


def main() -> None:
    origem = Image.open(ASSETS / "origem" / "simbolo.jpg")
    formas = contornos(origem)
    print(f"{len(formas)} contornos, {sum(map(len, formas))} pontos")

    xs = [x for f in formas for x, _ in f]
    ys = [y for f in formas for _, y in f]
    caminho = "".join("M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in f) + "Z" for f in formas)
    for nome, cor in (("ikhnaie", PRETO), ("ikhnaie-claro", MARFIM)):  # o README usa os dois
        (ASSETS / f"{nome}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{min(xs):.2f} {min(ys):.2f} '
            f'{max(xs) - min(xs):.2f} {max(ys) - min(ys):.2f}">'
            f'<path fill="#{bytes(cor).hex()}" fill-rule="evenodd" d="{caminho}"/></svg>\n',
            encoding="utf-8")

    lados = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    for nome, cor in (("claro", MARFIM), ("escuro", PRETO)):
        imgs = [quadrado(formas, n, cor) for n in lados]
        imgs[-1].save(ASSETS / f"ikhnaie-{nome}.ico", sizes=[(n, n) for n in lados],
                      append_images=imgs[:-1])
    for pct in (100, 125, 150, 175, 200, 250, 300):  # popup nítido em qualquer escala
        quadrado(formas, round(32 * pct / 100), MARFIM).save(ASSETS / f"popup-{pct}.png")

    # A central de notificações pode ser clara ou escura: o ícone leva o próprio fundo
    icone = Image.new("RGB", (256, 256), FUNDO)
    simbolo = quadrado(formas, 200, MARFIM)
    icone.paste(simbolo, (28, 28), simbolo)
    icone.save(ASSETS / "notificacao.png")

    # Ícone do atalho: com fundo próprio, aparece em áreas de trabalho claras e escuras
    imgs = []
    for n in lados:
        forma = Image.new("L", (n * 8, n * 8))
        ImageDraw.Draw(forma).rounded_rectangle([0, 0, n * 8 - 1, n * 8 - 1], n * 8 * 0.2, fill=255)
        tela = colorir(forma.resize((n, n), Image.Resampling.BOX), FUNDO)
        margem = round(n * 0.08)
        tela.alpha_composite(quadrado(formas, n - 2 * margem, MARFIM), (margem, margem))
        imgs.append(tela)
    imgs[-1].save(ASSETS / "ikhnaie.ico", sizes=[(n, n) for n in lados], append_images=imgs[:-1])

    for velho in ASSETS.glob("cabecalho-*.six"):
        velho.unlink()
    for linhas in (15, 11, 6):
        img = cabecalho(formas, linhas)
        # O console lê as dimensões, em células, do próprio nome do arquivo
        (ASSETS / f"cabecalho-{img.width // 10}x{linhas}.six").write_text(sixel(img),
                                                                          encoding="ascii")
        if linhas == 15:
            img.save(ASSETS / "cabecalho.png")


if __name__ == "__main__":
    main()
