"""Servidor da janela: entrega a interface e conversa com ela. Só atende este PC.

Qualquer página aberta no navegador consegue enviar pedidos para 127.0.0.1. Por isso:
a entrada exige um código de uso único, os pedidos exigem o cookie criado por ele, e o
endereço e a origem são conferidos em todos.
"""
from __future__ import annotations

import hmac
import json
import queue
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import parse_qs, urlsplit

from . import caminhos, registro, tema
from .conversa import ARQUIVO_DE_IMAGEM

log = registro.obter("servidor")

PEDIDO_MAX = 40_000_000  # cabem as imagens de uma mensagem
VALIDADE_DO_CODIGO = 60
ROTA = re.compile(r"(?:board|conversa)/\d{1,20}|ajustes|historico")
ARQUIVOS = {
    "/": (caminhos.UI / "index.html", "text/html; charset=utf-8"),
    "/estilo.css": (caminhos.UI / "estilo.css", "text/css; charset=utf-8"),
    "/abertura.js": (caminhos.UI / "abertura.js", "text/javascript; charset=utf-8"),
    "/app.js": (caminhos.UI / "app.js", "text/javascript; charset=utf-8"),
    "/logo.svg": (caminhos.ASSETS / "ikhnaie.svg", "image/svg+xml"),
    "/medalhao.svg": (caminhos.ASSETS / "medalhao.svg", "image/svg+xml"),
    "/icone.ico": (caminhos.ASSETS / "app.ico", "image/x-icon"),
}
# Nada de fora é carregado nem executado, mesmo que um card traga HTML
POLITICA = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
            "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Servidor:
    """`atender(pedido)` devolve a resposta; `ao_entrar()` devolve as mensagens iniciais."""

    def __init__(self, atender: Callable[[dict], dict],
                 ao_entrar: Callable[[], list[dict]]) -> None:
        self.atender, self.ao_entrar = atender, ao_entrar
        self._sessao = secrets.token_urlsafe(32)
        self._codigos: dict[str, float] = {}
        self._trava = threading.Lock()
        self._filas: list[queue.Queue] = []
        self._http = ThreadingHTTPServer(("127.0.0.1", 0), _Pedido)
        self._http.daemon_threads = True
        self._http.dono = self
        self.endereco = f"127.0.0.1:{self._http.server_port}"
        self.cookie = f"ikhnaie{self._http.server_port}"

    def iniciar(self) -> None:
        threading.Thread(target=self._http.serve_forever, name="servidor", daemon=True).start()

    def url(self, rota: str = "") -> str:
        codigo = secrets.token_urlsafe(24)
        with self._trava:
            self._codigos = {c: t for c, t in self._codigos.items() if t > time.monotonic()}
            self._codigos[codigo] = time.monotonic() + VALIDADE_DO_CODIGO
        return f"http://{self.endereco}/entrar?codigo={codigo}" + (f"&ir={rota}" if rota else "")

    def usar_codigo(self, codigo: str) -> bool:
        with self._trava:
            return self._codigos.pop(codigo, 0) > time.monotonic()

    def autorizado(self, valor: str) -> bool:
        return hmac.compare_digest(valor.encode(), self._sessao.encode())

    def publicar(self, msg: dict) -> None:
        with self._trava:
            for fila in list(self._filas):
                try:
                    fila.put_nowait(msg)
                except queue.Full:  # janela travada: ela reconecta e recebe tudo de novo
                    self._filas.remove(fila)
                    fila.abandonada = True

    def ouvir(self) -> queue.Queue:
        fila: queue.Queue = queue.Queue(maxsize=5000)
        fila.abandonada = False
        with self._trava:
            self._filas.append(fila)
        return fila

    def largar(self, fila: queue.Queue) -> None:
        with self._trava:
            if fila in self._filas:
                self._filas.remove(fila)


class _Pedido(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "Ikhnaie", ""

    def log_message(self, *_) -> None:
        pass  # o endereço de entrada traz o código

    @property
    def dono(self) -> Servidor:
        return self.server.dono

    def _responder(self, codigo: int, corpo: bytes = b"", tipo: str = "text/plain",
                   **extra: str) -> None:
        self.send_response(codigo)
        self._cabecalhos(tipo, **extra)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _cabecalhos(self, tipo: str, **extra: str) -> None:
        for nome, valor in {"Content-Type": tipo, "Content-Security-Policy": POLITICA,
                            "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
                            "Referrer-Policy": "no-referrer",
                            "Cross-Origin-Resource-Policy": "same-origin"}.items():
            self.send_header(nome, valor)
        for nome, valor in extra.items():
            self.send_header(nome.replace("_", "-"), valor)

    def _local(self) -> bool:
        """Barra nomes de fora apontados para 127.0.0.1 (DNS rebinding) e outras origens."""
        origem = self.headers.get("Origin")
        return (self.headers.get("Host") == self.dono.endereco
                and origem in (None, f"http://{self.dono.endereco}"))

    def _com_sessao(self) -> bool:
        for parte in (self.headers.get("Cookie") or "").split(";"):
            nome, _, valor = parte.strip().partition("=")
            if nome == self.dono.cookie:
                return self.dono.autorizado(valor)
        return False

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if not self._local():
            return self._responder(403)
        if url.path == "/entrar":
            q = parse_qs(url.query)
            if not self.dono.usar_codigo(q.get("codigo", [""])[0]):
                return self._responder(403, "Abra o Ikhnaie pelo ícone.".encode(),
                                       "text/plain; charset=utf-8")
            rota = q.get("ir", [""])[0]
            return self._responder(
                303, Location="/" + (f"#{rota}" if ROTA.fullmatch(rota) else ""),
                Set_Cookie=f"{self.dono.cookie}={self.dono._sessao}; HttpOnly; "
                           "SameSite=Strict; Path=/")
        if not self._com_sessao():
            return self._responder(403, "Abra o Ikhnaie pelo ícone.".encode(),
                                   "text/plain; charset=utf-8")
        if url.path == "/eventos":
            return self._eventos()
        if url.path in ARQUIVOS:
            arquivo, tipo = ARQUIVOS[url.path]
            corpo = arquivo.read_bytes()
            if url.path == "/":  # já na cor certa: o daemon só informa o tema depois
                corpo = corpo.replace(b'data-tema="claro"', f'data-tema="{tema.em_uso()}"'.encode())
            return self._responder(200, corpo, tipo)
        pasta, _, nome = url.path.rpartition("/")
        if pasta == "/imagem" and (m := ARQUIVO_DE_IMAGEM.fullmatch(nome)):
            try:
                dados = (caminhos.CONVERSAS / nome).read_bytes()
            except OSError:
                return self._responder(404)
            return self._responder(200, dados, "image/png" if m[1] == "png" else "image/jpeg")
        self._responder(404)

    def do_POST(self) -> None:
        tamanho = self.headers.get("Content-Length", "")
        if (not self._local() or not self._com_sessao() or self.path != "/pedir"
                or self.headers.get("Content-Type") != "application/json"
                or not tamanho.isdecimal() or int(tamanho) > PEDIDO_MAX):
            self.close_connection = True  # o corpo não foi lido
            return self._responder(403)
        try:
            pedido = json.loads(self.rfile.read(int(tamanho)))
            if not isinstance(pedido, dict):
                raise ValueError
        except ValueError:
            return self._responder(400)
        try:
            resposta = self.dono.atender(pedido)
        except Exception:
            log.exception("Falha ao executar o pedido %r", pedido.get("cmd"))
            resposta = {"erro": True, "texto": "O pedido falhou. Detalhes no log da sessão."}
        self._responder(200, json.dumps(resposta, ensure_ascii=False).encode(),
                        "application/json; charset=utf-8")

    def _eventos(self) -> None:
        self.close_connection = True
        self.send_response(200)
        self._cabecalhos("text/event-stream; charset=utf-8", Connection="close")
        self.end_headers()
        fila = self.dono.ouvir()
        try:
            for msg in self.dono.ao_entrar():
                self._evento(msg)
            while not fila.abandonada:
                try:
                    self._evento(fila.get(timeout=15))
                except queue.Empty:
                    self.wfile.write(b": vivo\n\n")  # descobre se a janela fechou
        except OSError:
            pass
        finally:
            self.dono.largar(fila)

    def _evento(self, msg: dict) -> None:
        self.wfile.write(f"data: {json.dumps(msg, ensure_ascii=False)}\n\n".encode())
        self.wfile.flush()
