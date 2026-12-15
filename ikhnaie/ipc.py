"""Conversa entre o daemon e os consoles: JSON por um named pipe local.

O pipe exige uma chave aleatória gravada em data/ipc.key. As mensagens são JSON
(e não pickle) para que receber dados nunca execute código.
"""
from __future__ import annotations

import hashlib
import json
import queue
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


class Cliente:
    """Lado do daemon de um console conectado. Nunca bloqueia quem publica."""

    def __init__(self, canal: Canal) -> None:
        self.canal = canal
        self.interativo = False
        self._fila: queue.Queue[dict | None] = queue.Queue(maxsize=1000)
        threading.Thread(target=self._escrever, name="ipc-escrita", daemon=True).start()

    def enviar(self, msg: dict | None) -> None:
        try:
            self._fila.put_nowait(msg)
        except queue.Full:
            pass  # console travado: perde eventos na tela, mas o log em arquivo é completo

    def _escrever(self) -> None:
        while (msg := self._fila.get()) is not None:
            try:
                self.canal.enviar(msg)
            except (OSError, ValueError):
                return


class Servidor:
    def __init__(self, atender: Callable[[Cliente, dict], None]) -> None:
        self._atender = atender
        self._trava = threading.Lock()
        self._clientes: list[Cliente] = []
        chave = _chave(criar=True)
        try:
            self._listener = Listener(ENDERECO, "AF_PIPE", authkey=chave)
        except PermissionError:
            raise JaEmExecucao from None

    def iniciar(self) -> None:
        threading.Thread(target=self._aceitar, name="ipc", daemon=True).start()

    @property
    def consoles(self) -> list[Cliente]:
        with self._trava:
            return [c for c in self._clientes if c.interativo]

    def publicar(self, msg: dict) -> None:
        for c in self.consoles:
            c.enviar(msg)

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
        cliente = Cliente(Canal(conexao))
        with self._trava:
            self._clientes.append(cliente)
        try:
            while True:
                msg = cliente.canal.receber()
                try:
                    self._atender(cliente, msg)
                except Exception:
                    log.exception("Falha ao executar o comando %r", msg.get("cmd"))
                    cliente.enviar({"tipo": "resposta",
                                    "erro": True,
                                    "texto": "O comando falhou. Detalhes no log da sessão."})
        except (EOFError, OSError, ValueError):
            pass  # console fechado
        finally:
            with self._trava:
                self._clientes.remove(cliente)
            cliente.enviar(None)
            cliente.canal.fechar()
