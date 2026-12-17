"""Geração de concessões em um serviço externo que só tem páginas, e não uma API.

Entra com a conta do .env e envia o formulário descrito nele. Cada campo do formulário é um
texto fixo ou uma marca, que o Ikhnaie troca na hora de enviar.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from html import unescape
from urllib.parse import parse_qsl, urlencode

from .card import limpar
from .rede import Cliente, ErroServico, caminho, endereco

DE_LOGIN = {"email", "senha", "csrf"}
DE_ENVIO = {"usuario", "certificado", "sistemas", "data", "hora"}
# O serviço só atende navegadores
NAVEGADOR = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
             "Chrome/150.0.0.0 Safari/537.36")
Formulario = tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Servico:
    url: str
    email: str
    senha: str = field(repr=False)
    csrf: str  # nome do campo e do cookie com o código da página
    entrar: str
    entrar_campos: Formulario
    preparo: tuple[str, ...]  # páginas a abrir depois de entrar
    gerar: str
    campos: Formulario

    @property
    def pendencias(self) -> list[str]:
        return [nome for nome, valor in (
            ("CONCESSAO_EMAIL", self.email), ("CONCESSAO_SENHA", self.senha),
            ("CONCESSAO_ENTRAR", self.entrar), ("CONCESSAO_ENTRAR_CAMPOS", self.entrar_campos),
            ("CONCESSAO_GERAR", self.gerar), ("CONCESSAO_CAMPOS", self.campos)) if not valor]

    @property
    def extras(self) -> dict[str, str]:
        """Marcas {Nome:padrão}: viram campos da janela."""
        return dict(m for _, v in self.campos if (m := _extra(v)))


def _extra(valor: str) -> tuple[str, str] | None:
    m = re.fullmatch(r"\{([^{}:]+):([^{}]*)\}", valor)
    return (m[1].strip(), m[2].strip()) if m else None


def formulario(chave: str, texto: str, marcas: set[str]) -> Formulario:
    pares = tuple(parse_qsl(texto, keep_blank_values=True))
    for _, valor in pares:
        m = re.fullmatch(r"\{([^{}:]+)\}", valor)
        if m and m[1] not in marcas or not m and "{" in valor and (
                marcas is DE_LOGIN or not _extra(valor)):
            raise ValueError(f"{chave}: marca desconhecida. Use {', '.join(sorted(marcas))}")
    return pares


def ler(env: dict[str, str]) -> Servico | None:
    if not env.get("CONCESSAO_URL"):
        return None
    return Servico(
        endereco("CONCESSAO_URL", env["CONCESSAO_URL"]), env.get("CONCESSAO_EMAIL", ""),
        env.get("CONCESSAO_SENHA", ""), env.get("CONCESSAO_CSRF", ""),
        caminho("CONCESSAO_ENTRAR", env.get("CONCESSAO_ENTRAR", "")),
        formulario("CONCESSAO_ENTRAR_CAMPOS", env.get("CONCESSAO_ENTRAR_CAMPOS", ""), DE_LOGIN),
        tuple(caminho("CONCESSAO_PREPARO", p.strip())
              for p in env.get("CONCESSAO_PREPARO", "").split(",") if p.strip()),
        caminho("CONCESSAO_GERAR", env.get("CONCESSAO_GERAR", "")),
        formulario("CONCESSAO_CAMPOS", env.get("CONCESSAO_CAMPOS", ""), DE_ENVIO))


def preencher(campos: Formulario, dados: dict[str, object]) -> bytes:
    pares = []
    for nome, valor in campos:
        if extra := _extra(valor):
            valor = dados[extra[0]]
        elif re.fullmatch(r"\{[^{}:]+\}", valor):
            valor = dados[valor[1:-1]]
        pares += [(nome, v) for v in (valor if isinstance(valor, list) else [valor])]
    return urlencode(pares).encode()


def _codigo(pagina: str, nome: str) -> str:
    """O código contra envios de outros sites, que fica em um campo escondido da página."""
    for tag in re.findall(r"<input\b[^>]*>", pagina, re.IGNORECASE):
        atributos = {a.lower(): v for a, _, v in
                     re.findall(r"([\w-]+)\s*=\s*([\"'])(.*?)\2", tag)}
        if atributos.get("name") == nome and atributos.get("value"):
            return unescape(atributos["value"])
    m = re.search(re.escape(nome) + r"[\"']?\s*[:=]\s*[\"']([^\"']+)[\"']", pagina)
    return m[1] if m else ""


AJAX = {"X_Requested_With": "XMLHttpRequest",
        "Content_Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Accept": "application/json, text/javascript, */*; q=0.01"}


def _motivo(resposta: str, senha: str) -> str:
    """O texto que o serviço mostraria na entrada, sem as marcas da página."""
    try:
        dados = json.loads(resposta)
    except ValueError:
        return ""  # uma página inteira só atrapalharia
    textos = [v for v in dados.values() if isinstance(v, str)] if isinstance(dados, dict) else []
    texto = re.sub(r"<(script|style)\b.*?(</\1>|$)|<[^>]*>", " ", max(textos, key=len, default=""),
                   flags=re.IGNORECASE | re.DOTALL)
    texto = " ".join(limpar(unescape(texto)).split())
    return (texto.replace(senha, "***") if senha else texto)[:300]


def entrar(s: Servico) -> Cliente:
    cliente = Cliente(s.url, {"User-Agent": NAVEGADOR})
    pagina = cliente.pedir("GET", "/")
    codigo = ""
    if s.csrf:
        codigo = _codigo(pagina, s.csrf) or next(
            (c.value for c in cliente.cookies if c.name == s.csrf), "")
        if not codigo:
            raise ErroServico("Não consegui entrar: a página de entrada mudou.")
    resposta = cliente.pedir("POST", s.entrar, preencher(s.entrar_campos, {
        "email": s.email, "senha": s.senha, "csrf": codigo}), secreto=True,
        Referer=f"{s.url}/", **AJAX)
    for i, passo in enumerate(s.preparo, 1):
        # Uma página pode levar à seguinte. Para outro lugar, é a entrada que foi recusada
        try:
            cliente.pedir("GET", passo, destinos=s.preparo[i:], Referer=f"{s.url}/")
        except ErroServico as e:
            # Só o serviço sabe se foi a senha ou um bloqueio por excesso de tentativas
            motivo = _motivo(resposta, s.senha)
            raise ErroServico(f"Não consegui entrar. O serviço respondeu: {motivo}" if motivo
                              else str(e)) from None
    return cliente


def gerar(s: Servico, usuario: str, certificado: str, sistemas: list[str], prazo: datetime,
          extras: dict[str, str]) -> str:
    """Entra, envia e devolve a resposta do serviço. Cada geração usa uma sessão nova."""
    return entrar(s).pedir("POST", s.gerar, preencher(s.campos, extras | {
        "usuario": usuario or s.email, "certificado": certificado, "sistemas": sistemas,
        "data": f"{prazo:%d/%m/%Y}", "hora": f"{prazo:%H:%M}"}), limite=60,
        Referer=s.url + (s.preparo[-1] if s.preparo else "/"), **AJAX)
