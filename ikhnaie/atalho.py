"""Atalhos com o ícone do Ikhnaie. O Windows não permite trocar o ícone de um `.bat`."""
from __future__ import annotations

import ctypes
import json
import os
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


def _pastas() -> list[Path]:
    """Onde quem usa costuma pôr cópias do atalho: área de trabalho e barra de tarefas."""
    area = ctypes.create_unicode_buffer(260)  # o OneDrive pode ter mudado a pasta de lugar
    ctypes.WinDLL("shell32").SHGetFolderPathW(None, 0x10, None, 0, area)
    fixados = r"Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar"
    return [Path(p) for p in (area.value, os.path.join(os.environ.get("APPDATA", ""), fixados))
            if p]


def _e_nosso(arquivo: Path) -> bool:
    """Se o atalho abre o Ikhnaie.bat desta pasta."""
    dados = arquivo.read_bytes().lower()
    alvo = str(caminhos.RAIZ / "Ikhnaie.bat").lower()
    return any(alvo.encode(c, "replace") in dados for c in ("mbcs", "utf-16-le"))


def corrigir_copias(pastas: list[Path] | None = None) -> None:
    """Uma cópia antiga do atalho guarda o ícone que o programa tinha quando foi feita."""
    for pasta in _pastas() if pastas is None else pastas:
        for arquivo in pasta.glob("*.lnk"):
            try:
                nosso = _e_nosso(arquivo)
            except OSError:
                continue
            if nosso:
                garantir(arquivo)


def garantir(arquivo: Path = ARQUIVO) -> None:
    """Cria o atalho se ele faltar, tiver outro ícone ou apontar para outra pasta.

    Pode levar um segundo.
    """
    icone = str(caminhos.ASSETS / "app.ico")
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
