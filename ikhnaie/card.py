"""O Card mostrado nos popups e a conversão de um card do Jira para ele."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

_CONTROLE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

# Blocos do formato de texto do Jira (ADF) que terminam em quebra de linha
_BLOCOS = {"paragraph", "heading", "codeBlock", "blockquote", "panel", "tableRow", "taskItem",
           "decisionItem", "rule", "mediaSingle", "mediaGroup", "blockCard", "expand"}


@dataclass(frozen=True)
class Comentario:
    id: str
    autor: str
    texto: str
    quando: datetime
    meu: bool


@dataclass
class Card:
    titulo: str
    texto: str = ""
    campos: list[tuple[str, str]] = field(default_factory=list)
    links: list[tuple[str, str]] = field(default_factory=list)
    autor: str = ""
    origem: str = ""
    quando: datetime = field(default_factory=datetime.now)
    permalink: str = ""
    # Preenchidos só nos cards do Jira
    id: str = ""
    chave: str = ""
    resumo: str = ""
    coluna: str = ""
    responsavel: str = ""
    meu: bool = False
    acoes: bool = False  # mostra os botões de ação e a contagem regressiva
    lembrete: bool = False
    concluido: bool = False
    acompanha: bool = False  # está em uma coluna em que se espera resposta
    comentario: Comentario | None = None  # o último, e só se `acompanha`
    visto: bool = False  # quem usa marcou que já viu o `comentario`
    resposta: bool = False  # este card é o aviso de uma resposta

    @property
    def respondido(self) -> bool:
        """Há uma resposta de outra pessoa que quem usa ainda não viu."""
        return self.comentario is not None and not self.comentario.meu and not self.visto


def cor_do_dono(card: Card) -> str:
    """Verde = seu, vermelho = de ninguém, amarelo = de outra pessoa monitorada."""
    return "verde" if card.meu else "amarelo" if card.responsavel else "vermelho"


def cor_da_prioridade(prioridade: str) -> str:
    n = re.match(r"P([1-4])\b", prioridade, re.IGNORECASE)
    return "azul" if not n else "vermelho" if n[1] in "12" else "amarelo"


def aviso_de_resposta(card: Card) -> Card:
    """O card como aviso: no lugar da descrição, o que a pessoa escreveu."""
    c = card.comentario
    return replace(card, resposta=True, autor=c.autor, texto=c.texto, quando=c.quando, links=[],
                   campos=[(r, v) for r, v in card.campos if r == "Coluna"])


def url_segura(url: object) -> bool:
    return isinstance(url, str) and url.lower().startswith(("https://", "http://"))


def limpar(texto: object) -> str:
    return _CONTROLE.sub("", str(texto or ""))


class _LeitorAdf:
    """Converte ADF (Atlassian Document Format) em texto simples e coleta os links."""

    def __init__(self) -> None:
        self.links: list[tuple[str, str]] = []

    def _link(self, rotulo: str, url: object) -> None:
        if url_segura(url) and all(url != u for _, u in self.links):
            self.links.append((rotulo.strip() or "Abrir link", url))

    def texto(self, no: object) -> str:
        if not isinstance(no, dict):
            return ""
        tipo, attrs = no.get("type"), no.get("attrs") or {}
        filhos = no.get("content") or []
        if tipo == "text":
            texto = limpar(no.get("text"))
            for marca in no.get("marks") or []:
                if marca.get("type") == "link":
                    self._link(texto, (marca.get("attrs") or {}).get("href"))
            return texto
        if tipo == "hardBreak":
            return "\n"
        if tipo in ("mention", "emoji", "status"):
            return limpar(attrs.get("text") or attrs.get("shortName"))
        if tipo in ("inlineCard", "blockCard", "embedCard"):
            self._link("Abrir link", attrs.get("url"))
            return limpar(attrs.get("url")) + ("\n" if tipo in _BLOCOS else "")
        if tipo == "date":
            try:
                dia = datetime.fromtimestamp(int(attrs["timestamp"]) / 1000, timezone.utc)
                return f"{dia:%d/%m/%Y}"
            except (KeyError, ValueError, OSError):
                return ""
        if tipo in ("media", "mediaInline"):
            return "[anexo]"
        if tipo in ("bulletList", "orderedList"):
            inicio = attrs.get("order") or 1
            linhas = []
            for i, item in enumerate(filhos):
                marcador = "• " if tipo == "bulletList" else f"{inicio + i}. "
                # recuo nas linhas seguintes: mantém legíveis as listas dentro de listas
                linhas.append(marcador + self.texto(item).strip().replace("\n", "\n   "))
            return "\n".join(linhas) + "\n"
        if tipo in ("tableCell", "tableHeader"):
            return "".join(map(self.texto, filhos)).strip().replace("\n", " ") + "  "
        return "".join(map(self.texto, filhos)) + ("\n" if tipo in _BLOCOS else "")


def texto_adf(no: object) -> str:
    return re.sub(r"\n{3,}", "\n\n", _LeitorAdf().texto(no)).strip()


def _nome(campo: object) -> str:
    """Nome legível de um campo do Jira, que pode vir vazio."""
    if not isinstance(campo, dict):
        return ""
    return limpar(campo.get("displayName") or campo.get("name"))


def _ultimo_comentario(campo: object, eu: str) -> Comentario | None:
    comentarios = campo.get("comments") if isinstance(campo, dict) else None
    if not comentarios:
        return None
    c = max(comentarios, key=lambda c: datetime.fromisoformat(c["created"]))
    return Comentario(str(c["id"]), _nome(c.get("author")) or "Alguém",
                      texto_adf(c.get("body")) or "[sem texto]",
                      datetime.fromisoformat(c["created"]).astimezone(),
                      (c.get("author") or {}).get("accountId") == eu)


def do_jira(issue: dict, site: str, coluna: str = "", eu: str = "",
            acompanha: bool = False) -> Card:
    chave, f = limpar(issue["key"]), issue["fields"]
    leitor = _LeitorAdf()
    texto = re.sub(r"\n{3,}", "\n\n", leitor.texto(f.get("description"))).strip()
    prazo = ""
    if f.get("duedate"):
        prazo = f"{datetime.fromisoformat(f['duedate']):%d/%m/%Y}"
    resumo = " ".join(limpar(f.get("summary")).split())
    responsavel = _nome(f.get("assignee"))
    campos = [("Coluna" if coluna else "Status", coluna or _nome(f.get("status"))),
              ("Prioridade", _nome(f.get("priority"))),
              ("Tipo", _nome(f.get("issuetype"))),
              ("Responsável", responsavel or "ninguém"), ("Prazo", prazo)]
    return Card(
        titulo=f"{chave}  {resumo}",
        texto=texto, campos=[(r, v) for r, v in campos if v], links=leitor.links,
        autor=_nome(f.get("reporter")), origem=_nome(f.get("project")),
        quando=datetime.fromisoformat(f["created"]).astimezone(),
        permalink=f"https://{site}/browse/{chave}",
        id=str(issue["id"]), chave=chave, resumo=resumo, coluna=coluna, responsavel=responsavel,
        meu=bool(eu) and (f.get("assignee") or {}).get("accountId") == eu, acoes=True,
        concluido=((f.get("status") or {}).get("statusCategory") or {}).get("key") == "done",
        acompanha=acompanha,
        comentario=_ultimo_comentario(f.get("comment"), eu) if acompanha else None,
    )
