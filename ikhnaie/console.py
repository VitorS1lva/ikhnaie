"""Console: cabeçalho, eventos ao vivo e prompt. É só um cliente do daemon."""
from __future__ import annotations

import ctypes
import msvcrt
import os
import re
import shutil
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

from . import caminhos, ipc

PROMPT = "\x1b[38;2;242;238;228mikhnaie>\x1b[0m "
CORES = {"TRACE": "90", "DEBUG": "90", "INFO": "37", "WARNING": "33", "ERROR": "91",
         "CRITICAL": "97;41"}
CINZA = "\x1b[90m"
_CONTROLE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def _ativar_vt() -> None:
    k = ctypes.WinDLL("kernel32")
    k.GetStdHandle.restype = wintypes.HANDLE
    saida = wintypes.HANDLE(k.GetStdHandle(-11))
    modo = wintypes.DWORD()
    if k.GetConsoleMode(saida, ctypes.byref(modo)):
        k.SetConsoleMode(saida, modo.value | 0x0004)


def _aceita_sixel(espera: float = 1.0) -> bool:
    """Pergunta ao terminal (DA1) se ele exibe imagens: atributo 4 = Sixel."""
    sys.stdout.write("\x1b[c")
    sys.stdout.flush()
    resposta, limite = "", time.monotonic() + espera
    while time.monotonic() < limite:
        if msvcrt.kbhit():
            resposta += msvcrt.getwch()
            if resposta.endswith("c"):
                break
        else:
            time.sleep(0.01)
    m = re.search(r"\x1b\[\?([\d;]+)c", resposta)
    return bool(m) and "4" in m[1].split(";")


def _focar_janela() -> None:
    k, u = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32")
    k.GetConsoleWindow.restype = u.GetAncestor.restype = wintypes.HWND
    # No Windows Terminal a janela do console é fictícia; a dona dela é a real
    janela = wintypes.HWND(u.GetAncestor(wintypes.HWND(k.GetConsoleWindow()), 3))
    if u.IsIconic(janela):
        u.ShowWindow(janela, 9)
    u.SetForegroundWindow(janela)


def _imagens_do_cabecalho() -> list[tuple[int, int, Path]]:
    """(colunas, linhas, arquivo) de cada tamanho, do maior para o menor."""
    achadas = []
    for arquivo in caminhos.ASSETS.glob("cabecalho-*x*.six"):
        largura, altura = arquivo.stem.removeprefix("cabecalho-").split("x")
        achadas.append((int(largura), int(altura), arquivo))
    return sorted(achadas, reverse=True)


class Console:
    def __init__(self, canal: ipc.Canal) -> None:
        self.canal = canal
        self._trava = threading.RLock()
        self._linha = ""
        self._historico: list[str] = []
        self._imagens = False
        self._saindo = False
        self._sessao = ""

    def executar(self) -> int:
        _ativar_vt()
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        # Título e fundo fixos: o cabeçalho é desenhado para este fundo
        sys.stdout.write("\x1b]0;Ikhnaie\x07\x1b]11;rgb:0c/0c/0c\x1b\\")
        self._imagens = _aceita_sixel()
        self.canal.enviar({"cmd": "sessao"})
        self._sessao = self.canal.receber()["inicio"]
        self._cabecalho()
        self.canal.enviar({"cmd": "entrar"})
        threading.Thread(target=self._receber, name="console-leitura", daemon=True).start()
        self._ler_teclado()
        return 0

    # --- tela ---

    def _cabecalho(self) -> None:
        with self._trava:
            colunas, linhas = shutil.get_terminal_size()
            regua = f"{CINZA}{'─' * (colunas - 1)}\x1b[0m\n"
            sys.stdout.write("\x1b[H\x1b[2J\x1b[3J" + regua)
            for largura, altura, arquivo in _imagens_do_cabecalho():
                if self._imagens and colunas > largura and linhas >= altura + 12:
                    margem = (colunas - largura) // 2
                    sys.stdout.write("\n" + " " * margem + arquivo.read_text(encoding="ascii") + "\n")
                    break
            else:
                sys.stdout.write("\n\x1b[97m" + "I K H N A I E".center(colunas - 1).rstrip()
                                 + "\x1b[0m\n\n")
            rodape = [f"Sessão iniciada em {self._sessao}",
                      "Fechar esta janela não encerra o Ikhnaie • Para encerrar: digite encerrar",
                      "Digite ajuda para ver os comandos"]
            if not self._imagens:
                rodape.append("O símbolo aparece no Windows Terminal 1.22 ou mais novo")
            for linha in rodape:
                sys.stdout.write(f"{CINZA} {linha[:colunas - 2]}\x1b[0m\n")
            sys.stdout.write(regua)
            self._prompt()

    def _prompt(self) -> None:
        # Mostra só o final se a linha não couber, para nunca quebrar o prompt em duas
        cabe = max(shutil.get_terminal_size().columns - 11, 5)
        sys.stdout.write("\r\x1b[2K" + PROMPT + self._linha[-cabe:])
        sys.stdout.flush()

    def _escrever(self, texto: str) -> None:
        with self._trava:
            sys.stdout.write("\r\x1b[2K" + texto + "\n")
            self._prompt()

    # --- mensagens do daemon ---

    def _receber(self) -> None:
        try:
            while True:
                msg = self.canal.receber()
                if msg["tipo"] == "log":
                    texto = _CONTROLE.sub("", msg["texto"])
                    cor = CORES.get(msg["nivel"], "37")
                    self._escrever(f"\x1b[90m{msg['hora']}\x1b[0m \x1b[{cor}m"
                                   f"{msg['nivel']:<8} {texto}\x1b[0m")
                elif msg["tipo"] == "resposta":
                    self._escrever(_CONTROLE.sub("", msg["texto"]) + "\n")
                elif msg["tipo"] == "focar":
                    _focar_janela()
                elif msg["tipo"] == "fim":
                    self._saindo = True
        except (EOFError, OSError, ValueError):
            pass
        if not self._saindo:
            self._escrever("\x1b[91mO Ikhnaie parou de responder. Veja o log da sessão e execute "
                           "o Ikhnaie.bat de novo.\x1b[0m")
            time.sleep(15)
        os._exit(0)  # a thread principal está presa em getwch; só assim a janela fecha

    # --- teclado ---

    def _ler_teclado(self) -> None:
        posicao = 0  # 0 = linha nova; N = N-ésimo comando mais recente
        while True:
            tecla = msvcrt.getwch()
            if tecla in ("\x00", "\xe0"):  # tecla especial: o código vem em seguida
                codigo = msvcrt.getwch()
                if codigo in "HP" and self._historico:
                    posicao = min(max(posicao + (1 if codigo == "H" else -1), 0),
                                  len(self._historico))
                    self._linha = self._historico[-posicao] if posicao else ""
            elif tecla == "\r":
                comando = self._linha.strip()
                with self._trava:
                    self._prompt()
                    sys.stdout.write("\n")
                    self._linha, posicao = "", 0
                if comando:
                    self._historico.append(comando)
                    if comando.lower() == "sair":
                        return
                    if comando.lower() == "limpar":
                        self._cabecalho()
                        continue
                    try:
                        self.canal.enviar({"cmd": "texto", "texto": comando})
                    except OSError:
                        pass  # a thread de leitura avisa que o daemon caiu
            elif tecla == "\b":
                self._linha = self._linha[:-1]
            elif tecla in ("\x03", "\x1b"):  # Ctrl+C e Esc limpam a linha
                self._linha = ""
            elif tecla.isprintable():
                self._linha += tecla
            with self._trava:
                self._prompt()


def executar() -> int:
    try:
        canal = ipc.conectar()
    except OSError:
        print("O Ikhnaie não está em execução. Use o Ikhnaie.bat para iniciar.")
        msvcrt.getwch()
        return 1
    return Console(canal).executar()
