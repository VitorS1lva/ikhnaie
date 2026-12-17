"""Pedidos HTTP aos serviços configurados no .env. O código não conhece nenhum deles."""
from __future__ import annotations

import http.client
import http.cookiejar
import re
import urllib.error
import urllib.parse
import urllib.request

from .card import limpar

DETALHE_MAX = 300


class ErroServico(Exception):
    """O serviço recusou ou não respondeu. A mensagem é para quem usa, e não traz endereços."""


class SemRedirecionar(urllib.request.HTTPRedirectHandler):
    """O urllib repassaria as credenciais ao destino do redirecionamento."""

    def redirect_request(self, *args):
        return None


def endereco(chave: str, valor: str) -> str:
    """Só https, porque as credenciais vão para ele. http vale apenas neste PC, para testes."""
    valor = valor.rstrip("/")
    if not re.fullmatch(r"https://[\w.-]+(:\d+)?(/[\w./-]*)?|http://127\.0\.0\.1:\d+(/[\w./-]*)?",
                        valor):
        raise ValueError(f"{chave}: use um endereço completo, começando com https://")
    return valor


def caminho(chave: str, valor: str) -> str:
    if valor and (not valor.startswith("/") or re.search(r"\s", valor)):
        raise ValueError(f"{chave}: o caminho começa com / e não tem espaços")
    return valor


class Cliente:
    def __init__(self, base: str, cabecalhos: dict[str, str]) -> None:
        self._base, self._cabecalhos = base, cabecalhos
        self.cookies = http.cookiejar.CookieJar()
        self._http = urllib.request.build_opener(
            SemRedirecionar, urllib.request.HTTPCookieProcessor(self.cookies))

    def pedir(self, metodo: str, caminho: str, corpo: bytes | None = None, limite: float = 30,
              secreto: bool = False, destinos: tuple[str, ...] = (), **cabecalhos: str) -> str:
        """Devolve o corpo da resposta. Nunca repete: uma escrita poderia sair em dobro.

        secreto: o pedido leva a senha, e a resposta de erro pode repeti-la.
        destinos: caminhos para onde o serviço pode redirecionar. Nenhum é aberto aqui.
        """
        req = urllib.request.Request(
            self._base + caminho, data=corpo, method=metodo,
            headers=self._cabecalhos | {k.replace("_", "-"): v for k, v in cabecalhos.items()})
        try:
            with self._http.open(req, timeout=limite) as r:
                return r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")
        except urllib.error.HTTPError as e:
            with e:
                try:
                    detalhe = limpar(e.read(5000).decode("utf-8", "replace")).strip()
                except OSError:
                    detalhe = ""
                if e.code == 403 and re.search(r'error[ _]code"?:\s*1\d{3}\b', detalhe):
                    raise ErroServico("A proteção do site (Cloudflare) bloqueou o Ikhnaie antes "
                                      "de conferir a conta. Quem administra o site precisa "
                                      "liberar o acesso.") from None
                if e.code in (401, 403):
                    raise ErroServico("O serviço recusou o acesso. Confira as credenciais no "
                                      ".env.") from None
                if 300 <= e.code < 400:
                    destino = urllib.parse.urljoin(self._base + caminho,
                                                   e.headers.get("Location", ""))
                    if destino in {self._base + d for d in destinos}:
                        return ""
                    raise ErroServico("O serviço mandou para outra página. As credenciais podem "
                                      "estar erradas ou vencidas.") from None
                if secreto or detalhe.startswith("<"):
                    detalhe = ""  # página de erro: só atrapalharia
                raise ErroServico(f"O serviço respondeu com erro {e.code}." + (
                    f" {detalhe[:DETALHE_MAX]}" if detalhe else "")) from None
        except (OSError, ValueError, http.client.HTTPException):
            raise ErroServico("O serviço não respondeu." + (
                "" if metodo == "GET" else " Confira se a mudança foi feita antes de repetir.")
            ) from None
