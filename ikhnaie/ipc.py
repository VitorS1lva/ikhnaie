"""Recados de outros processos ao daemon (Ikhnaie.bat, notificações): JSON por um named pipe.

O pipe exige uma chave aleatória gravada em data/ipc.key. As mensagens são JSON
(e não pickle) para que receber dados nunca execute código.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import threading
from multiprocessing import AuthenticationError
from multiprocessing.connection import Client, Connection, Listener
from typing import Callable

from . import caminhos, registro

log = registro.obter("ipc")
ENDERECO = r"\\.\pipe\ikhnaie-" + hashlib.sha256(
    str(caminhos.RAIZ).lower().encode()).hexdigest()[:16]


class JaEmExecucao(Exception):
    """Outro daemon desta mesma pasta já está no ar."""


def _chave(criar: bool) -> bytes:
    if criar and not caminhos.CHAVE_IPC.exists():
        caminhos.DADOS.mkdir(parents=True, exist_ok=True)
        caminhos.CHAVE_IPC.write_text(secrets.token_hex(32), encoding="ascii")
    return caminhos.CHAVE_IPC.read_bytes()


class Canal:
    """Uma conexão que troca dicionários."""

    def __init__(self, conexao) -> None:
        self._c = conexao

    def enviar(self, msg: dict) -> None:
        self._c.send_bytes(json.dumps(msg, ensure_ascii=False).encode())

    def receber(self) -> dict:
        return json.loads(self._c.recv_bytes())

    def fechar(self) -> None:
        self._c.close()


def conectar() -> Canal:
    """Conecta ao daemon. Levanta OSError se ele não estiver rodando."""
    return Canal(Client(ENDERECO, "AF_PIPE", authkey=_chave(criar=False)))


class Servidor:
    def __init__(self, atender: Callable[[Canal, dict], None]) -> None:
        self._atender = atender
        chave = _chave(criar=True)
        try:
            self._listener = Listener(ENDERECO, "AF_PIPE", authkey=chave)
        except PermissionError:
            raise JaEmExecucao from None

    def iniciar(self) -> None:
        threading.Thread(target=self._aceitar, name="ipc", daemon=True).start()

    def _aceitar(self) -> None:
        while True:
            try:
                conexao = self._listener.accept()
            except (AuthenticationError, EOFError, OSError) as e:
                log.warning("Conexão local recusada: %s", type(e).__name__)
                threading.Event().wait(0.2)
                continue
            threading.Thread(target=self._ler, args=(conexao,), name="ipc-leitura",
                             daemon=True).start()

    def _ler(self, conexao: Connection) -> None:
        canal = Canal(conexao)
        try:
            while True:
                msg = canal.receber()
                try:
                    self._atender(canal, msg)
                except OSError:
                    raise
                except Exception:
                    log.exception("Falha ao executar o comando %r", msg.get("cmd"))
                    canal.enviar({"erro": True})
        except (EOFError, OSError, ValueError):
            pass  # o outro lado terminou
        finally:
            canal.fechar()
