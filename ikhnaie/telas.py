"""Telas do console: o que mostrar e o que cada escolha faz. Sem terminal e sem rede.

Cada tela devolve um título, linhas de texto e opções. O console desenha e navega.
"""
from __future__ import annotations

import textwrap
from dataclasses import dataclass, field

VERDE, AZUL, AMARELO, CINZA, CLARO, VERMELHO = "92", "96", "93", "90", "97", "91"

# Escolhidas pelo número, só ficam selecionadas
PEDEM_ENTER = ("pedir:atrelar", "pedir:resolver", "pedir:encerrar")


@dataclass(frozen=True)
class Opcao:
    texto: str
    acao: str  # "ir:<tela>", "pedir:<comando>", "voltar" ou "sair"
    alvo: str = ""
    detalhe: str = ""
    cor: str = CLARO


@dataclass
class Tela:
    titulo: str
    opcoes: list[Opcao]
    linhas: list[tuple[str, str]] = field(default_factory=list)  # (texto, cor)


def _quantos(n: int) -> str:
    return "nenhum card" if n == 0 else "1 card" if n == 1 else f"{n} cards"


def _dono(card: dict) -> str:
    return "você" if card["meu"] else card["responsavel"] or "sem responsável"


def menu(estado: dict) -> Tela:
    opcoes = []
    for i, b in enumerate(estado["boards"]):
        livres = sum(not c["meu"] for c in b["cards"])
        detalhe = f"{_quantos(len(b['cards']))} em {' e '.join(b['colunas'])}"
        if livres:
            detalhe += f" ({livres} para pegar)"
        opcoes.append(Opcao(b["nome"], "ir:board", str(i), detalhe, (VERDE, AZUL)[i % 2]))
    opcoes.append(Opcao("Opções", "ir:opcoes", "", "Pausar, testar popup, configuração, logs "
                        "e encerrar.", AMARELO))
    opcoes.append(Opcao("Sair", "sair", "", "Fecha esta janela. O Ikhnaie continua na bandeja."))
    return Tela("Qual board você quer acessar?", opcoes)


def opcoes(estado: dict) -> Tela:
    pausado = estado["pausado"]
    return Tela("Opções", [
        Opcao("Retomar monitoramento" if pausado else "Pausar monitoramento",
              "pedir:retomar" if pausado else "pedir:pausar", cor=VERDE),
        Opcao("Testar popup", "pedir:testar", cor=VERDE),
        Opcao("Abrir configuração (.env)", "pedir:config", cor=AMARELO),
        Opcao("Aplicar configuração", "pedir:recarregar", cor=AMARELO),
        Opcao("Abrir pasta de logs", "pedir:logs", cor=AZUL),
        Opcao("Encerrar o Ikhnaie", "pedir:encerrar", cor=VERMELHO),
        Opcao("Voltar", "voltar"),
    ])


def board(estado: dict, indice: int) -> Tela | None:
    if indice >= len(estado["boards"]):
        return None
    b = estado["boards"][indice]
    itens = []
    for coluna in b["colunas"]:  # na ordem das colunas do board
        for c in b["cards"]:
            if c["coluna"] == coluna:
                cor = VERDE if c["meu"] else CLARO
                texto = f"{c['chave']:<9} {coluna[:18]:<18} {_dono(c)[:16]:<16} {c['resumo']}"
                itens.append(Opcao(texto, "ir:card", c["id"], cor=cor))
    # Card que não pôde ser interpretado não tem coluna, mas não pode sumir
    itens += [Opcao(c["titulo"], "ir:card", c["id"]) for c in b["cards"]
              if c["coluna"] not in b["colunas"]]
    linhas = [] if itens else [("Nenhum card seu, sem responsável ou de quem você acompanha.",
                                CINZA)]
    return Tela(f"{b['nome']}: {_quantos(len(itens))}", [*itens, Opcao("Voltar", "voltar")],
                linhas)


def card(estado: dict, id_: str, largura: int, altura: int) -> Tela:
    c = next((c for b in estado["boards"] for c in b["cards"] if c["id"] == id_), None)
    if not c:
        return Tela("Este card saiu das colunas monitoradas", [Opcao("Voltar", "voltar")])
    opcoes = []
    if not c["meu"]:
        opcoes.append(Opcao("Atrelar a mim", "pedir:atrelar", id_, cor=VERDE))
    opcoes += [Opcao("Abrir no Jira", "pedir:abrir", id_, cor=AZUL),
               Opcao("Resolver com o Claude", "pedir:resolver", id_, cor=AMARELO),
               Opcao("Resolver com o Claude dando contexto", "pedir:resolver_contexto", id_,
                     cor=AMARELO),
               Opcao("Voltar", "voltar")]

    campos = [*c["campos"], ("Relator", c["autor"]), ("Criado em", c["quando"])]
    linhas = [(t, CLARO) for t in textwrap.wrap(
        "  ".join(f"{r}: {v}".replace(" ", "\xa0") for r, v in campos if v), largura)]
    linhas.append(("", CINZA))
    cabe = max(altura - len(linhas) - len(opcoes) - 1, 1)
    texto = [p for linha in c["texto"].splitlines()
             for p in (textwrap.wrap(linha, largura) or [""])] or ["(sem descrição)"]
    if len(texto) > cabe:
        texto = [*texto[:cabe - 1], "… continua no Jira"]
    linhas += [(t, CINZA) for t in texto]
    return Tela(c["titulo"], opcoes, linhas)
