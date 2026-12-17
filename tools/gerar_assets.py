"""Gera todos os arquivos visuais a partir de assets/origem/simbolo.jpg.

Só é necessário rodar de novo quando o símbolo, o nome ou as cores mudarem.
Requer Pillow (`py -3 -m pip install pillow`); o Ikhnaie em si não precisa dele.

    py -3 tools/gerar_assets.py
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

RAIZ = Path(__file__).resolve().parent.parent
ASSETS = RAIZ / "assets"
BRANCO, AZUL = (255, 255, 255), (0x01, 0x15, 0x86)
LIMIAR = 128
LADOS = (16, 20, 24, 32, 40, 48, 64, 128, 256)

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


def placa(formas, n: int, cor, fundo, borda) -> Image.Image:
    """Ícone do programa: o símbolo sobre um quadrado arredondado."""
    ss = 8
    tela = Image.new("RGBA", (n, n))
    for folga, tinta in ((0, borda), (max(1, n // 64), fundo)):
        forma = Image.new("L", (n * ss, n * ss))
        ImageDraw.Draw(forma).rounded_rectangle(
            [folga * ss, folga * ss, (n - folga) * ss - 1, (n - folga) * ss - 1],
            (n * 0.2 - folga) * ss, fill=255)
        tela.alpha_composite(colorir(forma.resize((n, n), Image.Resampling.BOX), tinta))
    margem = round(n * 0.1)
    tela.alpha_composite(quadrado(formas, n - 2 * margem, cor), (margem, margem))
    return tela


# A grega: cada gancho se encaixa no seguinte. Pontos em (coluna, linha) de uma grade em
# que o traço ocupa meia casa; o gancho se repete a cada 4 colunas.
GANCHO = ((1, 1), (0, 1), (0, 3), (3, 3), (3, 0), (6, 0), (6, 2), (5, 2))
GANCHOS_NO_ANEL = 25


def grega_em_faixa(cor: str, repeticoes: int) -> str:
    """Faixa reta. Com uma repetição serve de ladrilho."""
    partes = "".join("M" + "L".join(f"{(x + 4 * n) * 4 + 1} {y * 4 + 1}" for x, y in GANCHO)
                     for n in range(-2, repeticoes + 1))
    largura = 16 * repeticoes
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{largura}" height="14" '
            f'viewBox="0 0 {largura} 14"><path fill="none" stroke="{cor}" stroke-width="2" '
            f'stroke-linecap="square" d="{partes}"/></svg>\n')


def grega_em_anel(raio: float) -> str:
    """Traçado do anel com centro em 0,0. `raio` é o externo."""
    passo = 2 * math.pi / GANCHOS_NO_ANEL / 4
    # O lado da casa é o mesmo nos dois sentidos, medido no meio da faixa
    casa = raio * passo / (1 + 1.75 * passo)
    partes = []
    for n in range(GANCHOS_NO_ANEL):
        anterior = None
        for x, y in GANCHO:
            a, r = (x + 4 * n) * passo - math.pi / 2, raio - casa * (y + 0.25)
            px, py = r * math.cos(a), r * math.sin(a)
            if anterior is None:
                partes.append(f"M{px:.2f} {py:.2f}")
            elif anterior[1] == y:
                partes.append(f"A{r:.2f} {r:.2f} 0 0 {int(x > anterior[0])} {px:.2f} {py:.2f}")
            else:
                partes.append(f"L{px:.2f} {py:.2f}")
            anterior = x, y
    return (f'<path fill="none" stroke="COR" stroke-width="{casa / 2:.2f}" '
            f'stroke-linecap="square" d="{"".join(partes)}"/>')


def medalhao(formas, lado: int, cor, ss: int = 8) -> Image.Image:
    """O mesmo medalhão do SVG, em PNG: o Tk não abre SVG."""
    meio, passo = lado * ss / 2, 2 * math.pi / GANCHOS_NO_ANEL / 4
    casa = meio * passo / (1 + 1.75 * passo)
    anel = Image.new("L", (lado * ss, lado * ss))
    lapis = ImageDraw.Draw(anel)

    def ponto(x, y):  # coluna e linha da grade, como em grega_em_anel
        a, r = x * passo - math.pi / 2, meio - casa * (y + 0.25)
        return meio + r * math.cos(a), meio + r * math.sin(a)

    for n in range(GANCHOS_NO_ANEL):
        for (x0, y0), (x1, y1) in zip(GANCHO, GANCHO[1:]):
            # Meia espessura do traço é 1/4 de casa, para todos os lados
            e, d = min(x0, x1) + 4 * n - 0.25, max(x0, x1) + 4 * n + 0.25
            t, b = min(y0, y1) - 0.25, max(y0, y1) + 0.25
            curva = [e + (d - e) * i / 12 for i in range(13)]
            lapis.polygon([ponto(x, t) for x in curva] + [ponto(x, b) for x in curva[::-1]],
                          fill=255)
    tela = colorir(anel.resize((lado, lado), Image.Resampling.BOX), cor)
    busto = colorir(mascara(formas, round(lado * 0.59)), cor)
    tela.alpha_composite(busto, ((lado - busto.width) // 2, (lado - busto.height) // 2))
    return tela


def salvar_ico(nome: str, imgs: list[Image.Image]) -> None:
    imgs[-1].save(ASSETS / f"{nome}.ico", sizes=[i.size for i in imgs], append_images=imgs[:-1])


def main() -> None:
    origem = Image.open(ASSETS / "origem" / "simbolo.jpg")
    formas = contornos(origem)
    print(f"{len(formas)} contornos, {sum(map(len, formas))} pontos")

    xs = [x for f in formas for x, _ in f]
    ys = [y for f in formas for _, y in f]
    caminho = "".join("M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in f) + "Z" for f in formas)
    anel = grega_em_anel(500)
    for nome, cor in (("ikhnaie", AZUL), ("ikhnaie-claro", BRANCO)):  # o README usa os dois
        hexa = "#" + bytes(cor).hex()
        sufixo = nome.removeprefix("ikhnaie")
        (ASSETS / f"faixa{sufixo}.svg").write_text(grega_em_faixa(hexa, 50), encoding="utf-8")
        esc = 590 / (max(ys) - min(ys))
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        (ASSETS / f"medalhao{sufixo}.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-500 -500 1000 1000">'
            + anel.replace("COR", hexa) + f'<path fill="{hexa}" fill-rule="evenodd" '
            f'transform="scale({esc:.4f}) translate({-cx:.2f} {-cy:.2f})" d="{caminho}"/></svg>\n',
            encoding="utf-8")
        (ASSETS / f"{nome}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{min(xs):.2f} {min(ys):.2f} '
            f'{max(xs) - min(xs):.2f} {max(ys) - min(ys):.2f}">'
            f'<path fill="#{bytes(cor).hex()}" fill-rule="evenodd" d="{caminho}"/></svg>\n',
            encoding="utf-8")

    salvar_ico("app", [placa(formas, n, AZUL, BRANCO, (0xB9, 0xC0, 0xE0)) for n in LADOS])
    for nome, cor in (("azul", AZUL), ("branco", BRANCO)):  # barra de tarefas clara e escura
        salvar_ico(f"bandeja-{nome}", [quadrado(formas, n, cor) for n in LADOS])
    for tema, cor in (("claro", AZUL), ("escuro", BRANCO)):
        for pct in (100, 125, 150, 175, 200, 250, 300):  # popup nítido em qualquer escala
            quadrado(formas, round(32 * pct / 100), cor).save(ASSETS / f"popup-{tema}-{pct}.png")
            medalhao(formas, round(112 * pct / 100), cor).save(
                ASSETS / f"alerta-{tema}-{pct}.png")

    # A central de notificações pode ser clara ou escura: o ícone leva o próprio fundo
    icone = Image.new("RGB", (256, 256), BRANCO)
    simbolo = quadrado(formas, 200, AZUL)
    icone.paste(simbolo, (28, 28), simbolo)
    icone.save(ASSETS / "notificacao.png")


if __name__ == "__main__":
    main()
