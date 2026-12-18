"""Sobe o daemon (se preciso) e abre a janela. É o que o atalho e o Ikhnaie.bat executam."""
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


def abrir_terminal(pasta: Path, outras: list[Path], sessao: str) -> None:
    """Abre o Claude Code em um terminal, na cópia de trabalho de um card."""
    comando = [_python(com_janela=True), "-m", "ikhnaie", "terminal", str(pasta), sessao or "-",
               *map(str, outras)]
    if wt := shutil.which("wt.exe"):
        subprocess.Popen([wt, "-w", "new", "nt", "--title", f"Claude: {pasta.name}",
                          "--suppressApplicationTitle", "-d", str(caminhos.RAIZ), *comando])
    else:
        subprocess.Popen(comando, cwd=caminhos.RAIZ, creationflags=CREATE_NEW_CONSOLE)


def permitir_foco() -> None:
    """Deixa o daemon, que é outro processo, trazer a janela para a frente."""
    ctypes.WinDLL("user32").AllowSetForegroundWindow(-1)


def codigo_atual() -> str:
    """Identifica o código que está no disco, para saber se o daemon roda uma versão antiga."""
    h = hashlib.sha256()
    pasta = Path(__file__).parent
    for arquivo in sorted([*pasta.glob("*.py"), *pasta.glob("ui/*")]):
        h.update(arquivo.name.encode() + arquivo.read_bytes())
    return h.hexdigest()[:16]


def conectar() -> ipc.Canal:
    """Conecta ao daemon, subindo-o se preciso. Um daemon de código antigo é trocado,
    menos no meio de uma conversa com o Claude: ela seria interrompida."""
    try:
        canal = ipc.conectar()
        canal.enviar({"cmd": "codigo"})
        # Versões que não conhecem este pedido respondem sem o campo
        resposta = canal.receber()
        if resposta.get("codigo") == codigo_atual() or resposta.get("ocupado"):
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
        if sys.stderr:
            print(e, file=sys.stderr)
        else:  # aberto sem console: o erro sumiria
            ctypes.WinDLL("user32").MessageBoxW(None, str(e), "Ikhnaie", 0x10)
        return 1
    permitir_foco()
    canal.enviar({"cmd": "janela"})
    canal.receber()  # só fecha depois de o daemon atender
    canal.fechar()
    return 0


def em_segundo_plano() -> int:
    """Sobe o daemon sem abrir a janela."""
    try:
        conectar().fechar()
    except RuntimeError:
        return 1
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
