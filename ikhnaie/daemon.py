"""O daemon: junta bandeja, popups, monitor do Jira, logs e consoles.

Threads: a principal é dona do Tk; as demais pedem algo a ela por `na_principal`.
"""
from __future__ import annotations

import ctypes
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

from . import VERSAO, caminhos, ipc, lancador, registro
from .bandeja import Bandeja, Itens
from .card import Card
from .config import Config, ErroConfig, carregar
from .popup import Popups
from .jira import Monitor

log = registro.obter("daemon")

AJUDA = """\
  status          situação do monitoramento e da sessão
  testar          mostra um popup de exemplo
  cards           últimos cards recebidos
  abrir N         mostra de novo o popup do card N
  pausar          para de consultar o Jira
  retomar         volta a consultar e traz o que chegou durante a pausa
  config          abre o config.toml
  recarregar      aplica as mudanças do config.toml
  logs            abre a pasta de logs
  nivel NIVEL     nível mostrado aqui (trace, debug, info, warning, error)
  limpar          limpa a tela
  sair            fecha só este console; o Ikhnaie continua na bandeja
  encerrar        encerra o Ikhnaie por completo"""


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
        self.servidor = ipc.Servidor(self._atender)  # primeiro: garante instância única
        self.arquivo_log = registro.iniciar(self.inicio)
        self.transmissor = Transmissor(self.servidor)
        logging.getLogger("ikhnaie").addHandler(self.transmissor)
        log.info("Ikhnaie %s iniciado", VERSAO)
        log.debug("Python %s, %s, PID %s", platform.python_version(), platform.platform(),
                  os.getpid())

        self.situacao = "iniciando"
        self.total = 0
        self.cards: deque[Card] = deque(maxlen=20)
        self._fila: queue.Queue[Callable[[], None]] = queue.Queue()
        self._encerrando = False
        self._console_pedido = float("-inf")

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
        self.popups = Popups(self.raiz, self.cfg)
        self.bandeja = Bandeja(self._menu, self._abrir_console)
        self.monitor = Monitor(self.cfg, self._card_recebido, self._mudou, self._falhou)

    def executar(self) -> None:
        self.servidor.iniciar()
        self.bandeja.start()
        self.monitor.start()
        self._girar_fila()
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
        log.error("A interface travou ao encerrar; forçando. Estava em:\n%s",
                  "".join(traceback.format_stack(quadro)))
        self.bandeja.encerrar()
        self.servidor.publicar({"tipo": "fim"})
        time.sleep(0.3)
        os._exit(1)

    # --- eventos do monitor (thread do Jira) ---

    def _card_recebido(self, card: Card) -> None:
        self.total += 1
        self.cards.append(card)
        log.info("Novo card: %s", card.titulo)
        self.na_principal(lambda: self.popups.mostrar(card))

    def _mudou(self, situacao: str) -> None:
        if situacao != self.situacao:
            self.situacao = situacao
            log.info("Situação: %s", situacao)
            self.bandeja.atualizar(f"Ikhnaie: {situacao}")

    def _falhou(self, texto: str) -> None:
        card = Card("O monitoramento do Jira parou",
                    f"Motivo: {texto}.\n\nO Ikhnaie continua tentando. Se for algo na "
                    "configuração, corrija o config.toml e digite recarregar no console.")
        self.na_principal(lambda: self.popups.mostrar(card))

    # --- ações da bandeja e do console ---

    def _menu(self) -> Itens:
        pausado = self.monitor.pausado
        return [
            ("Abrir console", self._abrir_console),
            ("Retomar monitoramento" if pausado else "Pausar monitoramento",
             lambda: self.monitor.pausar(not pausado)),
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

    def _testar(self) -> None:
        card = Card("Card de exemplo do Ikhnaie",
                    "Se você está vendo isto, os popups estão funcionando. "
                    "Os cards do Jira aparecem neste formato.",
                    campos=[("Prioridade", "Alta"), ("Responsável", "Equipe de suporte")],
                    origem="Exemplo", autor="Ikhnaie")
        self.na_principal(lambda: self.popups.mostrar(card))

    def _abrir_config(self) -> None:
        subprocess.Popen(["notepad.exe", str(caminhos.CONFIG)])

    def _abrir_logs(self) -> None:
        os.startfile(caminhos.LOGS)

    def _aplicar_nivel(self) -> None:
        logging.getLogger("ikhnaie").setLevel(self.cfg.nivel_log)

    def _recarregar(self) -> str:
        try:
            cfg = carregar()
        except (ErroConfig, OSError) as e:
            log.warning("Configuração recusada: %s", e)
            return "Nada mudou. Corrija o arquivo e digite recarregar de novo."
        self.cfg = self.popups.cfg = cfg
        self._aplicar_nivel()
        self.monitor.configurar(cfg)
        log.info("Configuração recarregada")
        return ""

    def _duracao(self) -> str:
        return str(datetime.now() - self.inicio).split(".")[0]

    # --- comandos recebidos dos consoles ---

    def _atender(self, cliente: ipc.Cliente, msg: dict) -> None:
        cmd = msg.get("cmd")
        if cmd == "entrar":
            for m in list(self.transmissor.recentes):
                cliente.enviar(m)
            cliente.interativo = True
            log.debug("Console conectado")
        elif cmd == "sessao":
            cliente.enviar({"tipo": "sessao",
                            "inicio": f"{self.inicio:%d/%m/%Y às %H:%M:%S}"})
        elif cmd == "focar":
            cliente.enviar({"tipo": "resposta", "consoles": len(self.servidor.consoles)})
            self.servidor.publicar({"tipo": "focar"})
        elif cmd == "erro":
            log.error("Erro no console:\n%s", msg.get("texto"))
        elif cmd == "texto":
            texto = str(msg.get("texto", "")).strip()
            log.debug("Comando: %s", texto)
            if resposta := self._comando(texto):
                cliente.enviar({"tipo": "resposta", "texto": resposta})

    def _comando(self, texto: str) -> str:
        """Executa um comando. Texto vazio = o efeito já aparece como evento."""
        nome, _, arg = texto.partition(" ")
        nome, arg = nome.lower(), arg.strip()
        match nome:
            case "ajuda" | "help" | "?":
                return AJUDA
            case "status":
                return (f"  Jira       {self.situacao}\n"
                        f"  Cards      {self.total} nesta sessão\n"
                        f"  Sessão     iniciada em {self.inicio:%d/%m/%Y às %H:%M:%S}, "
                        f"há {self._duracao()}\n"
                        f"  Log        {self.arquivo_log.name}")
            case "testar":
                self._testar()
                return "Popup de exemplo enviado."
            case "cards":
                if not self.cards:
                    return "Nenhum card nesta sessão."
                return "\n".join(f"  {i:>2}  {c.quando:%d/%m %H:%M}  {c.titulo}"
                                 for i, c in enumerate(self.cards, 1))
            case "abrir":
                if not arg.isdecimal() or not 1 <= int(arg) <= len(self.cards):
                    return "Informe o número que aparece no comando cards. Exemplo: abrir 1"
                card = self.cards[int(arg) - 1]
                self.na_principal(lambda: self.popups.mostrar(card))
                return ""
            case "pausar" | "retomar":
                self.monitor.pausar(nome == "pausar")
                return ""
            case "config":
                self._abrir_config()
                return "Depois de salvar o arquivo, digite recarregar."
            case "recarregar":
                return self._recarregar()
            case "logs":
                self._abrir_logs()
                return ""
            case "nivel" | "nível":
                if arg.upper() not in registro.NIVEIS:
                    return f"Níveis: {', '.join(registro.NIVEIS).lower()}"
                self.transmissor.setLevel(arg.upper())
                return f"Mostrando eventos a partir de {arg.upper()}."
            case "encerrar":
                self.encerrar()
                return ""
        return f"Não conheço o comando {nome}. Digite ajuda para ver a lista."


def executar() -> int:
    # Antes de qualquer janela: nitidez em telas com escala acima de 100%
    ctypes.WinDLL("shcore").SetProcessDpiAwareness(1)
    try:
        daemon = Daemon()
    except ipc.JaEmExecucao:
        return 0
    daemon.executar()
    return 0
