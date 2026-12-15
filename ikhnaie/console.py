"""Console: cabeçalho, menus e últimos eventos. É só um cliente do daemon.

A thread de leitura apenas atualiza os dados; só a principal escreve na tela.
"""
from __future__ import annotations

import ctypes
import msvcrt
import re
import shutil
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

from . import caminhos, ipc, lancador, telas

CORES = {"TRACE": "90", "DEBUG": "90", "INFO": "37", "WARNING": "33", "ERROR": "91",
         "CRITICAL": "97;41"}
CINZA, DOURADO, SELECAO, FIM = "\x1b[90m", "\x1b[38;2;190;166;120m", "\x1b[7m", "\x1b[0m"
VERMELHO = "\x1b[91m"
EVENTOS = 3
CORPO_MINIMO = 17  # linhas que os menus precisam abaixo do cabeçalho
_CONTROLE = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def _ativar_vt() -> None:
    k = ctypes.WinDLL("kernel32")
    k.GetStdHandle.restype = wintypes.HANDLE
    saida = wintypes.HANDLE(k.GetStdHandle(-11))
    modo = wintypes.DWORD()
    if k.GetConsoleMode(saida, ctypes.byref(modo)):
        k.SetConsoleMode(saida, modo.value | 0x0004)


def _aceita_sixel(espera: float = 5.0) -> bool:
    """Pergunta ao terminal (DA1) se ele exibe imagens: atributo 4 = Sixel.

    A espera é folgada porque um terminal recém-aberto pode demorar a responder, e uma
    resposta atrasada seria lida como se o usuário tivesse digitado.
    """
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
        self._sujo = threading.Event()  # há algo novo para desenhar
        self._imagens = False
        self._sessao = ""
        self._estado: dict = {"situacao": "conectando", "pausado": False, "boards": []}
        self._eventos: tuple[dict, ...] = ()
        self._resposta = ""
        self._recusado = False  # a resposta atual é um erro
        self._fim = ""  # "encerrado" ou "caiu"
        # Pilha de telas abertas: [nome, alvo, opção selecionada]
        self._pilha: list[list] = [["menu", "", 0]]
        self._tamanho = (0, 0)
        self._topo = 1

    def executar(self) -> int:
        _ativar_vt()
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        # Título e fundo fixos: o cabeçalho é desenhado para este fundo
        sys.stdout.write("\x1b]0;Ikhnaie\x07\x1b]11;rgb:0c/0c/0c\x1b\\\x1b[?25l")
        self._imagens = _aceita_sixel()
        self.canal.enviar({"cmd": "entrar"})
        self._sessao = self.canal.receber()["inicio"]
        threading.Thread(target=self._receber, name="console-leitura", daemon=True).start()
        self._sujo.set()
        while not self._fim:
            if self._tamanho != tuple(shutil.get_terminal_size()):
                self._cabecalho()
                self._sujo.set()
            if self._sujo.is_set():
                self._sujo.clear()
                self._corpo()
            if msvcrt.kbhit():
                if not self._tecla(msvcrt.getwch()):
                    return 0
                self._sujo.set()
            else:
                self._sujo.wait(0.03)
        if self._fim == "caiu":
            sys.stdout.write(f"\x1b[{self._topo};1H\x1b[J\x1b[91m O Ikhnaie parou de responder. "
                             f"Veja o log da sessão e execute o Ikhnaie.bat de novo.{FIM}")
            sys.stdout.flush()
            time.sleep(15)
        return 0

    # --- tela ---

    def _cabecalho(self) -> None:
        self._tamanho = colunas, linhas = tuple(shutil.get_terminal_size())
        regua = f"{CINZA}{'─' * (colunas - 1)}{FIM}"
        partes = ["\x1b[2J\x1b[3J\x1b[H" + regua]
        for largura, altura, arquivo in _imagens_do_cabecalho():
            if self._imagens and colunas > largura and linhas >= altura + 6 + CORPO_MINIMO:
                partes.append(f"\x1b[3;{(colunas - largura) // 2 + 1}H"
                              + arquivo.read_text(encoding="ascii"))
                linha = altura + 4  # uma linha livre entre a logo e o texto
                break
        else:
            partes.append("\x1b[3;1H\x1b[97m" + "I K H N A I E".center(colunas - 1).rstrip())
            linha = 5
        rodape = [f"Sessão iniciada em {self._sessao}",
                  "Fechar esta janela não encerra o Ikhnaie • Para encerrar: Opções ou bandeja"]
        if not self._imagens:
            rodape.append("O símbolo aparece no Windows Terminal 1.22 ou mais novo")
        for texto in rodape:
            partes.append(f"\x1b[{linha};1H{CINZA} {texto[:colunas - 2]}{FIM}")
            linha += 1
        partes.append(f"\x1b[{linha};1H{regua}")
        self._topo = linha + 1
        sys.stdout.write("".join(partes))

    def _tela(self) -> telas.Tela:
        colunas, linhas = self._tamanho
        while True:
            nome, alvo, _ = self._pilha[-1]
            if nome == "opcoes":
                tela = telas.opcoes(self._estado)
            elif nome == "board":
                tela = telas.board(self._estado, int(alvo))
            elif nome == "card":
                # 2 do título, 1 de respiro e 4 de ajuda, situação e resposta
                altura = linhas - self._topo + 1 - EVENTOS - 7
                tela = telas.card(self._estado, alvo, colunas - 6, altura)
            else:
                tela = telas.menu(self._estado)
            if tela:
                return tela
            self._pilha.pop()  # o board saiu da configuração

    def _corpo(self) -> None:
        colunas, total = self._tamanho
        cabe = total - self._topo + 1
        tela = self._tela()
        atual = self._pilha[-1]
        atual[2] = min(atual[2], len(tela.opcoes) - 1)

        def cortar(texto: str, margem: int) -> str:
            texto, limite = _CONTROLE.sub(" ", texto), max(colunas - margem - 1, 1)
            return texto if len(texto) <= limite else texto[:limite - 1] + "…"

        topo = [f" \x1b[1;97m{cortar(tela.titulo, 2)}{FIM}", ""]
        topo += [f"   \x1b[{cor}m{cortar(texto, 4)}{FIM}" for texto, cor in tela.linhas]
        if tela.linhas:
            topo.append("")

        situacao = self._estado["situacao"]
        cor = "91" if situacao.startswith(("erro", "falta")) else "90"
        rodape = ["", f" {CINZA}1 a 9 abre  •  ↑/↓ e Enter  •  Esc volta{FIM}",
                  f" \x1b[{cor}m{cortar('Situação: ' + situacao, 2)}{FIM}"]
        if self._resposta:
            cor = VERMELHO if self._recusado else DOURADO
            rodape.append(f" {cor}{cortar(self._resposta, 2)}{FIM}")
        for e in self._eventos:
            rodape.append(f" {CINZA}{e['hora']}{FIM} \x1b[{CORES.get(e['nivel'], '37')}m"
                          f"{cortar(e['texto'], 11)}{FIM}")

        blocos = []
        for i, o in enumerate(tela.opcoes):
            rotulo = cortar(f"{i + 1}. {o.texto}", 6)
            if i == atual[2]:
                bloco = [f" {DOURADO}❯{FIM} {SELECAO} {rotulo} {FIM}"]
            else:
                bloco = [f"    \x1b[{o.cor}m{rotulo}{FIM}"]
            if o.detalhe:
                bloco.append(f"       {CINZA}{cortar(o.detalhe, 8)}{FIM}")
            blocos.append(bloco)
        visiveis = recortar(blocos, atual[2], cabe - len(topo) - len(rodape))

        linhas = [*topo, *visiveis, *rodape][:cabe]
        saida = "".join(f"\x1b[{self._topo + i};1H{t}\x1b[K" for i, t in enumerate(linhas))
        if len(linhas) < cabe:
            saida += f"\x1b[{self._topo + len(linhas)};1H\x1b[J"
        sys.stdout.write(saida)
        sys.stdout.flush()

    # --- mensagens do daemon ---

    def _receber(self) -> None:
        fim = "caiu"
        try:
            while True:
                msg = self.canal.receber()
                match msg["tipo"]:
                    case "estado":
                        self._estado = msg
                    case "log":
                        self._eventos = (*self._eventos, msg)[-EVENTOS:]
                    case "resposta":
                        self._resposta, self._recusado = msg["texto"], msg.get("erro", False)
                    case "focar":
                        _focar_janela()
                    case "fim":
                        fim = "encerrado"
                self._sujo.set()
        except (EOFError, OSError, ValueError):
            self._fim = fim
            self._sujo.set()

    # --- teclado ---

    def _tecla(self, tecla: str) -> bool:
        """Trata uma tecla. False = fechar o console."""
        atual = self._pilha[-1]
        opcoes = self._tela().opcoes
        if tecla in ("\x00", "\xe0"):  # tecla especial: o código vem em seguida
            codigo = msvcrt.getwch()
            if codigo in "HP":
                self._resposta = ""  # o pedido de confirmação valia para a opção anterior
                atual[2] = (atual[2] + (1 if codigo == "P" else -1)) % len(opcoes)
        elif tecla == "\r":
            return self._escolher(opcoes[min(atual[2], len(opcoes) - 1)])
        elif tecla == "\x1b":
            self._voltar()
        elif tecla in "123456789" and int(tecla) <= len(opcoes):
            atual[2] = int(tecla) - 1
            opcao = opcoes[atual[2]]
            # Um número a mais, digitado na pressa, não pode alterar o Jira nem encerrar tudo
            if opcao.acao not in telas.PEDEM_ENTER:
                return self._escolher(opcao)
            self._recusado = False
            self._resposta = f"Aperte Enter para confirmar: {opcao.texto}"
        return True

    def _voltar(self) -> None:
        self._resposta = ""
        if len(self._pilha) > 1:
            self._pilha.pop()

    def _escolher(self, opcao: telas.Opcao) -> bool:
        tipo, _, alvo = opcao.acao.partition(":")
        self._resposta = ""
        if tipo == "sair":
            return False
        if tipo == "voltar":
            self._voltar()
        elif tipo == "ir":
            self._pilha.append([alvo, opcao.alvo, 0])
        else:
            if alvo == "atrelar":
                self._recusado = False
                self._resposta = "Atrelando a você…"
            try:
                self.canal.enviar({"cmd": alvo, "id": opcao.alvo})
            except OSError:
                pass  # a thread de leitura percebe que o daemon caiu
        return True


def recortar(blocos: list[list[str]], escolhida: int, cabe: int) -> list[str]:
    """Trecho da lista que cabe na tela, em volta da opção escolhida."""
    inicio = fim = escolhida
    usado = len(blocos[escolhida])
    while True:
        if fim + 1 < len(blocos) and usado + len(blocos[fim + 1]) <= cabe:
            fim += 1
            usado += len(blocos[fim])
        elif inicio > 0 and usado + len(blocos[inicio - 1]) <= cabe:
            inicio -= 1
            usado += len(blocos[inicio])
        else:
            return [linha for b in blocos[inicio:fim + 1] for linha in b]


def executar() -> int:
    try:
        canal = lancador.conectar()  # a bandeja de uma versão antiga também abre este console
    except RuntimeError as e:
        print(e)
        msvcrt.getwch()
        return 1
    return Console(canal).executar()
