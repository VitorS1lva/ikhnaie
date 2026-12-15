"""Usa o Claude Code instalado no PC, com a assinatura de quem está logado nele.

O texto do card vem de terceiros e pode tentar dar ordens ao Claude. Por isso ele roda
restrito: sem terminal, sem internet, sem MCP e preso às pastas do trabalho.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
from pathlib import Path
from typing import Callable

LEITURA = ("Read", "Glob", "Grep")
ESCRITA = (*LEITURA, "Edit", "Write")
SEGREDOS = ("Read(**/.env)", "Read(**/.env.*)", "Read(**/*.pem)", "Read(**/*.key)")


class ErroClaude(Exception):
    """Problema com mensagem pronta para o usuário."""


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
                       text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    try:
        logado = json.loads(r.stdout).get("loggedIn")
    except ValueError:
        return  # formato mudou: se não houver login, o próprio pedido vai dizer
    if not logado:
        raise ErroClaude("você não está logado no Claude Code. Rode `claude auth login` e tente "
                         "de novo")


def rodar(pedido: str, pastas: list[Path], ferramentas: tuple[str, ...],
          ao_usar: Callable[[str, str], None], esquema: dict | None = None,
          sessao: str = "") -> tuple[str, dict, str]:
    """Faz um pedido e devolve (texto, dados do esquema, id da sessão).

    A primeira pasta é a de trabalho. `ao_usar(ferramenta, alvo)` mostra o andamento.
    """
    comando = [_executavel(), "-p", "--restricted", "--strict-mcp-config",
               "--permission-prompts", "none", "--output-format", "stream-json", "--verbose",
               "--permission-mode", "acceptEdits" if "Edit" in ferramentas else "default",
               "--tools", ",".join(ferramentas), "--disallowedTools", *SEGREDOS]
    if pastas[1:]:
        comando += ["--add-dir", *map(str, pastas[1:])]
    if esquema:
        comando += ["--json-schema", json.dumps(esquema)]
    if sessao:
        comando += ["--resume", sessao]
    p = subprocess.Popen(comando, cwd=pastas[0], env=_ambiente(), stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace")
    resultado, solto = None, ""
    try:
        p.stdin.write(pedido)  # pela entrada padrão: o texto do card nunca vira argumento
        p.stdin.close()
        for linha in p.stdout:
            try:
                msg = json.loads(linha)
            except ValueError:
                solto = linha.strip() or solto
                continue
            if msg.get("type") == "assistant":
                for c in msg["message"]["content"]:
                    if c.get("type") == "tool_use" and c["name"] in ESCRITA:
                        e = c.get("input") or {}
                        ao_usar(c["name"], str(e.get("file_path") or e.get("pattern") or ""))
            elif msg.get("type") == "result":
                resultado = msg
        p.wait()
    except OSError as e:
        raise ErroClaude(f"o Claude parou de responder ({e})") from None
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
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
