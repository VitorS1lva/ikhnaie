"""A conversa de um card com o Claude: mensagens, perguntas pendentes e histórico em disco.

O fluxo (`resolver.py`) escreve aqui e espera respostas; a janela só mostra e responde.
"""
from __future__ import annotations

import base64
import binascii
import json
import os
import queue
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Callable

from . import caminhos, registro
from .card import limpar
from .claude import Freio

log = registro.obter("conversa")

INTERVALO_DO_TEXTO = 0.08  # o Claude escreve mais rápido do que vale a pena redesenhar


IMAGENS_MAX, IMAGEM_MAX = 5, 5_000_000  # o limite de tamanho é o do Claude
ARQUIVO_DE_IMAGEM = re.compile(r"\d{1,20}-[0-9a-f]{16}\.(png|jpg)")


def _ler_imagens(dados: object) -> list[tuple[str, bytes]] | None:
    """Confere pelo conteúdo, e não pelo que a janela diz. None se algo não servir."""
    if not isinstance(dados, list) or len(dados) > IMAGENS_MAX:
        return None
    imagens = []
    for d in dados:
        try:
            b = base64.b64decode(d, validate=True)
        except (binascii.Error, TypeError, ValueError):
            return None
        tipo = ("png" if b.startswith(b"\x89PNG\r\n\x1a\n")
                else "jpg" if b.startswith(b"\xff\xd8\xff") else "")
        if not tipo or len(b) > IMAGEM_MAX:
            return None
        imagens.append((tipo, b))
    return imagens


class Cancelado(Exception):
    """Quem usa encerrou a conversa."""


def botao(id_: str, texto: str, estilo: str = "") -> dict:
    """`estilo`: "principal", "perigo" ou vazio."""
    return {"id": id_, "texto": texto, "estilo": estilo}


class Conversa:
    def __init__(self, id_: str, chave: str, titulo: str,
                 publicar: Callable[[dict], None] = lambda m: None,
                 pasta: Path | None = None,
                 registrar: Callable[[Conversa, dict], None] = lambda c, i: None) -> None:
        self.id, self.chave, self.titulo = id_, chave, titulo
        self._registrar = registrar  # recebe cada item pronto, para o histórico
        self._publicar, self._pasta = publicar, pasta
        self.itens: list[dict] = []
        self.estado = "encerrada"  # ou "trabalhando", "aguardando"
        self.pendente: dict | None = None
        self.sessao = ""  # conversa do Claude Code, para continuar de onde parou
        self.pastas: list[str] = []  # contexto escolhido por quem usa, só para leitura
        self.medida: dict = {}  # quanto da memória do Claude esta conversa ocupa
        self.quando = time.time()
        self.freio = Freio()
        self._respostas: queue.Queue = queue.Queue()
        self._trava = threading.RLock()
        self._pergunta = 0
        self._versao = 0  # a janela ignora o que for mais antigo do que já tem
        self._ultimo_texto = 0.0

    # --- disco ---

    def guardar(self) -> None:
        if not self._pasta:
            return
        dados = {"id": self.id, "chave": self.chave, "titulo": self.titulo, "itens": self.itens,
                 "sessao": self.sessao, "quando": self.quando, "estado": self.estado,
                 "pastas": self.pastas, "medida": self.medida}
        try:
            self._pasta.mkdir(parents=True, exist_ok=True)
            temp = self._pasta / f"{self.id}.tmp"
            temp.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
            os.replace(temp, self._pasta / f"{self.id}.json")
        except OSError as e:
            log.warning("Não consegui guardar a conversa de %s: %s", self.chave, e)

    @classmethod
    def ler(cls, arquivo: Path, publicar: Callable[[dict], None]) -> Conversa:
        d = json.loads(arquivo.read_text(encoding="utf-8"))
        c = cls(str(d["id"]), d["chave"], d["titulo"], publicar, arquivo.parent)
        c.itens, c.sessao, c.quando = d["itens"], d["sessao"], d["quando"]
        c.pastas, c.medida = d.get("pastas", []), d.get("medida", {})
        if d["estado"] != "encerrada":  # o Ikhnaie fechou no meio
            for item in c.itens:
                item.pop("andando", None)
            c.nota("O Ikhnaie foi fechado durante esta conversa. O que já tinha sido alterado "
                   "continua guardado na cópia.", "erro")
            c.guardar()
        return c

    # --- para a janela ---

    def resumo(self) -> dict:
        return {"id": self.id, "chave": self.chave, "titulo": self.titulo,
                "estado": self.estado, "quando": self.quando, "pastas": list(self.pastas),
                "medida": self.medida}

    def completa(self) -> dict:
        with self._trava:
            # Cópia: a resposta é montada em outra thread enquanto a conversa anda
            return self.resumo() | {"itens": json.loads(json.dumps(self.itens)),
                                    "pendente": self.pendente, "versao": self._versao}

    def _avisar_estado(self) -> None:
        self._versao += 1
        self._publicar({"tipo": "conversa", **self.resumo(), "pendente": self.pendente,
                        "versao": self._versao})

    def _item(self, n: int) -> None:
        item = json.loads(json.dumps(self.itens[n]))
        self._versao += 1
        self._publicar({"tipo": "item", "id": self.id, "n": n, "item": item,
                        "versao": self._versao})

    def responder(self, pergunta: object, resposta: dict) -> bool:
        """Chamado pela janela. Recusa resposta a uma pergunta que já passou."""
        with self._trava:
            p = self.pendente
            if not p or p["n"] != pergunta:
                return False
            if "botao" in resposta:
                if resposta["botao"] not in [b["id"] for b in p["botoes"]]:
                    return False
            else:
                imagens = _ler_imagens(resposta.get("imagens") or [])
                if imagens is None or not p["texto"] or not (
                        imagens or str(resposta.get("texto") or "").strip()):
                    return False
                resposta = {"texto": resposta.get("texto"),
                            "imagens": self._guardar_imagens(imagens)}
            self.pendente = None
            self._respostas.put(resposta)
            return True

    def _guardar_imagens(self, imagens: list[tuple[str, bytes]]) -> list[Path]:
        if not imagens or not self._pasta:
            return []
        self._pasta.mkdir(parents=True, exist_ok=True)
        arquivos = []
        for tipo, dados in imagens:
            arquivos.append(self._pasta / f"{self.id}-{secrets.token_hex(8)}.{tipo}")
            arquivos[-1].write_bytes(dados)
        return arquivos

    def juntar_pasta(self, pasta: str) -> None:
        with self._trava:
            if pasta not in self.pastas:
                self.pastas.append(pasta)
            self._avisar_estado()
            self.guardar()

    def tirar_pasta(self, pasta: str) -> None:
        with self._trava:
            self.pastas = [p for p in self.pastas if p != pasta]
            self._avisar_estado()
            self.guardar()

    def parar(self) -> None:
        """Interrompe o Claude. A conversa continua e pergunta o que fazer."""
        self.freio.parar()

    def abandonar(self) -> None:
        """O Ikhnaie está fechando."""
        with self._trava:  # não no meio de uma gravação
            self._pasta = None  # fica em disco como interrompida, e não como encerrada
        self.freio.parar()
        self._respostas.put(None)

    # --- para o fluxo ---

    def mudar(self, estado: str) -> None:
        with self._trava:
            self.estado = estado
            self.quando = time.time()
            self._avisar_estado()
            self.guardar()

    def acrescentar(self, item: dict) -> None:
        with self._trava:
            self._fechar_anterior()
            self.itens.append(item)
            self._item(len(self.itens) - 1)
            self.guardar()
            if not item.get("andando"):
                self._registrar(self, item)

    def usuario(self, texto: str, imagens: list[Path] = ()) -> None:
        self.acrescentar({"tipo": "usuario", "texto": limpar(texto),
                          "imagens": [i.name for i in imagens]})

    def medir(self, uso: dict) -> None:
        """`conversa` é só desta; o resto vale para a assinatura toda."""
        uso = dict(uso)
        if conversa := uso.pop("conversa", None):
            with self._trava:
                self.medida = conversa
                self._avisar_estado()
        if uso:
            self._publicar({"tipo": "uso", **uso})

    def nota(self, texto: str, nivel: str = "", links: list[tuple[str, str]] = ()) -> None:
        self.acrescentar({"tipo": "nota", "texto": limpar(texto), "nivel": nivel,
                          "links": [list(li) for li in links]})

    def falar(self, texto: str, pronto: bool = True) -> None:
        """Texto do Claude. Com `pronto=False`, a mesma mensagem ainda vai crescer."""
        texto = limpar(texto)
        with self._trava:
            ultimo = self.itens[-1] if self.itens else {}
            if ultimo.get("tipo") == "claude" and ultimo.get("andando"):
                ultimo["texto"] = texto
            elif texto.strip():
                self._fechar_anterior()
                ultimo = {"tipo": "claude", "texto": texto, "andando": True}
                self.itens.append(ultimo)
            else:
                return
            if pronto:
                ultimo.pop("andando", None)
                self.guardar()
                self._registrar(self, ultimo)
            elif time.monotonic() - self._ultimo_texto < INTERVALO_DO_TEXTO:
                return
            self._ultimo_texto = time.monotonic()
            self._item(len(self.itens) - 1)

    def passo(self, texto: str, titulo: str = "Lendo o código") -> None:
        """Uma linha de andamento. Linhas seguidas formam um grupo que pode ser recolhido."""
        texto = limpar(texto)[:200]
        with self._trava:
            ultimo = self.itens[-1] if self.itens else {}
            if (ultimo.get("tipo") == "passos" and ultimo.get("andando")
                    and ultimo["titulo"] == titulo):
                ultimo["passos"].append(texto)
                self._item(len(self.itens) - 1)
            else:
                self.acrescentar({"tipo": "passos", "titulo": titulo, "andando": True,
                                  "passos": [texto]})

    def _fechar_anterior(self) -> None:
        with self._trava:
            if self.itens and self.itens[-1].pop("andando", None):
                self._item(len(self.itens) - 1)
                self._registrar(self, self.itens[-1])

    def perguntar(self, botoes: list[dict], texto: str = "", campos: list[dict] = (),
                  titulo: str = "") -> dict:
        """Espera quem usa. Devolve {"botao": id, "campos": {...}} ou
        {"texto": "...", "imagens": [arquivos]}.

        `titulo` é a pergunta em si, que entra na conversa. `texto` é a dica da caixa de
        mensagem; vazio = só os botões valem.
        """
        with self._trava:
            if titulo:
                self.falar(titulo)
            self._fechar_anterior()
            self._pergunta += 1
            self.pendente = {"n": self._pergunta, "botoes": botoes, "texto": texto,
                             "campos": list(campos)}
            self.mudar("aguardando")
        r = self._respostas.get()
        if r is None:
            raise Cancelado
        self.freio = Freio()
        if "botao" not in r:
            r = {"texto": limpar(r["texto"]).strip(), "imagens": r["imagens"]}
            self.usuario(r["texto"], r["imagens"])
        else:
            escolhido = next(b for b in botoes if b["id"] == r["botao"])
            valores = r.get("campos") if isinstance(r.get("campos"), dict) else {}
            r = {"botao": r["botao"], "campos": {
                c["id"]: limpar(valores.get(c["id"])).strip() for c in campos}}
            linhas = [f"{c['rotulo']}: {r['campos'][c['id']]}" for c in campos
                      if r["campos"][c["id"]] and escolhido["estilo"] == "principal"]
            self.usuario("\n".join([escolhido["texto"], *linhas]))
        self.mudar("trabalhando")
        return r

    def encerrar(self) -> None:
        with self._trava:
            self._fechar_anterior()
            self.pendente = None
            self.mudar("encerrada")


class Conversas:
    """Todas as conversas, uma por card."""

    def __init__(self, publicar: Callable[[dict], None],
                 pasta: Path = caminhos.CONVERSAS,
                 registrar: Callable[[Conversa, dict], None] = lambda c, i: None) -> None:
        self._publicar, self._pasta, self._registrar = publicar, pasta, registrar
        self._trava = threading.Lock()
        self._todas: dict[str, Conversa] = {}
        for arquivo in pasta.glob("*.json") if pasta.is_dir() else ():
            try:
                c = Conversa.ler(arquivo, publicar)
                c._registrar = registrar
                self._todas[c.id] = c
            except (OSError, ValueError, KeyError, TypeError):
                log.warning("Conversa ilegível: %s", arquivo.name)

    def obter(self, id_: str) -> Conversa | None:
        return self._todas.get(id_)

    def resumos(self) -> list[dict]:
        return [c.resumo() for c in sorted(list(self._todas.values()), key=lambda c: -c.quando)]

    @property
    def ativas(self) -> list[Conversa]:
        return [c for c in list(self._todas.values()) if c.estado != "encerrada"]

    def iniciar(self, id_: str, chave: str, titulo: str,
                fluxo: Callable[[Conversa], None]) -> Conversa:
        """Começa a conversa do card, ou devolve a que já está em andamento."""
        with self._trava:
            c = self._todas.get(id_)
            if c and c.estado != "encerrada":
                return c
            if not c:
                c = self._todas[id_] = Conversa(id_, chave, titulo, self._publicar, self._pasta,
                                                 self._registrar)
            c.freio = Freio()
            c._respostas = queue.Queue()
            c.mudar("trabalhando")

        def rodar():
            try:
                fluxo(c)
            except Cancelado:
                pass
            except Exception as e:
                log.exception("Falha na conversa de %s", chave)
                c.nota(f"Erro inesperado ({type(e).__name__}). Detalhes no log da sessão.",
                       "erro")
            finally:
                c.encerrar()
        threading.Thread(target=rodar, name=f"conversa-{chave}", daemon=True).start()
        return c

    def apagar(self, id_: str) -> bool:
        """Só o histórico. Uma cópia de trabalho guardada continua no lugar."""
        with self._trava:
            c = self._todas.get(id_)
            if not c or c.estado != "encerrada":
                return False
            del self._todas[id_]
            for arquivo in [self._pasta / f"{id_}.json", *self._pasta.glob(f"{id_}-*")]:
                arquivo.unlink(missing_ok=True)
        self._publicar({"tipo": "conversas", "conversas": self.resumos()})
        return True

    def abandonar(self) -> None:
        for c in self.ativas:
            c.abandonar()
