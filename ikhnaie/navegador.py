"""Abre links no navegador escolhido, sem mexer no navegador padrão do Windows."""
from __future__ import annotations

import os
import subprocess
import winreg

from . import registro
from .card import url_segura

log = registro.obter("navegador")


def _chrome() -> str | None:
    """Caminho registrado pelo instalador do Chrome (por usuário ou para todos)."""
    chave = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"
    for raiz in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            caminho = winreg.QueryValue(raiz, chave).strip('"')
        except OSError:
            continue
        if os.path.isfile(caminho):
            return caminho
    return None


def abrir(url: str, navegador: str) -> None:
    if not url_segura(url):  # nunca entrega ao Windows algo que não seja uma página
        log.warning("Link ignorado: não é uma página")
        return
    if navegador == "chrome":
        if caminho := _chrome():
            log.info("Abrindo link no Chrome")
            # Lista, e não texto: o link chega ao Chrome como um único argumento
            subprocess.Popen([caminho, url])
            return
        log.warning("Chrome não encontrado; usando o navegador padrão")
    log.info("Abrindo link no navegador padrão")
    os.startfile(url)
