"""Atalho com o ícone do Ikhnaie. O Windows não permite trocar o ícone de um `.bat`."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import caminhos, registro
from .central import POWERSHELL

log = registro.obter("atalho")

ARQUIVO = caminhos.RAIZ / "Ikhnaie.lnk"
_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$d = [Console]::In.ReadToEnd() | ConvertFrom-Json
$a = (New-Object -ComObject WScript.Shell).CreateShortcut($d.arquivo)
$a.TargetPath = $d.alvo
$a.WorkingDirectory = $d.pasta
$a.IconLocation = $d.icone + ',0'
$a.Description = 'Ikhnaie'
$a.Save()
"""


def garantir(tema: str, arquivo: Path = ARQUIVO) -> None:
    """Cria o atalho se ele faltar, tiver outro ícone ou apontar para outra pasta.

    Pode levar um segundo.
    """
    icone = str(caminhos.ASSETS / f"app-{tema}.ico")
    try:
        # O atalho guarda caminhos completos: se o projeto mudou de pasta, é preciso refazer
        if arquivo.exists() and icone.encode("utf-16-le") in arquivo.read_bytes():
            return
        dados = {"arquivo": str(arquivo), "alvo": str(caminhos.RAIZ / "Ikhnaie.bat"),
                 "pasta": str(caminhos.RAIZ), "icone": icone}
        r = subprocess.run([str(POWERSHELL), "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
                           input=json.dumps(dados), capture_output=True, text=True,
                           errors="replace", timeout=30,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        if r.returncode:
            raise OSError(" ".join(r.stderr.split())[:300])
        log.debug("Atalho criado: %s", arquivo.name)
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("Não consegui criar o atalho com o ícone: %s", e)
