"""Sobe o daemon (se preciso) e abre o console. É o que o Ikhnaie.bat executa."""
from __future__ import annotations

import ctypes
import hashlib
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


def abrir_resolver(id_: str, chave: str, com_contexto: bool = False) -> None:
    _abrir_janela(f"Resolver {chave}", "resolver", id_, *(["contexto"] if com_contexto else []))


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


def codigo_atual() -> str:
    """Identifica o código que está no disco, para saber se o daemon roda uma versão antiga."""
    h = hashlib.sha256()
    for arquivo in sorted(Path(__file__).parent.glob("*.py")):
        h.update(arquivo.name.encode() + arquivo.read_bytes())
    return h.hexdigest()[:16]


def conectar() -> ipc.Canal:
    """Conecta ao daemon, subindo-o se preciso. Um daemon de código antigo é trocado."""
    try:
        canal = ipc.conectar()
        canal.enviar({"cmd": "codigo"})
        # Versões que não conhecem este pedido respondem sem o campo
        if canal.receber().get("codigo") == codigo_atual():
            return canal
        print("O Ikhnaie foi atualizado. Reiniciando...")
        _esperar_fim(canal)
    except (OSError, EOFError):
        pass  # não está rodando ou encerrou agora
    return _subir_daemon()


def _esperar_fim(canal: ipc.Canal) -> None:
    canal.enviar({"cmd": "encerrar"})
    try:
        while True:  # o daemon fecha a conexão quando termina
            canal.receber()
    except (EOFError, OSError):
        canal.fechar()
    limite = time.monotonic() + 5
    while time.monotonic() < limite:  # o endereço demora um instante a ficar livre
        try:
            ipc.conectar().fechar()
        except (OSError, EOFError):
            return
        time.sleep(0.1)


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
        canal = conectar()
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 1
    permitir_foco()
    canal.enviar({"cmd": "focar"})
    if not canal.receber()["consoles"]:
        abrir_console()
    canal.fechar()
    return 0


def mostrar(id_: str) -> int:
    """Reabre o popup de um card, a pedido da central de notificações."""
    try:
        canal = conectar()
    except RuntimeError:
        return 1
    canal.enviar({"cmd": "mostrar", "id": id_})
    canal.receber()  # só fecha depois de o daemon atender
    canal.fechar()
    return 0


def encerrar() -> int:
    try:
        canal = ipc.conectar()
    except OSError:
        print("O Ikhnaie não está em execução.")
        return 0
    _esperar_fim(canal)
    print("Ikhnaie encerrado.")
    return 0
