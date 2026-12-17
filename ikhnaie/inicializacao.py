"""Iniciar junto com o Windows, só para o usuário atual. Não precisa de administrador."""
from __future__ import annotations

import re
import sys
import winreg
from pathlib import Path

from . import caminhos, registro

log = registro.obter("inicializacao")

NOME = "Ikhnaie"
SEGUNDO_PLANO = "--segundo-plano"  # lido por abrir.pyw
_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
# Onde o Gerenciador de Tarefas guarda o que foi desativado na aba de inicialização
_APROVADOS = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"


def _comando() -> str:
    # O Windows inicia o programa em outra pasta: por isso o script, e não `-m ikhnaie`
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    return f'"{pythonw}" "{caminhos.RAIZ / "abrir.pyw"}" {SEGUNDO_PLANO}'


def _ler(chave: str) -> object:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, chave) as k:
            return winreg.QueryValueEx(k, NOME)[0]
    except OSError:
        return None


def _apagar(chave: str) -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, chave, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, NOME)
    except FileNotFoundError:
        pass


def _gravar() -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN) as k:
        winreg.SetValueEx(k, NOME, 0, winreg.REG_SZ, _comando())


def ligada() -> bool:
    estado = _ler(_APROVADOS)
    # O primeiro byte é ímpar quando a pessoa desativou pelo Gerenciador de Tarefas
    desativada = isinstance(estado, bytes) and estado[:1] and estado[0] % 2 == 1
    return _ler(_RUN) == _comando() and not desativada


def definir(ligar: bool) -> None:
    """Pode levantar OSError, se o Windows recusar."""
    if ligar:
        _gravar()
    else:
        _apagar(_RUN)
    _apagar(_APROVADOS)


def corrigir() -> None:
    """Refaz o registro se a pasta do projeto ou o Python mudaram de lugar."""
    atual = _ler(_RUN)
    if not isinstance(atual, str) or atual == _comando():
        return
    script = re.search(r'"([^"]*abrir\.pyw)"', atual)
    # Outra cópia do Ikhnaie, que ainda existe, continua valendo
    if script and Path(script[1]) != caminhos.RAIZ / "abrir.pyw" and Path(script[1]).exists():
        return
    try:
        _gravar()
        log.debug("Inicialização com o Windows corrigida")
    except OSError as e:
        log.warning("Não consegui corrigir a inicialização com o Windows: %s", e)
