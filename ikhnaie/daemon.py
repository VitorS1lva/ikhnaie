"""O daemon: junta bandeja, popups, monitor dos boards, logs e consoles.

Threads: a principal é dona do Tk; as demais pedem algo a ela por `na_principal`.
"""
from __future__ import annotations

import ctypes
import dataclasses
import logging
import os
import platform
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
from collections import deque
from datetime import datetime
from typing import Callable

from . import VERSAO, atalho, caminhos, central, ipc, lancador, navegador, registro
from .bandeja import Bandeja, Itens
from .card import Card, limpar
from .central import Central
from .config import Config, ErroConfig, Vigia, carregar
from .jira import ErroJira, LimiteDeUso
from .monitor import Monitor
from .popup import Popups

log = registro.obter("daemon")


class PedidoRecusado(Exception):
    """O pedido do console não pôde ser atendido. A mensagem aparece em vermelho."""


class Transmissor(logging.Handler):
    """Envia os registros do log para os consoles abertos."""

    def __init__(self, servidor: ipc.Servidor) -> None:
        super().__init__(logging.INFO)
        self._servidor = servidor
        self.recentes: deque[dict] = deque(maxlen=12)

    def emit(self, r: logging.LogRecord) -> None:
        msg = {"tipo": "log", "nivel": r.levelname,
               "hora": f"{datetime.fromtimestamp(r.created):%H:%M:%S}",
               "texto": registro.ocultar_segredos(r.getMessage())}
        self.recentes.append(msg)
        self._servidor.publicar(msg)


class Daemon:
    def __init__(self) -> None:
        self.inicio = datetime.now()
        self.codigo = lancador.codigo_atual()
        self.servidor = ipc.Servidor(self._atender)  # primeiro: garante instância única
        self.arquivo_log = registro.iniciar(self.inicio)
        self.transmissor = Transmissor(self.servidor)
        logging.getLogger("ikhnaie").addHandler(self.transmissor)
        log.info("Ikhnaie %s iniciado", VERSAO)
        log.debug("Python %s, %s, PID %s", platform.python_version(), platform.platform(),
                  os.getpid())

        self.situacao = "iniciando"
        self._fila: queue.Queue[Callable[[], None]] = queue.Queue()
        self._encerrando = False
        self._ultima_volta = time.monotonic()
        self._console_pedido = float("-inf")

        self._vigia = Vigia()
        try:
            self.cfg = carregar()
        except (ErroConfig, OSError) as e:
            log.error("%s. Usando os valores padrão até ser corrigido", e)
            self.cfg = Config()
        self._aplicar_nivel()
        log.debug("%r", self.cfg)

        self.raiz = tk.Tk()
        self.raiz.withdraw()
        self.raiz.report_callback_exception = lambda t, v, tb: log.error(
            "Falha na interface", exc_info=(t, v, tb))
        self.central = Central()
        self.popups = Popups(self.raiz, self.cfg, self._atrelar_no_popup, self._resolver,
                             self.central.guardar, self.central.retirar)
        self.bandeja = Bandeja(self._menu, self._abrir_console)
        self.monitor: Monitor | None = None  # o Monitor já chama _publicar ao ser criado
        self.monitor = Monitor(self.cfg, self._avisar, self._mudou, self._publicar, self._falhou)

    def executar(self) -> None:
        central.registrar()
        threading.Thread(target=atalho.garantir, name="atalho", daemon=True).start()
        self.servidor.iniciar()
        self.bandeja.start()
        self.monitor.start()
        self._girar_fila()
        self._vigiar_config()
        self.raiz.mainloop()
        # O mainloop só termina por encerrar()
        self.bandeja.encerrar()
        log.info("Sessão encerrada após %s", self._duracao())
        self.servidor.publicar({"tipo": "fim"})
        time.sleep(0.3)  # tempo para os consoles receberem o aviso
        logging.shutdown()

    # --- thread principal ---

    def na_principal(self, acao: Callable[[], None]) -> None:
        self._fila.put(acao)

    def _girar_fila(self) -> None:
        self._ultima_volta = time.monotonic()
        while not self._fila.empty():
            try:
                self._fila.get()()
            except Exception:
                log.exception("Falha em uma ação da interface")
        if not self._encerrando:
            self.raiz.after(80, self._girar_fila)

    def encerrar(self) -> None:
        def fim():
            self._encerrando = True
            self.raiz.quit()
        self.na_principal(fim)
        guarda = threading.Timer(5, self._forcar_fim)
        guarda.daemon = True
        guarda.start()

    def _forcar_fim(self) -> None:
        """Só roda se a thread principal não terminar sozinha."""
        quadro = sys._current_frames().get(threading.main_thread().ident)
        log.error("A interface travou ao encerrar; forçando. Última atividade há %.1f s, pedido "
                  "%s. Estava em:\n%s", time.monotonic() - self._ultima_volta,
                  "atendido" if self._encerrando else "não atendido",
                  "".join(traceback.format_stack(quadro)))
        self.bandeja.encerrar()
        self.servidor.publicar({"tipo": "fim"})
        time.sleep(0.3)
        os._exit(1)

    # --- eventos do monitor (thread do monitor) ---

    def _avisar(self, card: Card) -> None:
        self.na_principal(lambda: self.popups.mostrar(card))

    def _mudou(self, situacao: str) -> None:
        if situacao != self.situacao:
            self.situacao = situacao
            log.info("Situação: %s", situacao)
            self.bandeja.atualizar(f"Ikhnaie: {situacao}")
            self._publicar()

    def _estado(self) -> dict:
        return {"tipo": "estado", "situacao": self.situacao,
                "pausado": self.monitor.pausado,
                "boards": [{"nome": b.nome, "colunas": b.colunas,
                            "cards": [self._resumir(c) for c in b.cards]}
                           for b in self.monitor.boards]}

    @staticmethod
    def _resumir(card: Card) -> dict:
        return dataclasses.asdict(card) | {"quando": f"{card.quando:%d/%m/%Y %H:%M}"}

    def _publicar(self) -> None:
        if self.monitor:
            self.servidor.publicar(self._estado())

    def _falhou(self, texto: str) -> None:
        card = Card("O monitoramento do Jira parou",
                    f"Motivo: {texto}.\n\nO Ikhnaie continua tentando. Se for algo na "
                    "configuração, corrija o .env e salve.")
        self.na_principal(lambda: self.popups.mostrar(card))

    # --- ações da bandeja e do console ---

    def _menu(self) -> Itens:
        pausado = self.monitor.pausado
        return [
            ("Abrir console", self._abrir_console),
            ("Retomar monitoramento" if pausado else "Pausar monitoramento",
             lambda: self._pausar(not pausado)),
            ("Testar popup", self._testar),
            None,
            ("Abrir configuração", self._abrir_config),
            ("Abrir pasta de logs", self._abrir_logs),
            None,
            ("Encerrar", self.encerrar),
        ]

    def _abrir_console(self) -> None:
        lancador.permitir_foco()
        if self.servidor.consoles:
            self.servidor.publicar({"tipo": "focar"})
        elif time.monotonic() - self._console_pedido > 5:
            # O console leva um instante para conectar: cliques repetidos abririam vários
            self._console_pedido = time.monotonic()
            lancador.abrir_console()

    def _mostrar(self, id_: str) -> None:
        """Reabre o popup de um card clicado na central de notificações."""
        limite = time.monotonic() + 20
        while self.situacao == "iniciando" and time.monotonic() < limite:
            time.sleep(0.2)  # o clique pode ter acabado de iniciar o Ikhnaie
        card = self.monitor.card(id_)
        self._avisar(card or Card("Este card não está mais nas colunas monitoradas",
                                  "Alguém pode ter pegado ou movido o card."))

    def _pausar(self, sim: bool) -> None:
        self.monitor.pausar(sim)
        self._publicar()

    def _testar(self) -> None:
        card = Card("ABC-123  Card de exemplo do Ikhnaie",
                    "Se você está vendo isto, os popups estão funcionando. "
                    "Nenhum botão daqui altera o Jira.",
                    campos=[("Coluna", "A Fazer"), ("Prioridade", "Alta"),
                            ("Responsável", "ninguém")],
                    origem="Exemplo", autor="Ikhnaie", acoes=True)
        self.na_principal(lambda: self.popups.mostrar(card))

    def _atrelar(self, card: Card) -> tuple[bool, str]:
        """Faz rede: rode fora da thread principal."""
        if not card.id:
            return True, "Exemplo: nada foi alterado no Jira."
        try:
            self.monitor.atrelar(card.id)
        except (ErroJira, LimiteDeUso) as e:
            log.warning("%s não foi atrelado: %s", card.chave, e)
            return False, str(e)
        except (OSError, ValueError) as e:
            log.warning("%s não foi atrelado: %s", card.chave, e)
            return False, "sem conexão com o Jira"
        except Exception as e:
            log.exception("Falha ao atrelar %s", card.chave)
            return False, f"erro inesperado ({type(e).__name__})"
        log.info("%s atrelado a você", card.chave)
        self.central.retirar(card)  # pode ter sido atrelado pelo console
        return True, f"{card.chave} atrelado a você."

    def _resolver(self, card: Card, com_contexto: bool = False) -> str:
        """Abre a janela do Claude para o card. Devolve o motivo se não for possível."""
        if not card.id:
            return "Este é só um exemplo: não há o que resolver."
        if not os.path.isdir(self.cfg.resolver_pasta):
            return "Preencha RESOLVER_PASTA no .env com a pasta dos repositórios."
        log.info("Resolvendo %s com o Claude", card.chave)
        lancador.abrir_resolver(card.id, card.chave, com_contexto)
        self.central.retirar(card)
        return ""

    def _atrelar_no_popup(self, card: Card, ao_terminar: Callable[[bool, str], None]) -> None:
        def trabalho():
            resultado = self._atrelar(card)
            self.na_principal(lambda: ao_terminar(*resultado))
        threading.Thread(target=trabalho, name="atrelar", daemon=True).start()

    def _abrir_config(self) -> None:
        subprocess.Popen(["notepad.exe", str(caminhos.CONFIG)])

    def _abrir_logs(self) -> None:
        os.startfile(caminhos.LOGS)

    def _aplicar_nivel(self) -> None:
        logging.getLogger("ikhnaie").setLevel(self.cfg.nivel_log)

    def _vigiar_config(self) -> None:
        if self._vigia.mudou():
            try:
                self._recarregar(automatico=True)
            except PedidoRecusado:
                pass  # o popup já avisou
        self.raiz.after(1000, self._vigiar_config)

    def _recarregar(self, automatico: bool = False) -> str:
        self._vigia.marcar()
        try:
            cfg = carregar()
        except (ErroConfig, OSError) as e:
            log.warning("Configuração recusada: %s", e)
            if automatico:  # ninguém pediu, então o console pode nem estar aberto
                self._avisar(Card("O .env tem um erro", f"{e}.\n\nO Ikhnaie continua com a "
                                  "configuração anterior. Corrija e salve de novo."))
            raise PedidoRecusado(f"Nada mudou. {e}") from None
        if automatico and cfg == self.cfg:
            return ""  # só comentários ou espaços: não há por que reconectar
        self.cfg = self.popups.cfg = cfg
        self._aplicar_nivel()
        self.monitor.configurar(cfg)
        log.info("Configuração aplicada")
        return "Configuração aplicada."

    def _duracao(self) -> str:
        return str(datetime.now() - self.inicio).split(".")[0]

    # --- pedidos dos consoles (cada console tem sua thread de leitura) ---

    def _atender(self, cliente: ipc.Cliente, msg: dict) -> None:
        cmd = msg.get("cmd")
        if cmd == "entrar":
            cliente.enviar({"tipo": "sessao", "inicio": f"{self.inicio:%d/%m/%Y às %H:%M:%S}"})
            for m in list(self.transmissor.recentes):
                cliente.enviar(m)
            cliente.enviar(self._estado())
            cliente.interativo = True
            log.debug("Console conectado")
            return
        if cmd == "codigo":
            cliente.enviar({"tipo": "resposta", "codigo": self.codigo})
            return
        if cmd == "mostrar":
            self._mostrar(str(msg.get("id", "")))
            cliente.enviar({"tipo": "resposta"})
            return
        if cmd == "focar":
            cliente.enviar({"tipo": "resposta", "consoles": len(self.servidor.consoles)})
            self.servidor.publicar({"tipo": "focar"})
            return
        if cmd == "erro":
            log.error("Erro no console:\n%s", msg.get("texto"))
            return
        if cmd == "registrar":  # a janela do Claude não tem log próprio
            log.info("%s", limpar(msg.get("texto")).replace("\n", " ")[:500])
            return
        log.debug("Pedido do console: %s", msg)
        try:
            texto, erro = self._executar_pedido(str(cmd), str(msg.get("id", ""))), False
        except PedidoRecusado as e:
            texto, erro = str(e), True
        if texto:
            cliente.enviar({"tipo": "resposta", "texto": texto, "erro": erro})

    def _executar_pedido(self, cmd: str, id_: str) -> str:
        """Devolve o texto a mostrar. Vazio = o efeito já aparece na tela."""
        match cmd:
            case "atrelar" | "abrir" | "resolver" | "resolver_contexto":
                # O console só manda o id; o endereço vem do card que o daemon conhece
                card = self.monitor.card(id_)
                if not card:
                    raise PedidoRecusado("Este card não está mais nas colunas monitoradas.")
                if cmd == "atrelar":
                    ok, texto = self._atrelar(card)
                    if not ok:
                        raise PedidoRecusado(f"Não foi possível atrelar: {texto}")
                    return texto
                if cmd.startswith("resolver"):
                    if motivo := self._resolver(card, cmd == "resolver_contexto"):
                        raise PedidoRecusado(motivo)
                    return f"{card.chave}: veja a janela que se abriu."
                navegador.abrir(card.permalink, self.cfg.navegador)
                return f"{card.chave} aberto no navegador."
            case "pausar" | "retomar":
                self._pausar(cmd == "pausar")
            case "testar":
                self._testar()
                return "Popup de exemplo enviado."
            case "config":
                self._abrir_config()
                return "As mudanças são aplicadas quando você salvar o arquivo."
            case "recarregar":
                return self._recarregar()
            case "logs":
                self._abrir_logs()
            case "encerrar":
                self.encerrar()
            case _:
                raise PedidoRecusado(f"Pedido desconhecido: {cmd}")
        return ""


def executar() -> int:
    # Antes de qualquer janela: nitidez em telas com escala acima de 100%
    ctypes.WinDLL("shcore").SetProcessDpiAwareness(1)
    try:
        daemon = Daemon()
    except ipc.JaEmExecucao:
        return 0
    daemon.executar()
    return 0
