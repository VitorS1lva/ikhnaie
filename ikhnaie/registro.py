"""Logs por sessão. Uma sessão = uma execução do daemon."""
from __future__ import annotations

import logging
import re
import sys
import threading
from datetime import datetime
from pathlib import Path

from . import caminhos

TRACE = 5
NIVEIS = ("TRACE", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
logging.addLevelName(TRACE, "TRACE")

_SEGREDO = re.compile(r"\bATATT[\w=-]+")  # tokens de API da Atlassian


def obter(nome: str) -> logging.Logger:
    return logging.getLogger(f"ikhnaie.{nome}")


def ocultar_segredos(texto: str) -> str:
    return _SEGREDO.sub("ATATT***", texto)


def no_historico(texto: str, card=None, tipo: str = "", sistema: str = "") -> dict:
    """Para o `extra` do log: como o evento aparece no histórico, e de qual card ele é."""
    dados = {"texto": texto, "sistema": sistema}
    if card:
        dados |= {"tipo": "card", "card_id": card.id, "card": card.chave, "titulo": card.resumo}
    if tipo:
        dados["tipo"] = tipo
    return {"historico": dados}


def definir_nivel(nivel: str) -> None:
    """Só do arquivo: o histórico recebe os eventos mesmo com um log mais enxuto."""
    for saida in logging.getLogger("ikhnaie").handlers:
        if isinstance(saida, logging.FileHandler):
            saida.setLevel(nivel)


class Formatador(logging.Formatter):
    def __init__(self) -> None:
        super().__init__("%(asctime)s.%(msecs)03d | %(levelname)-8s | %(area)-8s | %(message)s",
                         "%d/%m/%Y %H:%M:%S")

    def format(self, record: logging.LogRecord) -> str:
        record.area = record.name.removeprefix("ikhnaie.")
        return ocultar_segredos(super().format(record))


def nome_do_arquivo(inicio: datetime) -> str:
    return f"[LOG] Sessão {inicio:%d-%m-%Y_%H-%M-%S}.log"


def iniciar(inicio: datetime, pasta: Path = caminhos.LOGS) -> Path:
    """Abre o log da sessão e passa a registrar também exceções não tratadas."""
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / nome_do_arquivo(inicio)
    saida = logging.FileHandler(arquivo, encoding="utf-8")
    saida.setFormatter(Formatador())
    raiz = logging.getLogger("ikhnaie")
    raiz.setLevel(TRACE)
    raiz.propagate = False
    raiz.addHandler(saida)

    log = obter("daemon")

    def excecao(tipo, valor, tb, origem="principal"):
        log.critical("Exceção não tratada (%s)", origem, exc_info=(tipo, valor, tb))

    sys.excepthook = excecao
    threading.excepthook = lambda a: excecao(
        a.exc_type, a.exc_value, a.exc_traceback, a.thread.name if a.thread else "thread")
    return arquivo
