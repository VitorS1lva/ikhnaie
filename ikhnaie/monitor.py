"""Acompanha as colunas dos boards: avisa de card novo e lembra do que ninguém pegou."""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Callable

from . import caminhos, registro
from .card import Card, aviso_de_resposta, do_jira, limpar
from .config import Config
from .historico import descrever
from .jira import Api, ErroJira, LimiteDeUso, NaoEncontrado, Quadro
from .registro import no_historico

log = registro.obter("monitor")

SILENCIO = 600  # segundos sem avisar de um card que quem usa acabou de alterar
FORA = "-"  # marca, no estado, um card em coluna sem alerta
FALHAS_PARA_AVISAR = 5


@dataclass(frozen=True)
class Situacao:
    """Retrato de um board na última consulta."""
    nome: str
    colunas: tuple[str, ...]
    cards: tuple[Card, ...] = ()
    status: dict[str, str] = field(default_factory=dict)  # id do status -> coluna


class Estado:
    """Por board, quando cada card teve o último aviso. Por card, a última resposta avisada e a
    última que quem usa marcou como vista.

    Evita repetir e perder avisos. Pode ser usado de várias threads.
    """

    def __init__(self, arquivo=caminhos.ESTADO) -> None:
        self._arquivo = arquivo
        self._boards: dict[str, dict[str, float]] = {}
        self._trava = threading.Lock()
        self._respostas: dict[str, str] = {}  # id do card -> id do comentário
        self._vistos: dict[str, str] = {}  # idem
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
            self._boards = {b: {str(i): float(t) for i, t in ids.items()}
                            for b, ids in dados["boards"].items()}
            self._respostas = {str(i): str(c) for i, c in dados.get("respostas", {}).items()}
            self._vistos = {str(i): str(c) for i, c in dados.get("vistos", {}).items()}
        except FileNotFoundError:
            pass
        except (ValueError, KeyError, TypeError, AttributeError):
            log.warning("estado.json ilegível; o monitoramento recomeça a partir de agora")

    def ler(self, board: str) -> dict[str, float] | None:
        """None = este board nunca foi consultado com estas colunas."""
        return dict(self._boards[board]) if board in self._boards else None

    def gravar(self, board: str, avisos: dict[str, float]) -> None:
        with self._trava:
            if self._boards.get(board) == avisos:
                return
            self._boards[board] = dict(avisos)
            self._salvar()

    def resposta(self, card: str) -> str:
        return self._respostas.get(card, "")

    def gravar_resposta(self, card: str, comentario: str) -> None:
        with self._trava:
            self._respostas[card] = comentario
            self._salvar()

    def visto(self, card: str) -> str:
        return self._vistos.get(card, "")

    def gravar_visto(self, card: str, comentario: str) -> None:
        """`comentario` vazio desfaz."""
        with self._trava:
            self._vistos[card] = comentario
            self._salvar()

    def esquecer_respostas(self, menos: set[str]) -> None:
        """Dos cards que saíram dos boards."""
        with self._trava:
            respostas, vistos = ({i: c for i, c in d.items() if i in menos}
                                 for d in (self._respostas, self._vistos))
            if (respostas, vistos) != (self._respostas, self._vistos):
                self._respostas, self._vistos = respostas, vistos
                self._salvar()

    def _salvar(self) -> None:
        self._arquivo.parent.mkdir(parents=True, exist_ok=True)
        temp = self._arquivo.with_suffix(".tmp")
        temp.write_text(json.dumps({"boards": self._boards, "respostas": self._respostas,
                                    "vistos": self._vistos}),
                        encoding="utf-8")
        os.replace(temp, self._arquivo)


class Monitor(threading.Thread):
    """Consulta os boards e entrega cada aviso a `ao_avisar`.

    `ao_mudar(texto)` informa a situação; `ao_atualizar()` diz que `boards` mudou;
    `ao_falhar(texto)` só é chamado quando o usuário precisa saber que o
    monitoramento parou (uma vez por problema).
    """

    def __init__(self, cfg: Config, ao_avisar: Callable[[Card], None],
                 ao_mudar: Callable[[str], None], ao_atualizar: Callable[[], None],
                 ao_falhar: Callable[[str], None], criar_api: Callable[[Config], Api] = Api,
                 estado: Estado | None = None, relogio: Callable[[], float] = time.time) -> None:
        super().__init__(name="monitor", daemon=True)
        self._ao_avisar, self._ao_mudar = ao_avisar, ao_mudar
        self._ao_atualizar, self._ao_falhar = ao_atualizar, ao_falhar
        self._criar_api, self._relogio = criar_api, relogio
        self._estado = estado or Estado()
        self._acordar = threading.Event()
        self._trava = threading.Lock()
        self._pendente: Config | None = cfg
        self._alterados: dict[str, float] = {}
        self._esperando: list[threading.Event] = []
        self._consultou = False
        self.pausado = False
        self.boards: tuple[Situacao, ...] = ()
        self._aplicar_config()

    # --- chamados de outras threads ---

    def configurar(self, cfg: Config) -> None:
        self._pendente = cfg
        self._acordar.set()

    def pausar(self, sim: bool) -> None:
        self.pausado = sim
        self._acordar.set()

    def card(self, id_: str) -> Card | None:
        return next((c for b in self.boards for c in b.cards if c.id == id_), None)

    def atrelar(self, id_: str) -> None:
        """Atribui o card ao usuário. Faz rede: não chame da thread principal."""
        if not self._conectado:
            raise ErroJira("o Ikhnaie ainda não se conectou ao Jira")
        self._api.atribuir(id_, self._eu, self._outros)
        with self._trava:  # reflete já na tela, sem esperar a próxima consulta
            self.boards = tuple(replace(b, cards=tuple(
                self._meu(c) if c.id == id_ else c for c in b.cards)) for b in self.boards)
        self._ao_atualizar()

    def marcar_visto(self, id_: str, comentario: str, sim: bool) -> bool:
        """Só vale para o último comentário: False se já houver outro, que ninguém viu."""
        with self._trava:
            card = self.card(id_)
            if not (card and card.comentario and card.comentario.id == comentario
                    and not card.comentario.meu):
                return False
            self._estado.gravar_visto(id_, comentario if sim else "")
            self.boards = tuple(replace(b, cards=tuple(
                replace(c, visto=sim) if c.id == id_ and c.comentario else c
                for c in b.cards)) for b in self.boards)
        self._ao_atualizar()
        return True

    def api(self) -> tuple[Api, str]:
        """A API já conectada e o id de quem usa, para ler e alterar um card."""
        if not self._conectado:
            raise ErroJira("o Ikhnaie ainda não se conectou ao Jira")
        return self._api, self._eu

    def vou_alterar(self, id_: str) -> None:
        """Evita avisar quem usa do que a própria pessoa acabou de fazer pela janela."""
        self._alterados[id_] = self._relogio()

    def consultar_ja(self) -> None:
        self._acordar.set()

    def atualizar(self, limite: float = 60) -> bool:
        """Consulta agora e espera terminar. Devolve se deu certo."""
        pronto = threading.Event()
        self._esperando.append(pronto)
        self._acordar.set()
        return pronto.wait(limite) and self._consultou

    def _meu(self, card: Card) -> Card:
        campos = [(r, self._meu_nome if r == "Responsável" else v) for r, v in card.campos]
        return replace(card, meu=True, responsavel=self._meu_nome, campos=campos)

    # --- thread do monitor ---

    def _aplicar_config(self) -> None:
        cfg, self._pendente = self._pendente, None
        self._cfg = cfg
        self._api = self._criar_api(cfg)
        self._conectado = False
        self._eu = self._meu_nome = ""
        self._outros: tuple[str, ...] = ()
        self._quadros: list[Quadro] = []
        self._falhas = 0
        self._avisado = False
        self.boards = tuple(Situacao(b.nome, () if b.todas else b.colunas) for b in cfg.boards)
        self._ao_atualizar()

    def run(self) -> None:
        while True:
            self._acordar.clear()
            if self._pendente:
                self._aplicar_config()
            # Só quem pediu antes de a consulta começar recebe o resultado dela
            esperando, self._esperando = self._esperando, []
            espera = self.passo()
            for pronto in esperando:
                pronto.set()
            self._acordar.wait(espera)

    def passo(self) -> float | None:
        """Executa um ciclo e devolve quantos segundos esperar (None = até ser acordado)."""
        self._consultou = False
        if self._cfg.pendencias:
            self._ao_mudar("falta preencher no .env: " + ", ".join(self._cfg.pendencias))
            return None
        if self.pausado:
            self._ao_mudar("pausado")
            return None
        try:
            self._consultar()
        except LimiteDeUso as e:
            log.warning("Limite de uso do Jira atingido; nova tentativa em %s s", e.espera)
            return e.espera
        except ErroJira as e:
            log.error("Monitoramento com erro: %s", e)
            self._conectado = False  # relê boards e colunas: podem ter sido renomeados
            return self._falhou(str(e), avisar=True)
        except (OSError, ValueError, NaoEncontrado) as e:  # rede, HTTP 5xx, resposta inválida
            log.warning("Sem resposta do Jira: %s", e)
            return self._falhou(f"sem conexão com o Jira ({e})")
        except Exception as e:  # a thread do monitor nunca pode morrer
            log.exception("Erro inesperado no monitoramento")
            return self._falhou(f"erro inesperado ({type(e).__name__})")
        if self._falhas:
            log.info("Conexão com o Jira restabelecida")
        self._falhas, self._avisado = 0, False
        self._consultou = True
        self._ao_mudar("monitorando")
        return self._cfg.intervalo

    def _falhou(self, texto: str, avisar: bool = False) -> float:
        self._falhas += 1
        self._ao_mudar(f"erro: {texto}")
        if (avisar or self._falhas >= FALHAS_PARA_AVISAR) and not self._avisado:
            self._avisado = True
            self._ao_falhar(texto)
        return min(self._cfg.intervalo * 2 ** min(self._falhas, 6), 300)

    def _conectar(self) -> None:
        self._eu, self._meu_nome = self._api.eu()
        log.info("Conectado ao Jira como %s", self._meu_nome)
        self._outros = tuple(self._api.usuario(nome) for nome in self._cfg.outros)
        self._quadros = [self._api.quadro(b, self._outros) for b in self._cfg.boards]
        for q in self._quadros:
            log.debug("Board %s: %s", q.nome, q.jql)
        self._conectado = True

    def _consultar(self) -> None:
        if not self._conectado:
            self._conectar()
        brutos = [self._api.buscar(q.jql, bool(q.respostas)) for q in self._quadros]
        if not any(brutos):
            # Com token expirado o Jira pode responder "vazio" em vez de erro
            self._api.eu()
        with self._trava:  # montar lê o que foi visto, que pode ser marcado a qualquer hora
            novos = tuple(Situacao(q.nome, tuple(dict.fromkeys(q.colunas.values())),
                                   tuple(self._montar(i, q) for i in issues), q.colunas)
                          for q, issues in zip(self._quadros, brutos))
            mudou, self.boards = novos != self.boards, novos
        if mudou:
            self._ao_atualizar()
        for board, quadro, issues, situacao in zip(self._cfg.boards, self._quadros, brutos, novos):
            self._avisar_do(quadro, issues, situacao.cards, board.alerta)
        self._estado.esquecer_respostas({c.id for b in novos for c in b.cards})

    def _avisar_do(self, quadro: Quadro, issues: list[dict], cards: tuple[Card, ...],
                   alerta_do_board: bool) -> None:
        chave = hashlib.sha256("\n".join(
            (self._cfg.site, self._eu, quadro.jql)).encode()).hexdigest()[:16]
        agora = self._relogio()
        vistos = self._estado.ler(chave)
        if vistos is None:
            # Primeira vez: não despeja popups do que já existe, mas passa a lembrar deles
            self._estado.gravar(chave, {self._vigiado(c, quadro)[0]: agora for c in cards})
            log.info("%s: %d card(s) nas colunas monitoradas", quadro.nome, len(cards))
            self._avisar_respostas(quadro, cards, popup=False)
            return
        marcas = [self._vigiado(c, quadro) for c in cards]
        avisos = {m: vistos[m] for m, _ in marcas if m in vistos}
        self._estado.gravar(chave, avisos)
        log.log(registro.TRACE, "%s: %d card(s), %d novo(s)", quadro.nome, len(cards),
                len(cards) - len(avisos))
        for issue, card, (marca, vigiado) in zip(issues, cards, marcas):
            alerta = (alerta_do_board and vigiado and not card.acompanha
                      and agora - self._alterados.get(card.id, -1e9) > SILENCIO)
            if marca not in avisos:
                if vigiado or not {card.id, card.id + FORA} & vistos.keys():
                    log.info("Card novo em %s: %s", quadro.nome, card.titulo, extra=no_historico(
                        f"Card novo em {quadro.nome}: {descrever(card)}", card))
                    log.log(registro.TRACE, "Card bruto: %s",
                            json.dumps(issue, ensure_ascii=False))
            elif (self._cfg.lembrete and vigiado and not card.meu
                    and agora - avisos[marca] >= self._cfg.lembrete * 60):
                if alerta:
                    log.info("Lembrete em %s: %s", quadro.nome, card.titulo, extra=no_historico(
                        f"Lembrete em {quadro.nome}: {descrever(card)}", card))
                card = replace(card, lembrete=True)
            else:
                continue
            if alerta:
                self._ao_avisar(card)
            # Sem alerta também conta como avisado: ao religar, nada chega acumulado
            avisos[marca] = agora
            self._estado.gravar(chave, avisos)
        self._avisar_respostas(quadro, cards)

    @staticmethod
    def _vigiado(card: Card, quadro: Quadro) -> tuple[str, bool]:
        """Como o card é lembrado, e se a coluna dele alerta.

        São lembrados de formas diferentes para que voltar a uma coluna com alerta avise.
        Um card sem coluna não pôde ser interpretado, e esse sempre alerta.
        """
        vigiado = not quadro.alertas or not card.coluna or card.coluna in quadro.alertas
        return card.id + FORA * (not vigiado), vigiado

    def _avisar_respostas(self, quadro: Quadro, cards: tuple[Card, ...],
                          popup: bool = True) -> None:
        """Uma vez por comentário. Vale mesmo com o board sem alerta: é para isso que serve."""
        for card in cards:
            if not card.respondido or self._estado.resposta(card.id) == card.comentario.id:
                continue
            c = card.comentario
            log.info("%s respondeu em %s", c.autor, card.titulo,
                     extra=no_historico(f"{c.autor} respondeu: {c.texto}", card))
            if popup:
                self._ao_avisar(aviso_de_resposta(card))
            self._estado.gravar_resposta(card.id, c.id)

    def _montar(self, issue: dict, quadro: Quadro) -> Card:
        try:
            status = str(issue["fields"]["status"]["id"])
            coluna = quadro.colunas.get(status, "")
            card = do_jira(issue, self._cfg.site, coluna, self._eu, coluna in quadro.respostas)
            c = card.comentario
            return replace(card, origem=quadro.nome,
                           visto=bool(c) and self._estado.visto(card.id) == c.id)
        except Exception:
            # Formato inesperado não pode travar a fila nem esconder o card
            log.exception("Não consegui interpretar o card %s", issue.get("id"))
            chave = limpar(issue.get("key") or issue["id"])
            resumo = "Card em formato não reconhecido"
            return Card(f"{chave}  {resumo}", "Abra no Jira para ver o conteúdo.",
                        origem=quadro.nome, permalink=f"https://{self._cfg.site}/browse/{chave}",
                        id=str(issue["id"]), chave=chave, resumo=resumo, acoes=True)
