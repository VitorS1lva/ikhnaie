"""Acesso ao Jira Cloud e monitoramento de um filtro JQL por consulta periódica.

Um card é "novo" quando passa a aparecer no filtro: foi criado, foi atribuído a
você, mudou de status etc. Se sair do filtro e voltar, avisa de novo.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

from . import caminhos, registro
from .card import Card, do_jira, limpar
from .config import Config

log = registro.obter("jira")

CAMPOS = ("summary,description,status,priority,issuetype,assignee,reporter,project,"
          "created,duedate")
POR_PAGINA = 1000
MAX_CARDS = 10_000
FALHAS_PARA_AVISAR = 5


class ErroJira(Exception):
    """Problema que o usuário precisa resolver (acesso, filtro ou site)."""


class NaoEncontrado(Exception):
    pass


class LimiteDeUso(Exception):
    def __init__(self, espera: int) -> None:
        self.espera = espera


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    """O urllib repassaria o token ao destino do redirecionamento."""

    def redirect_request(self, *args):
        return None


class Api:
    def __init__(self, cfg: Config) -> None:
        self._base = f"https://{cfg.site}/rest/api/3/"
        credencial = base64.b64encode(f"{cfg.email}:{cfg.token}".encode()).decode()
        self._cabecalhos = {"Authorization": f"Basic {credencial}", "Accept": "application/json"}
        self._http = urllib.request.build_opener(_SemRedirecionar)

    def _get(self, caminho: str, **params) -> dict:
        url = self._base + caminho + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, headers=self._cabecalhos)
        try:
            with self._http.open(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            with e:
                if e.code == 400:
                    raise ErroJira(f"o Jira recusou o filtro: {self._detalhe(e)}") from None
                if e.code == 401:
                    raise ErroJira("e-mail ou token do Jira inválido ou expirado") from None
                if e.code == 403:
                    raise ErroJira("sua conta não tem acesso a este Jira") from None
                if e.code == 404:
                    raise NaoEncontrado from None
                if e.code == 429:
                    valor = e.headers.get("Retry-After", "")
                    raise LimiteDeUso(int(valor) if valor.isdigit() else 60) from None
            raise

    @staticmethod
    def _detalhe(e: urllib.error.HTTPError) -> str:
        try:
            return limpar(" ".join(json.load(e)["errorMessages"])) or "sem detalhes"
        except (ValueError, KeyError, TypeError):
            return "sem detalhes"

    def conferir_acesso(self) -> str:
        try:
            return limpar(self._get("myself").get("displayName"))
        except NaoEncontrado:
            raise ErroJira("site do Jira não encontrado (confira jira.site)") from None

    def ids(self, jql: str) -> list[str]:
        """Ids de todos os cards do filtro, do mais antigo para o mais novo."""
        achados: set[str] = set()
        params = {"jql": jql, "fields": "id", "maxResults": POR_PAGINA}
        while True:
            r = self._get("search/jql", **params)
            achados.update(str(i["id"]) for i in r["issues"])
            if len(achados) > MAX_CARDS:
                raise ErroJira(f"o filtro traz mais de {MAX_CARDS} cards; deixe-o mais específico")
            if not r.get("nextPageToken"):
                return sorted(achados, key=int)
            params["nextPageToken"] = r["nextPageToken"]

    def issue(self, id_: str) -> dict:
        return self._get(f"issue/{id_}", fields=CAMPOS)


class Estado:
    """Cards que já estavam no filtro, para não repetir nem perder avisos."""

    def __init__(self, arquivo=caminhos.ESTADO) -> None:
        self._arquivo = arquivo
        self._filtro, self._ids = "", set()
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
            self._filtro, self._ids = str(dados["filtro"]), set(map(str, dados["ids"]))
        except FileNotFoundError:
            pass
        except (ValueError, KeyError, TypeError):
            log.warning("estado.json ilegível; o monitoramento recomeça a partir de agora")

    def ler(self, filtro: str) -> set[str] | None:
        """None = este filtro nunca foi consultado."""
        return set(self._ids) if filtro == self._filtro else None

    def gravar(self, filtro: str, ids: set[str]) -> None:
        if filtro == self._filtro and ids == self._ids:
            return
        self._filtro, self._ids = filtro, set(ids)
        self._arquivo.parent.mkdir(parents=True, exist_ok=True)
        temp = self._arquivo.with_suffix(".tmp")
        temp.write_text(json.dumps({"filtro": filtro, "ids": sorted(ids, key=int)}),
                        encoding="utf-8")
        os.replace(temp, self._arquivo)


class Monitor(threading.Thread):
    """Consulta o filtro e entrega cada card novo, em ordem, a `ao_receber`.

    `ao_mudar(texto)` informa a situação; `ao_falhar(texto)` só é chamado quando o
    usuário precisa saber que o monitoramento parou (uma vez por problema).
    """

    def __init__(self, cfg: Config, ao_receber: Callable[[Card], None],
                 ao_mudar: Callable[[str], None], ao_falhar: Callable[[str], None],
                 criar_api: Callable[[Config], Api] = Api, estado: Estado | None = None) -> None:
        super().__init__(name="jira", daemon=True)
        self._ao_receber, self._ao_mudar, self._ao_falhar = ao_receber, ao_mudar, ao_falhar
        self._criar_api = criar_api
        self._estado = estado or Estado()
        self._acordar = threading.Event()
        self._pendente: Config | None = cfg
        self.pausado = False
        self._aplicar_config()

    # --- chamados de outras threads ---

    def configurar(self, cfg: Config) -> None:
        self._pendente = cfg
        self._acordar.set()

    def pausar(self, sim: bool) -> None:
        self.pausado = sim
        self._acordar.set()

    # --- thread do monitor ---

    def _aplicar_config(self) -> None:
        cfg, self._pendente = self._pendente, None
        self._cfg = cfg
        self._api = self._criar_api(cfg)
        # Outro filtro (ou outra conta) = outro ponto de partida
        self._filtro = hashlib.sha256(
            "\n".join((cfg.site, cfg.email, cfg.jql)).encode()).hexdigest()
        self._conectado = False
        self._falhas = 0
        self._avisado = False

    def run(self) -> None:
        while True:
            self._acordar.clear()
            if self._pendente:
                self._aplicar_config()
            self._acordar.wait(self.passo())

    def passo(self) -> float | None:
        """Executa um ciclo e devolve quantos segundos esperar (None = até ser acordado)."""
        if self._cfg.pendencias:
            self._ao_mudar("aguardando configuração (" + ", ".join(self._cfg.pendencias) + ")")
            return None
        if self.pausado:
            self._ao_mudar("pausado")
            return None
        try:
            total = self._consultar()
        except LimiteDeUso as e:
            log.warning("Limite de uso do Jira atingido; nova tentativa em %s s", e.espera)
            return e.espera
        except ErroJira as e:
            log.error("Monitoramento com erro: %s", e)
            return self._falhou(str(e), avisar=True)
        except (OSError, ValueError) as e:  # rede, HTTP 5xx, resposta que não é JSON
            log.warning("Sem resposta do Jira: %s", e)
            return self._falhou(f"sem conexão com o Jira ({e})")
        except Exception as e:  # a thread do monitor nunca pode morrer
            log.exception("Erro inesperado no monitoramento")
            return self._falhou(f"erro inesperado ({type(e).__name__})")
        if self._falhas:
            log.info("Conexão com o Jira restabelecida")
        self._falhas, self._avisado = 0, False
        self._ao_mudar(f"monitorando o Jira ({total} no filtro)")
        return self._cfg.intervalo

    def _falhou(self, texto: str, avisar: bool = False) -> float:
        self._falhas += 1
        self._ao_mudar(f"erro: {texto}")
        if (avisar or self._falhas >= FALHAS_PARA_AVISAR) and not self._avisado:
            self._avisado = True
            self._ao_falhar(texto)
        return min(self._cfg.intervalo * 2 ** min(self._falhas, 6), 300)

    def _consultar(self) -> int:
        if not self._conectado:
            log.info("Conectado ao Jira como %s", self._api.conferir_acesso())
            self._conectado = True
        ids = self._api.ids(self._cfg.jql)
        if not ids:
            # Com token expirado o Jira pode responder "vazio" em vez de erro
            self._api.conferir_acesso()
        vistos = self._estado.ler(self._filtro)
        if vistos is None:
            # Primeira vez neste filtro: marca o ponto atual, sem avisar do que já existe
            self._estado.gravar(self._filtro, set(ids))
            log.info("Filtro com %d card(s); aviso dos que chegarem a partir de agora", len(ids))
            return len(ids)
        novos = [i for i in ids if i not in vistos]
        log.log(registro.TRACE, "Consulta: %d no filtro, %d novo(s)", len(ids), len(novos))
        vistos &= set(ids)
        self._estado.gravar(self._filtro, vistos)
        for id_ in novos:
            if card := self._buscar(id_):
                self._ao_receber(card)
            vistos.add(id_)
            self._estado.gravar(self._filtro, vistos)
        return len(ids)

    def _buscar(self, id_: str) -> Card | None:
        try:
            issue = self._api.issue(id_)
        except NaoEncontrado:
            log.warning("O card %s foi excluído antes de ser lido", id_)
            return None
        log.log(registro.TRACE, "Card bruto: %s", json.dumps(issue, ensure_ascii=False))
        try:
            return do_jira(issue, self._cfg.site)
        except Exception:
            # Formato inesperado não pode travar a fila nem esconder o card
            log.exception("Não consegui interpretar o card %s", id_)
            chave = limpar(issue.get("key") or id_)
            return Card(f"{chave}  Card em formato não reconhecido",
                        "Abra no Jira para ver o conteúdo.", origem="Jira",
                        permalink=f"https://{self._cfg.site}/browse/{chave}")
