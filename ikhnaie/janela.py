"""A janela do Ikhnaie: nativa do Windows, com a interface desenhada pelo WebView2.

O WebView2 é o motor do Edge e já vem no Windows 11. Ele é usado direto pela API COM, sem
o carregador da Microsoft, que seria uma dependência. Sem o WebView2, a interface abre no
navegador padrão.
"""
from __future__ import annotations

import ctypes
import json
import os
import platform
import threading
import uuid
import winreg
from ctypes import wintypes as w
from pathlib import Path
from typing import Callable

from . import caminhos, registro

log = registro.obter("janela")

APP, TITULO, CLASSE = "Ikhnaie.Janela", "Ikhnaie", "IkhnaieJanela"
LARGURA, ALTURA, LARGURA_MIN, ALTURA_MIN = 1240, 820, 640, 480
# Cor da barra de título, do texto dela e da borda, em 0xBBGGRR. As mesmas de ui/estilo.css
BARRA = {"claro": (0xFFFFFF, 0x40140B, 0xEEDAD6), "escuro": (0x000000, 0xFFFFFF, 0x2B2B2B)}
VT_LPWSTR = 31
_WEBVIEW = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"

P, LONGO = ctypes.c_void_p, ctypes.c_ssize_t
u = ctypes.WinDLL("user32")
gdi = ctypes.WinDLL("gdi32")
dwm = ctypes.WinDLL("dwmapi")
_PROC = ctypes.WINFUNCTYPE(LONGO, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
u.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
u.DefWindowProcW.restype = LONGO
u.CreateWindowExW.restype = w.HWND
u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4,
                              w.HWND, w.HMENU, w.HINSTANCE, P]
u.LoadImageW.restype = w.HANDLE
u.LoadImageW.argtypes = [w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT]
u.SendNotifyMessageW.argtypes = u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
u.GetForegroundWindow.restype = w.HWND
for _f in (u.GetDpiForWindow, u.IsIconic, u.SetForegroundWindow, u.DestroyWindow):
    _f.argtypes = [w.HWND]
u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
u.InvalidateRect.argtypes = [w.HWND, P, w.BOOL]
u.GetClientRect.argtypes = [w.HWND, P]
u.GetWindowPlacement.argtypes = [w.HWND, P]
u.FillRect.argtypes = [w.HDC, P, w.HBRUSH]
u.MonitorFromRect.argtypes, u.MonitorFromRect.restype = [P, w.DWORD], w.HANDLE
gdi.CreateSolidBrush.restype = w.HBRUSH
gdi.DeleteObject.argtypes = [w.HANDLE]
dwm.DwmSetWindowAttribute.argtypes = [w.HWND, w.DWORD, P, w.DWORD]

WM_DESTROY, WM_MOVE, WM_SIZE, WM_SETFOCUS, WM_CLOSE = 2, 3, 5, 7, 0x10
WM_ERASEBKGND, WM_GETMINMAXINFO, WM_SETICON = 0x14, 0x24, 0x80


class _Classe(ctypes.Structure):  # WNDCLASSW
    _fields_ = [("estilo", w.UINT), ("proc", _PROC), ("extra1", ctypes.c_int),
                ("extra2", ctypes.c_int), ("instancia", w.HINSTANCE), ("icone", w.HANDLE),
                ("cursor", w.HANDLE), ("fundo", w.HBRUSH), ("menu", w.LPCWSTR),
                ("nome", w.LPCWSTR)]


class _Posicao(ctypes.Structure):  # WINDOWPLACEMENT
    _fields_ = [("tamanho", w.UINT), ("opcoes", w.UINT), ("modo", w.UINT), ("min", w.POINT),
                ("max", w.POINT), ("normal", w.RECT)]


class _Chave(ctypes.Structure):  # PROPERTYKEY
    _fields_ = [("grupo", ctypes.c_byte * 16), ("pid", w.DWORD)]


class _Valor(ctypes.Structure):  # PROPVARIANT, só com texto
    _fields_ = [("tipo", w.USHORT), ("r1", w.USHORT), ("r2", w.USHORT), ("r3", w.USHORT),
                ("texto", w.LPWSTR), ("resto", P)]


class _Piscar(ctypes.Structure):  # FLASHWINFO
    _fields_ = [("tamanho", w.UINT), ("janela", w.HWND), ("modo", w.DWORD), ("vezes", w.UINT),
                ("tempo", w.DWORD)]


def _guid(texto: str):
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(texto).bytes_le)


_APP_USER_MODEL = _guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3")
_IPROPERTYSTORE = _guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")


# --- COM ---

def _metodo(objeto: int, n: int, *tipos, retorno=ctypes.HRESULT) -> Callable:
    """O método de número `n` de um objeto COM. Levanta OSError se ele falhar."""
    tabela = ctypes.cast(objeto, ctypes.POINTER(ctypes.POINTER(P)))[0]
    funcao = ctypes.WINFUNCTYPE(retorno, P, *tipos)(tabela[n])
    return lambda *args: funcao(objeto, *args)


class _Ouvinte:
    """Objeto COM com um só método, que o WebView2 chama quando termina algo."""

    def __init__(self, funcao: Callable[[int, int], None]) -> None:
        def procurar(eu, _iid, saida):
            saida[0] = eu
            return 0

        def chamar(_eu, resultado, objeto):
            funcao(resultado, objeto)
            return 0
        contar = ctypes.WINFUNCTYPE(ctypes.c_ulong, P)
        # Quem o mantém vivo é a Janela, e não a contagem de referências
        self._funcoes = (
            ctypes.WINFUNCTYPE(ctypes.c_long, P, P, ctypes.POINTER(P))(procurar),
            contar(lambda _: 2), contar(lambda _: 1),
            ctypes.WINFUNCTYPE(ctypes.c_long, P, ctypes.c_long, P)(chamar))
        self._tabela = (P * 4)(*(ctypes.cast(f, P) for f in self._funcoes))
        self._objeto = (P * 1)(ctypes.addressof(self._tabela))
        self.endereco = ctypes.addressof(self._objeto)


def _motor() -> Path | None:
    """A biblioteca do WebView2 instalada neste PC."""
    pasta = {"AMD64": "x64", "ARM64": "arm64"}.get(platform.machine(), "x86")
    for raiz in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(raiz, rf"SOFTWARE\Microsoft\EdgeUpdate\ClientState\{_WEBVIEW}", 0,
                                winreg.KEY_READ | winreg.KEY_WOW64_32KEY) as k:
                base = Path(winreg.QueryValueEx(k, "EBWebView")[0])
        except OSError:
            continue
        dll = base / "EBWebView" / pasta / "EmbeddedBrowserWebView.dll"
        if dll.is_file():
            return dll
    return None


class Janela:
    """Pode ser usada de qualquer thread. A janela em si vive na thread `janela`."""

    def __init__(self, url: Callable[[str], str], tema: Callable[[], str]) -> None:
        self._url, self._tema = url, tema
        self._hwnd = 0
        self._controle = 0
        self._vivos: list = []  # o Windows não segura referências a objetos do Python
        self._abrindo = threading.Lock()

    @property
    def aberta(self) -> bool:
        return bool(self._hwnd)

    def abrir(self, rota: str = "") -> None:
        threading.Thread(target=self._rodar, args=(rota,), name="janela", daemon=True).start()

    def focar(self) -> None:
        if hwnd := self._hwnd:
            if u.IsIconic(hwnd):
                u.ShowWindow(hwnd, 9)
            u.SetForegroundWindow(hwnd)

    def piscar(self) -> None:
        """Chama a atenção na barra de tarefas, sem tomar o foco."""
        if self._hwnd and u.GetForegroundWindow() != self._hwnd:
            p = _Piscar(ctypes.sizeof(_Piscar), self._hwnd, 0x02 | 0x0C, 3, 0)
            u.FlashWindowEx(ctypes.byref(p))

    def fechar(self) -> None:
        if self._hwnd:
            u.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)

    def escolher_pasta(self, titulo: str, inicial: str = "") -> str:
        """Seletor de pastas do Windows, preso a esta janela. Vazio se for cancelado."""
        ole = ctypes.OleDLL("ole32")
        ctypes.WinDLL("ole32").CoInitializeEx(None, 2)
        dialogo = P()
        ole.CoCreateInstance(_guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7"), None, 1,
                             _guid("D57C7288-D4AD-4768-BE02-9D969532D960"),
                             ctypes.byref(dialogo))
        d = dialogo.value
        try:
            opcoes = w.DWORD()
            _metodo(d, 10, P)(ctypes.byref(opcoes))
            _metodo(d, 9, w.DWORD)(opcoes.value | 0x20 | 0x40)  # pastas, e só as do disco
            _metodo(d, 17, w.LPCWSTR)(titulo)
            if inicial:
                self._abrir_em(d, inicial)
            # 0x800704C7: cancelado
            if _metodo(d, 3, w.HWND, retorno=ctypes.c_long)(self._hwnd or None):
                return ""
            item, nome = P(), P()
            _metodo(d, 20, P)(ctypes.byref(item))
            _metodo(item.value, 5, ctypes.c_uint, P)(0x80058000, ctypes.byref(nome))
            texto = ctypes.wstring_at(nome.value)
            ctypes.WinDLL("ole32").CoTaskMemFree(nome)
            _metodo(item.value, 2, retorno=ctypes.c_ulong)()
            return texto
        finally:
            _metodo(d, 2, retorno=ctypes.c_ulong)()

    @staticmethod
    def _abrir_em(dialogo: int, pasta: str) -> None:
        item = P()
        try:
            ctypes.OleDLL("shell32").SHCreateItemFromParsingName(
                w.LPCWSTR(pasta), None, _guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"),
                ctypes.byref(item))
        except OSError:
            return  # a pasta não existe mais: o Windows escolhe onde começar
        _metodo(dialogo, 11, P)(item)  # SetDefaultFolder
        _metodo(item.value, 2, retorno=ctypes.c_ulong)()

    def vestir(self) -> None:
        """Aplica a barra e o ícone do tema. Chame de novo quando o tema mudar."""
        if hwnd := self._hwnd:
            _pintar_barra(hwnd, self._tema())
            u.InvalidateRect(hwnd, None, True)
            # O grupo espera a resposta da janela: aqui, travaria quem pediu a troca
            threading.Thread(target=self._trocar_icone, args=(hwnd,), name="icone",
                             daemon=True).start()

    # --- thread da janela ---

    def _rodar(self, rota: str) -> None:
        if not self._abrindo.acquire(blocking=False):
            return  # já está abrindo: um segundo clique não cria outra
        try:
            dll = _motor()
            if not dll:
                log.warning("WebView2 não encontrado; abrindo no navegador padrão")
                os.startfile(self._url(rota))
                return
            ctypes.WinDLL("ole32").CoInitializeEx(None, 2)  # o WebView2 exige STA
            self._criar()
            self._carregar(dll, rota)
            msg = w.MSG()
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                u.TranslateMessage(ctypes.byref(msg))
                u.DispatchMessageW(ctypes.byref(msg))
            log.debug("Janela fechada")
        except Exception:
            log.exception("A janela falhou; abrindo no navegador padrão")
            if self._hwnd:
                u.DestroyWindow(self._hwnd)
            os.startfile(self._url(rota))
        finally:
            self._hwnd = self._controle = 0
            self._abrindo.release()

    def _criar(self) -> None:
        proc = _PROC(self._mensagem)
        self._vivos = [proc]
        classe = f"{CLASSE}{id(proc)}"
        dados = _Classe(0, proc, 0, 0, None, None, None, None, None, classe)
        if not u.RegisterClassW(ctypes.byref(dados)):
            raise ctypes.WinError()
        x, y, largura, altura, maximizada = _lembrar_posicao()
        hwnd = u.CreateWindowExW(0, classe, TITULO, 0x00CF0000, x, y, largura, altura,
                                 None, None, None, None)
        if not hwnd:
            raise ctypes.WinError()
        self._hwnd = hwnd
        _pintar_barra(hwnd, self._tema())
        self._trocar_icone(hwnd)
        u.ShowWindow(hwnd, 3 if maximizada else 5)
        u.SetForegroundWindow(hwnd)

    def _carregar(self, dll: Path, rota: str) -> None:
        def com_ambiente(erro: int, ambiente: int) -> None:
            if erro:
                return self._desistir(erro, rota)
            _metodo(ambiente, 3, w.HWND, P)(self._hwnd, controle.endereco)

        def com_controle(erro: int, objeto: int) -> None:
            if erro or not self._hwnd:
                return self._desistir(erro, rota)
            _metodo(objeto, 1, retorno=ctypes.c_ulong)()  # AddRef: será usado depois daqui
            self._controle = objeto
            self._ajustar()
            pagina = P()
            _metodo(objeto, 25, P)(ctypes.byref(pagina))
            opcoes = P()
            _metodo(pagina.value, 3, P)(ctypes.byref(opcoes))
            _metodo(opcoes.value, 10, w.BOOL)(False)  # barra de status com endereços
            _metodo(opcoes.value, 12, w.BOOL)(False)  # ferramentas de desenvolvedor
            _metodo(pagina.value, 5, w.LPCWSTR)(self._url(rota))
            _metodo(objeto, 12, ctypes.c_int)(0)  # foco no conteúdo
            log.debug("Janela aberta")

        ambiente, controle = _Ouvinte(com_ambiente), _Ouvinte(com_controle)
        self._vivos += [ambiente, controle]
        # Evita o clarão branco antes de a página aparecer
        os.environ["WEBVIEW2_DEFAULT_BACKGROUND_COLOR"] = (
            "0xFF000000" if self._tema() == "escuro" else "0xFFFFFFFF")
        criar = ctypes.WinDLL(str(dll)).CreateWebViewEnvironmentWithOptionsInternal
        criar.restype = ctypes.HRESULT
        criar.argtypes = [ctypes.c_bool, ctypes.c_int, w.LPCWSTR, P, P]
        caminhos.PERFIL.mkdir(parents=True, exist_ok=True)
        criar(True, 0, str(caminhos.PERFIL), None, ambiente.endereco)

    def _desistir(self, erro: int, rota: str) -> None:
        if self._hwnd:  # sem ela, foi fechada antes de terminar de abrir
            log.error("O WebView2 não abriu (0x%08X); usando o navegador padrão",
                      erro & 0xFFFFFFFF)
            u.DestroyWindow(self._hwnd)
            os.startfile(self._url(rota))

    def _ajustar(self) -> None:
        area = w.RECT()
        u.GetClientRect(self._hwnd, ctypes.byref(area))
        _metodo(self._controle, 6, w.RECT)(area)

    def _mensagem(self, hwnd: int, msg: int, a: int, b: int) -> int:
        try:
            if msg == WM_ERASEBKGND:
                area, pincel = w.RECT(), gdi.CreateSolidBrush(BARRA[self._tema()][0])
                u.GetClientRect(hwnd, ctypes.byref(area))
                u.FillRect(a, ctypes.byref(area), pincel)
                gdi.DeleteObject(pincel)
                return 1
            if msg == WM_GETMINMAXINFO:
                escala = (u.GetDpiForWindow(hwnd) or 96) / 96
                limites = ctypes.cast(b, ctypes.POINTER(w.POINT * 5))[0]
                limites[3] = w.POINT(round(LARGURA_MIN * escala), round(ALTURA_MIN * escala))
                return 0
            if msg == WM_DESTROY:
                _guardar_posicao(hwnd)
                controle, self._controle, self._hwnd = self._controle, 0, 0
                if controle:
                    _metodo(controle, 24)()
                    _metodo(controle, 2, retorno=ctypes.c_ulong)()
                u.PostQuitMessage(0)
                return 0
            if self._controle:
                if msg == WM_SIZE and a != 1:  # 1 = minimizada, sem área
                    self._ajustar()
                elif msg == WM_MOVE:
                    _metodo(self._controle, 23)()
                elif msg == WM_SETFOCUS:
                    _metodo(self._controle, 12, ctypes.c_int)(0)
        except Exception:
            log.exception("Falha na janela (mensagem 0x%X)", msg)
        return u.DefWindowProcW(hwnd, msg, a, b)

    def _trocar_icone(self, hwnd: int) -> None:
        """Só aparência: se o Windows recusar, a janela fica com um ícone genérico."""
        icone = str(caminhos.ASSETS / f"app-{self._tema()}.ico")
        try:
            _definir_icone(hwnd, icone)
            _definir_grupo(hwnd, icone)
        except OSError as e:
            log.warning("O Windows recusou o ícone da janela: %s", e)


def _lembrar_posicao() -> tuple[int, int, int, int, bool]:
    escala = u.GetDpiForSystem() / 96
    tela = w.RECT()
    u.SystemParametersInfoW(0x30, 0, ctypes.byref(tela), 0)  # área sem a barra de tarefas
    largura = min(round(LARGURA * escala), tela.right - tela.left)
    altura = min(round(ALTURA * escala), tela.bottom - tela.top)
    padrao = (tela.left + (tela.right - tela.left - largura) // 2,
              tela.top + (tela.bottom - tela.top - altura) // 2, largura, altura, False)
    try:
        x, y, largura, altura, maximizada = json.loads(
            caminhos.POSICAO.read_text(encoding="utf-8"))
        area = w.RECT(x, y, x + largura, y + altura)
        if min(largura, altura) > 100 and u.MonitorFromRect(ctypes.byref(area), 0):
            return x, y, largura, altura, bool(maximizada)
    except (OSError, ValueError, TypeError, ctypes.ArgumentError):
        pass  # primeira vez, arquivo estragado ou um monitor que não está mais ligado
    return padrao


def _guardar_posicao(hwnd: int) -> None:
    p = _Posicao(ctypes.sizeof(_Posicao))
    u.GetWindowPlacement(hwnd, ctypes.byref(p))
    n = p.normal
    maximizada = p.modo == 3 or bool(p.opcoes & 2)
    try:
        caminhos.POSICAO.write_text(json.dumps(
            [n.left, n.top, n.right - n.left, n.bottom - n.top, maximizada]), encoding="utf-8")
    except OSError as e:
        log.debug("Posição da janela não foi guardada: %s", e)


def _pintar_barra(hwnd: int, tema: str) -> None:
    fundo, texto, borda = BARRA[tema]
    for atributo, valor in ((20, tema == "escuro"), (35, fundo), (36, texto), (34, borda)):
        n = ctypes.c_int(valor)
        dwm.DwmSetWindowAttribute(hwnd, atributo, ctypes.byref(n), 4)


def _definir_icone(janela: int, arquivo: str) -> None:
    escala = (u.GetDpiForWindow(janela) or 96) / 96
    for tipo, lado in ((0, 16), (1, 24)):  # título e barra de tarefas
        n = round(lado * escala)
        if icone := u.LoadImageW(None, arquivo, 1, n, n, 0x10):
            u.SendNotifyMessageW(janela, WM_SETICON, tipo, icone)


def _definir_grupo(janela: int, icone: str) -> None:
    ctypes.WinDLL("ole32").CoInitializeEx(None, 0)  # recusa se a thread já iniciou: tudo bem
    loja = P()
    obter = ctypes.OleDLL("shell32").SHGetPropertyStoreForWindow
    obter.argtypes = [w.HWND, P, P]
    obter(janela, _IPROPERTYSTORE, ctypes.byref(loja))
    definir = _metodo(loja.value, 6, P, P)
    try:
        # O que abrir, com que ícone e nome, se a janela for fixada na barra.
        # O grupo (5) vai por último: é ele que faz a barra ler os outros.
        for pid, texto in ((2, f'"{caminhos.RAIZ / "Ikhnaie.bat"}"'), (3, f"{icone},0"),
                           (4, "Ikhnaie"), (5, APP)):
            definir(ctypes.byref(_Chave(_APP_USER_MODEL, pid)),
                    ctypes.byref(_Valor(VT_LPWSTR, 0, 0, 0, texto)))
    finally:
        _metodo(loja.value, 2, retorno=ctypes.c_ulong)()
