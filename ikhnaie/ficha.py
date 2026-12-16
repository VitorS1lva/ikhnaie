"""O card completo, como no Jira: campos editáveis, comentários e movimentos. Sem rede."""
from __future__ import annotations

import re
from datetime import date, datetime

from .card import limpar, texto_adf

TEXTO_MAX = 30_000  # o Jira recusa textos com mais de 32.767 caracteres
_SIMPLES = {"doc", "paragraph", "text", "hardBreak"}
_LINK = re.compile(r"https?://[^\s<>\"]*[^\s<>\".,;:!?)\]]")


class ValorInvalido(ValueError):
    """Mensagem pronta para quem usa."""


# --- texto do Jira (ADF) ---

def adf(texto: str) -> dict:
    """Texto simples no formato do Jira. Links viram clicáveis, como ao digitar lá."""
    def trechos(linha: str) -> list[dict]:
        nos, fim = [], 0
        for m in _LINK.finditer(linha):
            if m.start() > fim:
                nos.append({"type": "text", "text": linha[fim:m.start()]})
            nos.append({"type": "text", "text": m[0],
                        "marks": [{"type": "link", "attrs": {"href": m[0]}}]})
            fim = m.end()
        return nos + ([{"type": "text", "text": linha[fim:]}] if linha[fim:] else [])

    paragrafos = []
    for bloco in re.split(r"\n{2,}", texto.replace("\r\n", "\n").strip()):
        nos: list[dict] = []
        for i, linha in enumerate(bloco.split("\n")):
            nos += ([{"type": "hardBreak"}] if i else []) + trechos(linha)
        paragrafos.append({"type": "paragraph", "content": nos})
    return {"type": "doc", "version": 1, "content": paragrafos}


def _formatado(no: object) -> bool:
    """Se há algo que o texto simples perderia: listas, negrito, imagens..."""
    if not isinstance(no, dict):
        return False
    return (no.get("type") not in _SIMPLES
            or any(m.get("type") != "link" for m in no.get("marks") or [])
            or any(map(_formatado, no.get("content") or [])))


# --- campos ---

def tipo_do_campo(meta: dict) -> str:
    """Vazio = um tipo que a janela não edita."""
    esquema = meta.get("schema") or {}
    match esquema.get("type"):
        case "user":
            return "pessoa"
        case "option" | "priority":
            return "opcao"
        case "option-with-child":
            return "opcao_dupla"
        case "number":
            return "numero"
        case "date":
            return "data"
        case "string":
            longo = (str(esquema.get("custom", "")).endswith(":textarea")
                     or esquema.get("system") in ("description", "environment"))
            return "texto_longo" if longo else "texto"
    return ""


def valor_do_campo(tipo: str, bruto: object):
    """O valor como a janela o manda de volta. Serve também para comparar."""
    if tipo == "numero":
        return bruto if isinstance(bruto, (int, float)) else None
    if bruto is None:
        return ["", ""] if tipo == "opcao_dupla" else ""
    match tipo:
        case "pessoa":
            return str(bruto.get("accountId", ""))
        case "opcao":
            return str(bruto.get("id", ""))
        case "opcao_dupla":
            return [str(bruto.get("id", "")), str((bruto.get("child") or {}).get("id", ""))]
        case "texto_longo":
            return texto_adf(bruto) if isinstance(bruto, dict) else limpar(bruto)
    return limpar(bruto)


def _rotulo(opcao: dict) -> str:
    return limpar(opcao.get("displayName") or opcao.get("value") or opcao.get("name"))


def _opcoes(meta: dict) -> list[dict]:
    return [{"id": str(o["id"]), "nome": _rotulo(o),
             "filhas": [{"id": str(f["id"]), "nome": _rotulo(f)} for f in o.get("children") or []]}
            for o in meta.get("allowedValues") or [] if "id" in o and not o.get("disabled")]


def campo(id_: str, meta: dict, bruto: object, editavel: bool = True) -> dict | None:
    tipo = tipo_do_campo(meta)
    if not tipo:
        return None
    rotulo = ""
    if isinstance(bruto, dict) and tipo != "texto_longo":
        rotulo = _rotulo(bruto)
        if filha := bruto.get("child"):
            rotulo += " / " + _rotulo(filha)
    return {"id": id_, "nome": limpar(meta.get("name")), "tipo": tipo, "editavel": editavel,
            "obrigatorio": bool(meta.get("required")), "opcoes": _opcoes(meta),
            "valor": valor_do_campo(tipo, bruto), "rotulo": rotulo,
            "formatado": tipo == "texto_longo" and _formatado(bruto)}


def para_o_jira(campo: dict, valor: object) -> object:
    """Confere o que veio da janela e devolve no formato que o Jira grava."""
    nome, tipo = campo["nome"], campo["tipo"]
    if tipo == "opcao_dupla":
        valor = valor if isinstance(valor, list) and len(valor) == 2 else ["", ""]
        opcao = next((o for o in campo["opcoes"] if o["id"] == valor[0]), None)
        if not valor[0]:
            return None
        if not opcao or valor[1] and all(f["id"] != valor[1] for f in opcao["filhas"]):
            raise ValorInvalido(f"{nome}: esta opção não existe mais")
        return {"id": valor[0]} | ({"child": {"id": valor[1]}} if valor[1] else {})
    if tipo == "numero":
        if valor in (None, ""):
            return None
        if isinstance(valor, bool) or not isinstance(valor, (int, float)):
            raise ValorInvalido(f"{nome}: use um número")
        return valor
    texto = limpar(valor if isinstance(valor, str) else "").strip()
    if not texto:
        return None
    match tipo:
        case "pessoa":
            return {"accountId": texto}
        case "opcao":
            if all(o["id"] != texto for o in campo["opcoes"]):
                raise ValorInvalido(f"{nome}: esta opção não existe mais")
            return {"id": texto}
        case "data":
            try:
                return date.fromisoformat(texto).isoformat()
            except ValueError:
                raise ValorInvalido(f"{nome}: data inválida") from None
        case "texto_longo":
            return adf(conferir_texto(texto, nome))
    if len(texto) > 255:
        raise ValorInvalido(f"{nome}: o limite é de 255 caracteres")
    return texto


def conferir_texto(texto: object, nome: str) -> str:
    texto = limpar(texto if isinstance(texto, str) else "").strip()
    if not texto:
        raise ValorInvalido(f"{nome}: escreva alguma coisa")
    if len(texto) > TEXTO_MAX:
        raise ValorInvalido(f"{nome}: o texto passa de {TEXTO_MAX} caracteres")
    return texto


# --- leitura ---

def _quando(texto: str) -> str:
    return f"{datetime.fromisoformat(texto).astimezone():%d/%m/%Y %H:%M}"


def _comentario(c: dict, eu: str) -> dict:
    autor = c.get("author") or {}
    return {"id": str(c["id"]), "autor": limpar(autor.get("displayName")) or "Alguém",
            "texto": texto_adf(c.get("body")) or "[sem texto]", "quando": _quando(c["created"]),
            "editado": c.get("updated", c["created"]) != c["created"],
            "meu": autor.get("accountId") == eu}


def campos(issue: dict, nomes: tuple[str, ...], igual) -> list[dict]:
    """Responsável, os campos pedidos no .env, prioridade e prazo. O que o card não tem, some."""
    metas = issue["editmeta"]["fields"]
    ids = ["assignee"]
    for nome in nomes:
        ids += [i for i, m in metas.items() if igual(m.get("name", ""), nome)][:1]
    return [c for i in dict.fromkeys([*ids, "priority", "duedate"]) if i in metas
            and (c := campo(i, metas[i], issue["fields"].get(i)))]


def movimento(transicao: dict, issue: dict) -> dict:
    """Os campos são os da tela que o Jira abriria nesse movimento."""
    metas = transicao.get("fields") or {}
    lidos = [campo(i, m, issue["fields"].get(i)) for i, m in metas.items()]
    return {"id": str(transicao["id"]), "nome": limpar(transicao.get("name")),
            "status": str(transicao["to"]["id"]), "para": limpar(transicao["to"].get("name")),
            "campos": [c for c in lidos if c],
            # Um campo obrigatório que a janela não edita: só dá para mover pelo Jira
            "impedido": [limpar(m.get("name")) for (i, m), c in zip(metas.items(), lidos)
                         if not c and m.get("required") and not issue["fields"].get(i)]}


def ler(issue: dict, nomes: tuple[str, ...], eu: str, igual) -> dict:
    f = issue["fields"]
    comentarios = (f.get("comment") or {}).get("comments") or []
    return {
        "status": {"id": str(f["status"]["id"]), "nome": limpar(f["status"].get("name"))},
        "tipo_do_card": limpar((f.get("issuetype") or {}).get("name")),
        "relator": limpar((f.get("reporter") or {}).get("displayName")),
        "criado": _quando(f["created"]),
        "campos": campos(issue, nomes, igual),
        "comentarios": [_comentario(c, eu) for c in sorted(
            comentarios, key=lambda c: datetime.fromisoformat(c["created"]), reverse=True)],
        "comentarios_total": (f.get("comment") or {}).get("total", len(comentarios)),
        "movimentos": [movimento(t, issue) for t in issue.get("transitions") or []
                       if str(t["to"]["id"]) != str(f["status"]["id"])],
    }
