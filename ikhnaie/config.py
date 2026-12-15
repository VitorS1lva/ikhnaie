"""Leitura e validação do config.toml."""
from __future__ import annotations

import re
import shutil
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import caminhos, registro


JQL_PADRAO = "assignee = currentUser() AND statusCategory != Done"


class ErroConfig(Exception):
    """Problema no config.toml, com mensagem pronta para o usuário."""


@dataclass(frozen=True)
class Config:
    site: str = ""
    email: str = ""
    token: str = ""
    jql: str = JQL_PADRAO
    intervalo: int = 30
    fechar_apos: int = 0
    max_visiveis: int = 3
    som: bool = True
    nivel_log: str = "TRACE"

    def __repr__(self) -> str:  # o token nunca aparece em logs ou tracebacks
        return (f"Config(site={self.site!r}, email={'definido' if self.email else 'vazio'}, "
                f"token={'definido' if self.token else 'vazio'}, jql={self.jql!r}, "
                f"intervalo={self.intervalo}, fechar_apos={self.fechar_apos}, "
                f"max_visiveis={self.max_visiveis}, som={self.som}, nivel_log={self.nivel_log})")

    @property
    def pendencias(self) -> list[str]:
        return [f"jira.{nome}" for nome in ("site", "email", "token", "jql")
                if not getattr(self, nome)]


def carregar(arquivo: Path = caminhos.CONFIG) -> Config:
    if not arquivo.exists():
        shutil.copyfile(caminhos.CONFIG_EXEMPLO, arquivo)
    try:
        # utf-8-sig: o Bloco de Notas pode gravar com BOM
        dados = tomllib.loads(arquivo.read_text(encoding="utf-8-sig"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ErroConfig(f"config.toml inválido: {e}") from None

    def ler(secao: str, chave: str, padrao, minimo: int = 0, maximo: int = 0):
        tabela = dados.get(secao, {})
        valor = tabela.get(chave, padrao) if isinstance(tabela, dict) else padrao
        if type(valor) is not type(padrao):
            raise ErroConfig(f"{secao}.{chave}: valor de tipo errado")
        if isinstance(valor, str):
            return valor.strip()
        if type(valor) is int and not minimo <= valor <= maximo:
            raise ErroConfig(f"{secao}.{chave}: use um valor entre {minimo} e {maximo}")
        return valor

    site = ler("jira", "site", "").lower()
    if site:
        # Aceita também um link qualquer copiado do Jira. Só atlassian.net, porque o
        # token é enviado para este endereço.
        achado = re.fullmatch(r"(?:https://)?([a-z0-9-]+\.atlassian\.net)(?:/.*)?", site)
        if not achado:
            raise ErroConfig("jira.site: use o endereço do Jira, como suaempresa.atlassian.net")
        site = achado[1]
    nivel = ler("log", "nivel", "TRACE").upper()
    if nivel not in registro.NIVEIS:
        raise ErroConfig(f"log.nivel: use um destes: {', '.join(registro.NIVEIS)}")
    return Config(
        site=site,
        email=ler("jira", "email", ""),
        token=ler("jira", "token", ""),
        jql=ler("jira", "jql", JQL_PADRAO),
        intervalo=ler("jira", "intervalo_segundos", 30, 15, 3600),
        fechar_apos=ler("popup", "fechar_apos_segundos", 0, 0, 86400),
        max_visiveis=ler("popup", "maximo_visiveis", 3, 1, 6),
        som=ler("popup", "som", True),
        nivel_log=nivel,
    )
