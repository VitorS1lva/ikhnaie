"""Acesso ao Jira Cloud."""
from __future__ import annotations

import base64
import json
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from . import ficha
from .card import Card, do_jira, limpar, texto_adf
from .config import Board, Config

CAMPOS = ("summary,description,status,priority,issuetype,assignee,reporter,project,"
          "created,duedate")
MAX_CARDS = 500
MAX_ENTREGUES = 3000
DIAS_CONCLUIDOS = 14  # como nos boards do Jira, o que foi concluído antes disso não aparece
COMENTARIOS_MAX = 100
_SUMIU = "o card não existe mais ou você não tem acesso a ele"


class ErroJira(Exception):
    """Problema que o usuário precisa resolver (acesso, nomes, permissão)."""


class NaoEncontrado(Exception):
    pass


class LimiteDeUso(Exception):
    def __init__(self, espera: int) -> None:
        super().__init__(f"limite de uso do Jira atingido; aguarde {espera} s")
        self.espera = espera


@dataclass(frozen=True)
class Quadro:
    nome: str
    jql: str
    colunas: dict[str, str]  # id do status -> nome da coluna
    respostas: tuple[str, ...] = ()  # nomes das colunas em que se espera resposta
    alertas: tuple[str, ...] = ()  # se preenchido, só estas colunas alertam


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    """O urllib repassaria o token ao destino do redirecionamento."""

    def redirect_request(self, *args):
        return None


def igual(a: str, b: str) -> bool:
    """Compara nomes sem ligar para maiúsculas, acentos e espaços extras."""
    def simples(t: str) -> str:
        t = unicodedata.normalize("NFKD", " ".join(t.split()).casefold())
        return "".join(c for c in t if not unicodedata.combining(c))
    return simples(a) == simples(b)


class Api:
    def __init__(self, cfg: Config) -> None:
        self._site = cfg.site
        self._base = f"https://{cfg.site}/rest/"
        credencial = base64.b64encode(f"{cfg.email}:{cfg.token}".encode()).decode()
        self._cabecalhos = {"Authorization": f"Basic {credencial}", "Accept": "application/json",
                            "Content-Type": "application/json"}
        self._http = urllib.request.build_opener(_SemRedirecionar)
        self._desenvolvedor: list[int] | None = None  # ids do campo, lidos uma vez

    def _pedir(self, metodo: str, caminho: str, corpo: dict | None = None, **params):
        url = self._base + caminho + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, headers=self._cabecalhos, method=metodo,
                                     data=json.dumps(corpo).encode() if corpo else None)
        try:
            with self._http.open(req, timeout=30) as r:
                dados = r.read()
                return json.loads(dados) if dados else None
        except urllib.error.HTTPError as e:
            with e:
                if e.code == 400:
                    raise ErroJira(f"o Jira recusou o pedido: {self._detalhe(e)}") from None
                if e.code == 401:
                    raise ErroJira("e-mail ou token do Jira inválido ou expirado") from None
                if e.code == 403:
                    raise ErroJira("sua conta não tem permissão para isso no Jira") from None
                if e.code == 404:
                    raise NaoEncontrado("não encontrado no Jira") from None
                if e.code == 429:
                    valor = e.headers.get("Retry-After", "")
                    raise LimiteDeUso(int(valor) if valor.isdigit() else 60) from None
            raise

    @staticmethod
    def _detalhe(e: urllib.error.HTTPError) -> str:
        try:
            dados = json.load(e)
            textos = [*(dados.get("errorMessages") or []), *(dados.get("errors") or {}).values()]
            return limpar(" ".join(textos)) or "sem detalhes"
        except (ValueError, TypeError, AttributeError):
            return "sem detalhes"

    # --- leitura ---

    def eu(self) -> tuple[str, str]:
        """(id, nome) do dono do token."""
        try:
            r = self._pedir("GET", "api/3/myself")
        except NaoEncontrado:
            raise ErroJira("site do Jira não encontrado (confira JIRA_SITE)") from None
        return r["accountId"], limpar(r.get("displayName"))

    def usuario(self, nome: str) -> str:
        achados = [u for u in self._pedir("GET", "api/3/user/search", query=nome, maxResults=50)
                   if igual(u.get("displayName", ""), nome)]
        if len(achados) != 1:
            problema = "mais de uma pessoa" if achados else "ninguém"
            raise ErroJira(f"OUTROS_RESPONSAVEIS: {problema} com o nome {nome} no Jira")
        return achados[0]["accountId"]

    def quadro(self, board: Board, outros: tuple[str, ...]) -> Quadro:
        """Traduz nomes de board e colunas nos ids que o Jira usa."""
        achados, inicio = [], 0
        while True:
            r = self._pedir("GET", "agile/1.0/board", name=board.nome, startAt=inicio)
            achados += [b for b in r["values"] if igual(b["name"], board.nome)]
            inicio += len(r["values"])
            if r.get("isLast", True) or not r["values"]:
                break
        if len(achados) != 1:
            problema = "há mais de um board" if achados else "não encontrei o board"
            raise ErroJira(f"{problema} com o nome {board.nome}")
        cfg = self._pedir("GET", f"agile/1.0/board/{achados[0]['id']}/configuration")

        existentes = cfg["columnConfig"]["columns"]
        def achar(nome: str) -> dict:
            coluna = next((c for c in existentes if igual(c["name"], nome)), None)
            if not coluna or not coluna["statuses"]:
                nomes = ", ".join(limpar(c["name"]) for c in existentes)
                raise ErroJira(f"o board {board.nome} não tem a coluna {nome}. Colunas: {nomes}")
            return coluna

        status: dict[str, str] = {}
        for coluna in existentes if board.todas else map(achar, board.colunas):
            status.update((str(s["id"]), limpar(coluna["name"])) for s in coluna["statuses"])
        if not status:
            raise ErroJira(f"o board {board.nome} não tem colunas com status")

        partes = [f"filter = {int(cfg['filter']['id'])}",
                  f"status IN ({', '.join(str(int(s)) for s in status)})"]
        if extra := (cfg.get("subQuery") or {}).get("query"):
            partes.append(f"({extra})")
        if board.todas:
            partes.append("(statusCategory != Done OR "
                          f"statusCategoryChangedDate >= -{DIAS_CONCLUIDOS}d)")
        donos = "assignee = currentUser() OR assignee IS EMPTY"
        if outros:
            donos += " OR assignee IN ({})".format(", ".join(json.dumps(i) for i in outros))
        return Quadro(board.nome, " AND ".join([*partes, f"({donos})"]) + " ORDER BY created ASC",
                      status, tuple(limpar(achar(n)["name"]) for n in board.respostas),
                      tuple(limpar(achar(n)["name"]) for n in board.alertas))

    def buscar(self, jql: str, comentarios: bool = False) -> list[dict]:
        issues: list[dict] = []
        params = {"jql": jql, "fields": CAMPOS + ",comment" * comentarios, "maxResults": 100}
        while True:
            r = self._pedir("GET", "api/3/search/jql", **params)
            issues += r["issues"]
            if len(issues) > MAX_CARDS:
                raise ErroJira(f"as colunas monitoradas têm mais de {MAX_CARDS} cards")
            if not r.get("nextPageToken"):
                for i in issues if comentarios else ():
                    self._completar_comentarios(i)
                return issues
            params["nextPageToken"] = r["nextPageToken"]

    def entregues(self, inicio: date | None, fim: date) -> list[tuple[date, dict]]:
        """Cards concluídos de quem usa no período, do mais novo ao mais antigo.

        São os que estão com a pessoa ou têm ela como desenvolvedora: em alguns fluxos quem
        conclui é outra pessoa, e o card termina com ela.
        """
        if self._desenvolvedor is None:
            self._desenvolvedor = [
                int(c["schema"]["customId"]) for c in self._pedir("GET", "api/3/field")
                if igual(c.get("name", ""), "Desenvolvedor")
                and (c.get("schema") or {}).get("type") == "user" and "customId" in c["schema"]]
        donos = " OR ".join(["assignee = currentUser()", *(
            f"cf[{n}] = currentUser()" for n in self._desenvolvedor)])
        # O Jira conta os dias no fuso do perfil de lá, que pode ser outro: busca um dia a mais
        # de cada lado, e quem decide é a data deste PC
        um = timedelta(days=1)
        jql = f'statusCategory = Done AND ({donos})'
        if inicio:
            jql += f' AND statusCategoryChangedDate >= "{inicio - um}"'
        jql += f' AND statusCategoryChangedDate < "{fim + 2 * um}"'
        params = {"jql": jql + " ORDER BY statusCategoryChangedDate DESC", "maxResults": 100,
                  "fields": "summary,status,priority,issuetype,assignee,project,created,"
                            "statuscategorychangedate"}
        achados: list[tuple[date, dict]] = []
        while True:
            r = self._pedir("GET", "api/3/search/jql", **params)
            for i in r["issues"]:
                dia = datetime.fromisoformat(
                    i["fields"]["statuscategorychangedate"]).astimezone().date()
                if (not inicio or inicio <= dia) and dia <= fim:
                    achados.append((dia, i))
            if len(achados) > MAX_ENTREGUES:
                raise ErroJira(f"há mais de {MAX_ENTREGUES} cards; escolha um período menor")
            if not r.get("nextPageToken"):
                break
            params["nextPageToken"] = r["nextPageToken"]
        if not achados:
            self.eu()  # com token inválido, o Jira pode responder vazio em vez de erro
        return achados

    def _completar_comentarios(self, issue: dict) -> None:
        """A busca traz só parte dos comentários de um card longo, e o último pode faltar."""
        campo = issue["fields"].get("comment") or {}
        if campo.get("total", 0) > len(campo.get("comments") or []):
            try:
                issue["fields"]["comment"] = self._pedir(
                    "GET", f"api/3/issue/{int(issue['id'])}/comment", orderBy="-created",
                    maxResults=1)
            except NaoEncontrado:
                pass  # o card foi apagado entre as duas consultas

    def detalhes(self, id_: str) -> tuple[Card, list[tuple[str, str]]]:
        """O card e seus comentários, como (autor, texto), do mais antigo ao mais novo."""
        try:
            r = self._pedir("GET", f"api/3/issue/{int(id_)}", fields=CAMPOS + ",comment")
        except NaoEncontrado:
            raise ErroJira("o card não existe mais ou você não tem acesso a ele") from None
        comentarios = (r["fields"].get("comment") or {}).get("comments") or []
        return do_jira(r, self._site), [
            (limpar((c.get("author") or {}).get("displayName")), texto_adf(c.get("body")))
            for c in comentarios]

    def completo(self, id_: str) -> dict:
        """O card com campos editáveis, comentários e movimentos. Use com `ficha.ler`."""
        try:
            r = self._pedir("GET", f"api/3/issue/{int(id_)}",
                            expand="editmeta,transitions,transitions.fields")
            campo = r["fields"].get("comment") or {}
            if campo.get("total", 0) > len(campo.get("comments") or []):
                r["fields"]["comment"] = self._pedir(
                    "GET", f"api/3/issue/{int(id_)}/comment", orderBy="-created",
                    maxResults=COMENTARIOS_MAX)
        except NaoEncontrado:
            raise ErroJira(_SUMIU) from None
        return r

    def pessoas(self, id_: str, busca: str) -> list[dict]:
        """Quem pode ser responsável pelo card."""
        achados = self._pedir("GET", "api/3/user/assignable/search", issueId=int(id_),
                              query=busca, maxResults=20)
        return [{"id": u["accountId"], "nome": limpar(u.get("displayName"))}
                for u in achados if u.get("active", True)]

    # --- escrita: só a pedido de quem usa, nunca do Claude ---

    def editar(self, id_: str, campo: str, valor: object, visto: object) -> str:
        """Grava um campo e devolve o nome dele. `visto` é o valor que estava na janela."""
        issue = self.completo(id_)
        meta = issue["editmeta"]["fields"].get(campo)
        atual = meta and ficha.campo(campo, meta, issue["fields"].get(campo))
        if not atual:
            raise ErroJira("este campo não pode ser alterado neste card")
        novo = ficha.para_o_jira(atual, valor)
        if atual["valor"] != visto:
            raise ErroJira(f"{atual['nome']} mudou no Jira enquanto o card estava aberto. "
                           "Confira o valor novo e tente de novo")
        self._pedir("PUT", f"api/3/issue/{int(id_)}", {"fields": {campo: novo}})
        return atual["nome"]

    def comentar(self, id_: str, texto: object) -> str:
        texto = ficha.conferir_texto(texto, "Comentário")
        try:
            self._pedir("POST", f"api/3/issue/{int(id_)}/comment", {"body": ficha.adf(texto)})
        except NaoEncontrado:
            raise ErroJira(_SUMIU) from None
        return texto

    def mover(self, id_: str, transicao: str, valores: dict) -> str:
        """Faz a transição, com os campos da tela dela, e devolve o status de destino."""
        issue = self.completo(id_)
        achada = next((t for t in issue.get("transitions") or [] if str(t["id"]) == transicao),
                      None)
        if not achada:
            raise ErroJira("o fluxo do Jira não permite mais este movimento")
        mov = ficha.movimento(achada, issue)
        if mov["impedido"]:
            raise ErroJira(f"preencha {', '.join(mov['impedido'])} no Jira antes de mover")
        campos = {}
        for c in mov["campos"]:
            valor = valores.get(c["id"], c["valor"])
            if c["obrigatorio"] and valor in ("", None, ["", ""]):
                raise ErroJira(f"preencha {c['nome']}")
            if valor != c["valor"]:
                campos[c["id"]] = ficha.para_o_jira(c, valor)
        self._pedir("POST", f"api/3/issue/{int(id_)}/transitions",
                    {"transition": {"id": transicao}} | ({"fields": campos} if campos else {}))
        return mov["para"]

    def atribuir(self, id_: str, eu: str, outros: tuple[str, ...]) -> None:
        """Atribui o card a `eu`, sem tirá-lo de quem já o tenha pegado."""
        try:
            dono = self._pedir("GET", f"api/3/issue/{id_}", fields="assignee")["fields"]["assignee"]
            if dono and dono["accountId"] == eu:
                return
            if dono and dono["accountId"] not in outros:
                raise ErroJira(f"o card já está com {limpar(dono.get('displayName'))}")
            self._pedir("PUT", f"api/3/issue/{id_}/assignee", {"accountId": eu})
        except NaoEncontrado:
            raise ErroJira("o card não existe mais ou você não tem acesso a ele") from None
