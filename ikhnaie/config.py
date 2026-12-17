"""Leitura e validação do .env."""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import caminhos, concessao, registro


SIM_OU_NAO = ("sim", "não", "nao", "true", "false", "1", "0")
CAMPOS_DO_CARD = ("Tamanho", "Desenvolvedor", "Revisor", "Primeira resposta", "Problema",
                  "Causa raiz", "Solução")
CORES = ("vermelho", "verde", "amarelo", "azul")


class ErroConfig(Exception):
    """Problema no .env, com mensagem pronta para o usuário."""


@dataclass(frozen=True)
class Board:
    nome: str
    colunas: tuple[str, ...]
    alerta: bool = True  # False = aparece só na janela
    cor: str = "vermelho"
    respostas: tuple[str, ...] = ()  # colunas em que só interessa quem comentou por último
    alertas: tuple[str, ...] = ()  # se preenchido, só estas colunas alertam

    @property
    def todas(self) -> bool:
        return [c.casefold() for c in self.colunas] == ["todas"]


@dataclass(frozen=True)
class Config:
    site: str = ""
    email: str = ""
    token: str = ""
    boards: tuple[Board, ...] = ()
    outros: tuple[str, ...] = ()
    campos: tuple[str, ...] = CAMPOS_DO_CARD  # além dos que todo card tem
    intervalo: int = 30
    lembrete: int = 30
    popup_segundos: int = 40
    popup_maximo: int = 3
    som: bool = True
    navegador: str = "chrome"
    resolver_pasta: str = ""
    nivel_log: str = "TRACE"
    concessao: concessao.Servico | None = None

    def __repr__(self) -> str:  # tokens, senhas e serviços ficam fora dos logs
        return (f"Config(site={self.site!r}, email={'definido' if self.email else 'vazio'}, "
                f"token={'definido' if self.token else 'vazio'}, boards={self.boards}, "
                f"outros={self.outros}, intervalo={self.intervalo}, lembrete={self.lembrete}, "
                f"popup_segundos={self.popup_segundos}, popup_maximo={self.popup_maximo}, "
                f"som={self.som}, navegador={self.navegador}, "
                f"resolver_pasta={self.resolver_pasta!r}, nivel_log={self.nivel_log})")

    @property
    def pendencias(self) -> list[str]:
        return [nome for nome, valor in (("JIRA_SITE", self.site), ("JIRA_EMAIL", self.email),
                                         ("JIRA_TOKEN", self.token), ("BOARD_1_NOME", self.boards))
                if not valor]


def ler_env(texto: str) -> dict[str, str]:
    valores = {}
    for n, linha in enumerate(texto.splitlines(), 1):
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        chave, igual, valor = linha.partition("=")
        chave, valor = chave.removeprefix("export ").strip(), valor.strip()
        if not igual or not re.fullmatch(r"\w+", chave):
            # Sem mostrar a linha: ela pode conter um pedaço do token
            raise ErroConfig(f".env, linha {n}: use o formato NOME=valor")
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "\"'":
            valor = valor[1:-1]
        else:
            valor = re.split(r"\s+#", valor, maxsplit=1)[0]
        valores[chave] = valor.strip()
    return valores


def _lista(texto: str) -> tuple[str, ...]:
    return tuple(p.strip() for p in texto.split(",") if p.strip())


class Vigia:
    """Percebe quando o arquivo é salvo. Chame `mudou` de tempos em tempos."""

    def __init__(self, arquivo: Path = caminhos.CONFIG) -> None:
        self._arquivo = arquivo
        self.marcar()

    def _versao(self) -> tuple[int, int] | None:
        try:
            s = self._arquivo.stat()
            return s.st_mtime_ns, s.st_size
        except OSError:
            return None

    def marcar(self) -> None:
        """Considera lida a versão atual. Chame antes de ler, para não perder uma gravação."""
        self._lida = self._anterior = self._versao()

    def mudou(self) -> bool:
        # Só vale com a mesma versão duas vezes seguidas: o editor pode estar no meio da gravação
        anterior, self._anterior = self._anterior, self._versao()
        return self._anterior not in (None, self._lida) and self._anterior == anterior


def carregar(arquivo: Path = caminhos.CONFIG) -> Config:
    if not arquivo.exists():
        shutil.copyfile(caminhos.CONFIG_EXEMPLO, arquivo)
    try:
        # utf-8-sig: o Bloco de Notas pode gravar com BOM
        env = ler_env(arquivo.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError:
        raise ErroConfig(".env: salve o arquivo com a codificação UTF-8") from None

    def numero(chave: str, padrao: int, minimo: int, maximo: int) -> int:
        texto = env.get(chave) or str(padrao)
        if not texto.isdecimal() or not minimo <= int(texto) <= maximo:
            raise ErroConfig(f"{chave}: use um número entre {minimo} e {maximo}")
        return int(texto)

    def sim_ou_nao(chave: str) -> bool:
        texto = (env.get(chave) or "sim").lower()
        if texto not in SIM_OU_NAO:
            raise ErroConfig(f"{chave}: use sim ou não")
        return texto in ("sim", "true", "1")

    site = env.get("JIRA_SITE", "").lower()
    if site:
        # Aceita também um link qualquer copiado do Jira. Só atlassian.net, porque o
        # token é enviado para este endereço.
        achado = re.fullmatch(r"(?:https://)?([a-z0-9-]+\.atlassian\.net)(?:/.*)?", site)
        if not achado:
            raise ErroConfig("JIRA_SITE: use o endereço do Jira, como suaempresa.atlassian.net")
        site = achado[1]

    boards = []
    numeros = sorted(int(m[1]) for c in env if (m := re.fullmatch(r"BOARD_(\d+)_NOME", c)))
    for i, n in enumerate(numeros):
        if nome := env[f"BOARD_{n}_NOME"]:
            colunas = _lista(env.get(f"BOARD_{n}_COLUNAS", ""))
            if not colunas:
                raise ErroConfig(f"BOARD_{n}_COLUNAS: informe ao menos uma coluna")
            cor = (env.get(f"BOARD_{n}_COR") or CORES[i % len(CORES)]).lower()
            if cor not in CORES:
                raise ErroConfig(f"BOARD_{n}_COR: use uma destas: {', '.join(CORES)}")
            respostas = _lista(env.get(f"BOARD_{n}_RESPOSTAS", ""))
            alerta, alertas = env.get(f"BOARD_{n}_ALERTA") or "sim", ()
            if alerta.lower() not in SIM_OU_NAO:
                alertas = _lista(alerta)
            board = Board(nome, colunas, bool(alertas) or sim_ou_nao(f"BOARD_{n}_ALERTA"), cor,
                          respostas, alertas)
            for chave, nomes in (("RESPOSTAS", respostas), ("ALERTA", alertas)):
                # Com todas as colunas, a conferência é feita ao ler o board no Jira
                fora = [r for r in nomes if r.casefold() not in map(str.casefold, colunas)]
                if fora and not board.todas:
                    raise ErroConfig(
                        f"BOARD_{n}_{chave}: {fora[0]} não está em BOARD_{n}_COLUNAS")
            boards.append(board)

    navegador = (env.get("NAVEGADOR") or "chrome").lower().replace("padrao", "padrão")
    if navegador not in ("chrome", "padrão"):
        raise ErroConfig("NAVEGADOR: use chrome ou padrão")
    nivel = (env.get("LOG_NIVEL") or "TRACE").upper()
    if nivel not in registro.NIVEIS:
        raise ErroConfig(f"LOG_NIVEL: use um destes: {', '.join(registro.NIVEIS)}")
    try:
        da_concessao = concessao.ler(env)
    except ValueError as e:
        raise ErroConfig(str(e)) from None
    return Config(
        concessao=da_concessao, site=site, email=env.get("JIRA_EMAIL", ""), token=env.get("JIRA_TOKEN", ""),
        boards=tuple(boards), outros=_lista(env.get("OUTROS_RESPONSAVEIS", "")),
        campos=_lista(env.get("CAMPOS_DO_CARD", ", ".join(CAMPOS_DO_CARD))),
        intervalo=numero("INTERVALO_SEGUNDOS", 30, 15, 3600),
        lembrete=numero("LEMBRETE_MINUTOS", 30, 0, 1440),
        popup_segundos=numero("POPUP_SEGUNDOS", 40, 5, 3600),
        popup_maximo=numero("POPUP_MAXIMO", 3, 1, 6),
        som=sim_ou_nao("POPUP_SOM"), navegador=navegador, nivel_log=nivel,
        resolver_pasta=env.get("RESOLVER_PASTA", ""),
    )
