"""Sobe o daemon (se preciso) e abre o console. É o que o Ikhnaie.bat executa."""
from __future__ import annotations

import ctypes
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import caminhos, ipc

DETACHED_PROCESS, CREATE_NEW_PROCESS_GROUP, CREATE_NEW_CONSOLE = 0x08, 0x200, 0x10


def _python(com_janela: bool) -> str:
    nome = "python.exe" if com_janela else "pythonw.exe"
    return str(Path(sys.executable).with_name(nome))


def abrir_console() -> None:
    _abrir_janela("Ikhnaie", "console")


def abrir_resolver(id_: str, chave: str) -> None:
    _abrir_janela(f"Resolver {chave}", "resolver", id_)


def _abrir_janela(titulo: str, *args: str) -> None:
    """Abre uma janela nova, de preferência no Windows Terminal."""
    comando = [_python(com_janela=True), "-m", "ikhnaie", *args]
    if wt := shutil.which("wt.exe"):
        subprocess.Popen([wt, "-w", "new", "--size", "116,42", "nt", "--title", titulo,
                          "--suppressApplicationTitle", "-d", str(caminhos.RAIZ), *comando])
    else:
        subprocess.Popen(comando, cwd=caminhos.RAIZ, creationflags=CREATE_NEW_CONSOLE)


def permitir_foco() -> None:
    """Deixa o console, que é outro processo, trazer a própria janela para a frente."""
    ctypes.WinDLL("user32").AllowSetForegroundWindow(-1)


def _subir_daemon() -> ipc.Canal:
    processo = subprocess.Popen(
        [_python(com_janela=False), "-m", "ikhnaie", "daemon"], cwd=caminhos.RAIZ,
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    limite = time.monotonic() + 15
    while time.monotonic() < limite:
        try:
            return ipc.conectar()
        except OSError:
            if processo.poll():
                break
            time.sleep(0.1)
    raise RuntimeError(f"O Ikhnaie não iniciou. Veja o log mais recente em {caminhos.LOGS}")


def iniciar() -> int:
    try:
        canal = ipc.conectar()
    except OSError:
        try:
            canal = _subir_daemon()
        except RuntimeError as e:
            print(e, file=sys.stderr)
            return 1
    permitir_foco()
    canal.enviar({"cmd": "focar"})
    if not canal.receber()["consoles"]:
        abrir_console()
    canal.fechar()
    return 0


def encerrar() -> int:
    try:
        canal = ipc.conectar()
    except OSError:
        print("O Ikhnaie não está em execução.")
        return 0
    canal.enviar({"cmd": "encerrar"})
    try:
        while True:  # o daemon fecha a conexão quando termina
            canal.receber()
    except (EOFError, OSError):
        print("Ikhnaie encerrado.")
    return 0
