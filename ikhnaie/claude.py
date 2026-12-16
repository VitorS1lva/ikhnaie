"""Usa o Claude Code instalado no PC, com a assinatura de quem está logado nele.

O texto do card vem de terceiros e pode tentar dar ordens ao Claude. Por isso ele roda
restrito: sem terminal, sem internet, sem MCP e preso às pastas do trabalho.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import signal
import subprocess
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable, Sequence

LEITURA = ("Read", "Glob", "Grep")
ESCRITA = (*LEITURA, "Edit", "Write")
SEGREDOS = ("Read(**/.env)", "Read(**/.env.*)", "Read(**/*.pem)", "Read(**/*.key)")


class ErroClaude(Exception):
    """Problema com mensagem pronta para o usuário."""


class Interrompido(Exception):
    """Quem usa mandou parar."""


class Freio:
    """Permite interromper um pedido a partir de outra thread."""

    def __init__(self) -> None:
        self._trava = threading.Lock()
        self._processo: subprocess.Popen | None = None
        self.acionado = False
        self.sessao = ""  # conhecida logo no início: dá para continuar mesmo após parar

    def vigiar(self, processo: subprocess.Popen | None) -> None:
        with self._trava:
            self._processo = processo
            if processo and self.acionado:
                processo.kill()

    def parar(self) -> None:
        with self._trava:
            self.acionado = True
            if self._processo and self._processo.poll() is None:
                self._processo.kill()


def _executavel() -> str:
    local = Path.home() / ".local" / "bin" / "claude.exe"
    achado = shutil.which("claude") or (str(local) if local.is_file() else None)
    if not achado:
        raise ErroClaude("o Claude Code não está instalado: https://claude.com/claude-code")
    return achado


def _ambiente() -> dict[str, str]:
    """Sem chaves de API: com uma delas o uso seria cobrado à parte, fora da assinatura."""
    return {k: v for k, v in os.environ.items()
            if k.upper() == "CLAUDE_CONFIG_DIR"
            or not k.upper().startswith(("ANTHROPIC_", "CLAUDE"))}


def conferir_login() -> None:
    r = subprocess.run([_executavel(), "auth", "status"], env=_ambiente(), capture_output=True,
                       text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        logado = json.loads(r.stdout).get("loggedIn")
    except ValueError:
        return  # formato mudou: se não houver login, o próprio pedido vai dizer
    if not logado:
        raise ErroClaude("você não está logado no Claude Code. Rode `claude auth login` e tente "
                         "de novo")


def _volta(texto: str) -> float:
    """"Dec 16, 6:29pm" em segundos, ou 0. O ano não vem: é o que deixa a data no futuro."""
    agora = datetime.now()
    for formato in ("%b %d, %I:%M%p", "%b %d, %I%p"):
        try:
            d = datetime.strptime(f"{agora.year} {texto}", f"%Y {formato}")
        except ValueError:
            continue
        return (d if (agora - d).days < 30 else d.replace(year=agora.year + 1)).timestamp()
    return 0


def consultar_uso() -> dict:
    """Uso da assinatura: {"sessao": {"uso": 0.37, "volta": segundos}, "semana": {...}}.

    O comando `/usage` é respondido pelo próprio Claude Code, sem gastar uso.
    """
    r = subprocess.run([_executavel(), "-p", "/usage", "--restricted", "--strict-mcp-config",
                        "--no-session-persistence", "--output-format", "json"],
                       cwd=Path.home(), env=_ambiente(), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=60,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    texto, uso = str(json.loads(r.stdout).get("result") or ""), {}
    for nome, rotulo in (("sessao", "Current session"), ("semana", r"Current week \(all models\)")):
        if m := re.search(rotulo + r": (\d+)% used(?: · resets ([^(\n]+))?", texto):
            uso[nome] = {"uso": int(m[1]) / 100, "volta": _volta((m[2] or "").strip())}
    return uso


def _medir(msg: dict) -> dict:
    """O que uma mensagem do Claude Code diz sobre o uso. Vazio se não disser nada."""
    if msg.get("type") == "rate_limit_event":
        janelas = (msg.get("rate_limit_info") or {}).get("unifiedWindows") or {}
        return {nome: {"uso": float(j["utilization"]), "volta": float(j.get("resetsAt") or 0)}
                for nome, chave in (("sessao", "five_hour"), ("semana", "seven_day"))
                if isinstance((j := janelas.get(chave) or {}).get("utilization"), (int, float))}
    voltas = (msg.get("usage") or {}).get("iterations") or []
    limites = [m.get("contextWindow") or 0 for m in (msg.get("modelUsage") or {}).values()]
    if msg.get("type") != "result" or not voltas or not any(limites):
        return {}
    ultima = voltas[-1]  # cada volta reenvia a conversa toda: a última é o tamanho atual
    return {"conversa": {"tokens": sum(ultima.get(c) or 0 for c in (
        "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
        "output_tokens")), "limite": max(limites)}}


def _mensagem(pedido: str, imagens: Sequence[Path]) -> str:
    """O pedido com as imagens, no formato de entrada stream-json."""
    partes = [{"type": "text", "text": pedido}]
    for arquivo in imagens:
        partes.append({"type": "image", "source": {
            "type": "base64", "data": base64.b64encode(arquivo.read_bytes()).decode(),
            "media_type": "image/png" if arquivo.suffix == ".png" else "image/jpeg"}})
    return json.dumps({"type": "user", "message": {"role": "user", "content": partes}}) + "\n"


def _so_leitura(pasta: Path) -> list[str]:
    caminho = pasta.as_posix()
    return [f"{f}(//{caminho[0].lower()}{caminho[2:].rstrip('/')}/**)" for f in ("Edit", "Write")]


def rodar(pedido: str, pastas: list[Path], ferramentas: tuple[str, ...],
          ao_usar: Callable[[str, str], None], ao_falar: Callable[[str, bool], None],
          freio: Freio, esquema: dict | None = None, sessao: str = "",
          imagens: Sequence[Path] = (), contexto: Sequence[Path] = (),
          ao_medir: Callable[[dict], None] = lambda _: None) -> tuple[str, dict, str]:
    """Faz um pedido e devolve (texto, dados do esquema, id da sessão).

    A primeira pasta é a de trabalho, e as de `contexto` são só para leitura.
    `ao_usar(ferramenta, alvo)` mostra o andamento, `ao_falar(texto, pronto)` recebe cada
    mensagem enquanto é escrita, e `ao_medir(uso)` recebe o uso da assinatura e da conversa.
    """
    comando = [_executavel(), "-p", "--restricted", "--strict-mcp-config",
               "--permission-prompts", "none", "--output-format", "stream-json", "--verbose",
               "--include-partial-messages",
               "--permission-mode", "acceptEdits" if "Edit" in ferramentas else "default",
               "--tools", ",".join(ferramentas), "--disallowedTools", *SEGREDOS,
               *(regra for p in contexto for regra in _so_leitura(p))]
    if outras := [*pastas[1:], *contexto]:
        comando += ["--add-dir", *map(str, outras)]
    if imagens:
        comando += ["--input-format", "stream-json"]
        pedido = _mensagem(pedido, imagens)
    if esquema:
        comando += ["--json-schema", json.dumps(esquema)]
    if sessao:
        comando += ["--resume", sessao]
    p = subprocess.Popen(comando, cwd=pastas[0], env=_ambiente(), stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace",
                         creationflags=subprocess.CREATE_NO_WINDOW)
    resultado, solto, parcial = None, "", ""
    freio.vigiar(p)
    try:
        p.stdin.write(pedido)  # pela entrada padrão: o texto do card nunca vira argumento
        p.stdin.close()
        for linha in p.stdout:
            try:
                msg = json.loads(linha)
            except ValueError:
                solto = linha.strip() or solto
                continue
            freio.sessao = msg.get("session_id") or freio.sessao
            if uso := _medir(msg):
                ao_medir(uso)
            if msg.get("type") == "stream_event":
                evento = msg.get("event") or {}
                if evento.get("type") == "content_block_start":
                    parcial = ""
                elif (evento.get("delta") or {}).get("type") == "text_delta":
                    parcial += evento["delta"]["text"]
                    ao_falar(parcial, False)
            elif msg.get("type") == "assistant":
                for c in msg["message"]["content"]:
                    if c.get("type") == "text":
                        ao_falar(c["text"], True)
                    elif c.get("type") == "tool_use" and c["name"] in ESCRITA:
                        e = c.get("input") or {}
                        ao_usar(c["name"], str(e.get("file_path") or e.get("pattern") or ""))
            elif msg.get("type") == "result":
                resultado = msg
        p.wait()
    except OSError as e:
        if freio.acionado:
            raise Interrompido from None
        raise ErroClaude(f"o Claude parou de responder ({e})") from None
    finally:
        freio.vigiar(None)
        if p.poll() is None:
            p.kill()
            p.wait()
    if freio.acionado and not resultado:
        raise Interrompido
    if not resultado:
        raise ErroClaude(solto or f"o Claude terminou sem responder (código {p.returncode})")
    texto = str(resultado.get("result") or "")
    if resultado.get("is_error"):  # inclui limite de uso da assinatura
        raise ErroClaude(texto or f"o Claude não concluiu ({resultado.get('subtype')})")
    dados = resultado.get("structured_output")
    if esquema and not isinstance(dados, dict):
        raise ErroClaude("o Claude respondeu em um formato inesperado")
    return texto, dados or {}, resultado["session_id"]


def conversar(pasta: Path, outras: list[Path], sessao: str) -> None:
    """Abre a conversa normal do Claude Code, que pede permissão antes de cada comando."""
    comando = [_executavel()]
    if sessao:
        comando += ["--resume", sessao]
    if outras:
        comando += ["--add-dir", *map(str, outras)]
    antes = signal.signal(signal.SIGINT, signal.SIG_IGN)  # aqui o Ctrl+C é só do Claude
    try:
        subprocess.run(comando, cwd=pasta, env=_ambiente())
    finally:
        signal.signal(signal.SIGINT, antes)
