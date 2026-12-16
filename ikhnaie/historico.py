"""O que aconteceu em cada sessão, em um banco SQLite local que pode ser pesquisado.

Recebe os eventos pelo log (nível INFO ou maior) e as mensagens das conversas pelo daemon.
"""
from __future__ import annotations

import logging
import sqlite3
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import caminhos, registro
from .card import Card, cor_da_prioridade, limpar

log = registro.obter("historico")

TIPOS = ("card", "claude", "erro", "programa")
PAGINA = 100
_COLUNAS = ("sessao", "quando", "tipo", "autor", "card_id", "card", "titulo", "sistema", "texto")
_ESQUEMA = """
CREATE TABLE IF NOT EXISTS evento (
    id INTEGER PRIMARY KEY, sessao INTEGER NOT NULL, quando REAL NOT NULL, tipo TEXT NOT NULL,
    autor TEXT NOT NULL, card_id TEXT NOT NULL, card TEXT NOT NULL, titulo TEXT NOT NULL,
    sistema TEXT NOT NULL, texto TEXT NOT NULL, busca TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS evento_sessao ON evento (sessao);
CREATE INDEX IF NOT EXISTS evento_card ON evento (card_id);
"""


def normalizar(texto: str) -> str:
    """Sem acentos nem maiúsculas, para a pesquisa não depender deles."""
    return "".join(c for c in unicodedata.normalize("NFD", texto.casefold())
                   if not unicodedata.combining(c))


def descrever(card: Card) -> str:
    """Prioridade e dono, do jeito que o card estava naquele momento."""
    prioridade = dict(card.campos).get("Prioridade", "")
    if prioridade and cor_da_prioridade(prioridade) == "azul":
        prioridade = f"prioridade {prioridade}"
    dono = "com você" if card.meu else card.responsavel or "sem responsável"
    return ", ".join(filter(None, (prioridade, dono)))


class Historico(logging.Handler):
    """Uma sessão é identificada pelo momento em que começou. Pode ser usado de várias threads."""

    def __init__(self, inicio: datetime, publicar: Callable[[dict], None] = lambda m: None,
                 arquivo: Path = caminhos.HISTORICO) -> None:
        super().__init__(logging.INFO)
        self.sessao = int(inicio.timestamp())
        self._publicar, self._arquivo = publicar, arquivo
        self._trava = threading.RLock()
        self._ultimo: tuple = ()
        self._falhou = False
        self._banco = self._abrir()
        self._conhecidos = {i for i, in self._banco.execute(
            "SELECT DISTINCT card_id FROM evento WHERE tipo = 'card'")}

    def _abrir(self) -> sqlite3.Connection:
        try:
            self._arquivo.parent.mkdir(parents=True, exist_ok=True)
            return self._conectar(str(self._arquivo))
        except (sqlite3.Error, OSError) as e:
            log.error("Não consegui abrir o histórico: %s", e)
        try:
            # Guardado, e não apagado: pode ser recuperável
            self._arquivo.replace(self._arquivo.with_name(f"historico-ilegivel-{self.sessao}.db"))
            return self._conectar(str(self._arquivo))
        except (sqlite3.Error, OSError) as e:
            log.error("O histórico desta sessão não será guardado: %s", e)
            return self._conectar(":memory:")

    @staticmethod
    def _conectar(endereco: str) -> sqlite3.Connection:
        banco = sqlite3.connect(endereco, check_same_thread=False, isolation_level=None)
        try:
            banco.execute("PRAGMA synchronous = NORMAL")
            banco.execute("PRAGMA secure_delete = ON")  # o que for apagado some do arquivo
            banco.executescript(_ESQUEMA)
            banco.execute("SELECT busca FROM evento LIMIT 1")
        except sqlite3.Error:
            banco.close()  # o Windows não deixa renomear um arquivo aberto
            raise
        return banco

    # --- gravação ---

    def emit(self, r: logging.LogRecord) -> None:
        dados = {"tipo": "erro" if r.levelno >= logging.WARNING else "programa",
                 "texto": r.getMessage(), **getattr(r, "historico", {})}
        self.registrar(quando=r.created, **dados)

    def registrar(self, texto: str, tipo: str, card_id: str = "", card: str = "",
                  titulo: str = "", sistema: str = "", autor: str = "",
                  quando: float | None = None) -> None:
        texto = registro.ocultar_segredos(limpar(texto)).strip()
        evento = {"sessao": self.sessao, "quando": quando or time.time(), "tipo": tipo,
                  "autor": autor, "card_id": card_id, "card": card, "titulo": titulo,
                  "sistema": sistema, "texto": texto}
        with self._trava:
            atual = tuple(v for k, v in evento.items() if k != "quando")
            if not texto or atual == self._ultimo:
                return  # sem internet, por exemplo, o mesmo erro se repete por horas
            self._ultimo = atual
            if tipo == "card" and card_id:
                self._conhecidos.add(card_id)
            busca, falha = normalizar(" ".join((card, titulo, sistema, texto))), None
            try:
                evento["id"] = self._banco.execute(
                    f"INSERT INTO evento ({', '.join(_COLUNAS)}, busca) "
                    f"VALUES ({'?, ' * len(_COLUNAS)}?)",
                    (*(evento[c] for c in _COLUNAS), busca)).lastrowid
            except sqlite3.Error as e:
                falha = e
            avisar, self._falhou = falha and not self._falhou, bool(falha)
        if avisar:  # fora da trava: o próprio aviso passa por aqui, vindo de outra
            log.error("Não consegui gravar no histórico: %s", falha)
        if falha:
            return
        self._publicar({"tipo": "evento", "evento": evento})

    def conhecer(self, cards: list[Card]) -> None:
        """Os cards que já estavam no board não geram aviso, mas precisam ser encontrados."""
        for c in cards:
            if c.id and c.id not in self._conhecidos:
                self.registrar(tipo="card", card_id=c.id, card=c.chave, titulo=c.resumo,
                               texto=f"Já estava em {c.origem}: {descrever(c)}")

    # --- consulta ---

    def consultar(self, busca: str = "", tipo: str = "", antes: int = 0,
                  todas: bool = False) -> dict:
        """Uma página, do mais novo para o mais antigo. Sem busca, só a sessão atual."""
        onde, valores = ["1"], []
        for palavra in normalizar(busca).split():
            onde.append("instr(busca, ?)")
            valores.append(palavra)
        if not valores and not todas:
            onde.append("sessao = ?")
            valores.append(self.sessao)
        if tipo in TIPOS:
            onde.append("tipo = ?")
            valores.append(tipo)
        if antes:
            onde.append("id < ?")
            valores.append(antes)
        with self._trava:
            linhas = self._banco.execute(
                f"SELECT id, {', '.join(_COLUNAS)} FROM evento WHERE {' AND '.join(onde)} "
                "ORDER BY id DESC LIMIT ?", (*valores, PAGINA + 1)).fetchall()
        return {"eventos": [dict(zip(("id", *_COLUNAS), li)) for li in linhas[:PAGINA]],
                "mais": len(linhas) > PAGINA, "sessao": self.sessao}

    def chave_do_card(self, evento: int) -> str:
        with self._trava:
            linha = self._banco.execute("SELECT card FROM evento WHERE id = ?",
                                        (evento,)).fetchone()
        return linha[0] if linha else ""

    def resumo(self) -> dict:
        with self._trava:
            total, inicio = self._banco.execute(
                "SELECT count(*), min(quando) FROM evento").fetchone()
        try:
            tamanho = self._arquivo.stat().st_size
        except OSError:
            tamanho = 0
        return {"total": total, "inicio": inicio, "tamanho": tamanho}

    # --- limpeza ---

    def apagar_antes(self, limite: datetime) -> int:
        with self._trava:
            n = self._banco.execute("DELETE FROM evento WHERE quando < ?",
                                    (limite.timestamp(),)).rowcount
            if n:
                self._banco.execute("VACUUM")  # sem isto o arquivo não diminui
        return n

    def esquecer_conversa(self, card_id: str) -> None:
        with self._trava:
            self._banco.execute("DELETE FROM evento WHERE card_id = ? AND autor != ''",
                                (card_id,))

    def close(self) -> None:
        """Chamado pelo `logging.shutdown`."""
        with self._trava:
            self._banco.close()
        super().close()
