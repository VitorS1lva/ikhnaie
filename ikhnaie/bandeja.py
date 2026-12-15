"""Ícone na bandeja do Windows, feito direto na API do sistema (ctypes)."""
from __future__ import annotations

import ctypes
import threading
import winreg
from ctypes import wintypes as w
from typing import Callable

from . import caminhos, registro

log = registro.obter("bandeja")

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

WM_DESTROY, WM_CLOSE, WM_ENDSESSION, WM_SETTINGCHANGE = 0x02, 0x10, 0x16, 0x1A
WM_LBUTTONUP, WM_RBUTTONUP = 0x202, 0x205
WM_BANDEJA, WM_ATUALIZAR = 0x8001, 0x8002
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP = 1, 2, 4


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", w.HINSTANCE), ("hIcon", w.HICON),
                ("hCursor", w.HANDLE), ("hbrBackground", w.HBRUSH), ("lpszMenuName", w.LPCWSTR),
                ("lpszClassName", w.LPCWSTR)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("hWnd", w.HWND), ("uID", w.UINT), ("uFlags", w.UINT),
                ("uCallbackMessage", w.UINT), ("hIcon", w.HICON), ("szTip", w.WCHAR * 128),
                ("dwState", w.DWORD), ("dwStateMask", w.DWORD), ("szInfo", w.WCHAR * 256),
                ("uVersion", w.UINT), ("szInfoTitle", w.WCHAR * 64), ("dwInfoFlags", w.DWORD),
                ("guidItem", ctypes.c_uint32 * 4), ("hBalloonIcon", w.HICON)]


def _prototipo(dll, nome, retorno, *args) -> None:
    f = getattr(dll, nome)
    f.restype, f.argtypes = retorno, args


_int = ctypes.c_int
_prototipo(kernel32, "GetModuleHandleW", w.HMODULE, w.LPCWSTR)
_prototipo(user32, "RegisterClassW", w.ATOM, ctypes.POINTER(WNDCLASSW))
_prototipo(user32, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
           _int, _int, _int, _int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
_prototipo(user32, "DefWindowProcW", LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_prototipo(user32, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_prototipo(user32, "DestroyWindow", w.BOOL, w.HWND)
_prototipo(user32, "SetForegroundWindow", w.BOOL, w.HWND)
_prototipo(user32, "LoadImageW", w.HANDLE, w.HINSTANCE, w.LPCWSTR, w.UINT, _int, _int, w.UINT)
_prototipo(user32, "DestroyIcon", w.BOOL, w.HICON)
_prototipo(user32, "CreatePopupMenu", w.HMENU)
_prototipo(user32, "AppendMenuW", w.BOOL, w.HMENU, w.UINT, ctypes.c_size_t, w.LPCWSTR)
_prototipo(user32, "SetMenuDefaultItem", w.BOOL, w.HMENU, w.UINT, w.UINT)
_prototipo(user32, "TrackPopupMenu", _int, w.HMENU, w.UINT, _int, _int, _int, w.HWND, w.LPVOID)
_prototipo(user32, "DestroyMenu", w.BOOL, w.HMENU)
_prototipo(shell32, "Shell_NotifyIconW", w.BOOL, w.DWORD, ctypes.POINTER(NOTIFYICONDATAW))

Itens = list[tuple[str, Callable[[], None]] | None]  # None = separador


def _barra_clara() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return bool(winreg.QueryValueEx(k, "SystemUsesLightTheme")[0])
    except OSError:
        return False


class Bandeja(threading.Thread):
    def __init__(self, menu: Callable[[], Itens], ao_clicar: Callable[[], None]) -> None:
        super().__init__(name="bandeja", daemon=True)
        self._menu, self._ao_clicar = menu, ao_clicar
        self._dica = "Ikhnaie"
        self._hwnd = self._icone = None
        self._visivel = False
        self._barra_criada = -1
        self._proc = WNDPROC(self._mensagem)  # referência viva enquanto a janela existir

    # --- chamados de outras threads ---

    def atualizar(self, dica: str) -> None:
        self._dica = dica
        if self._hwnd:
            user32.PostMessageW(self._hwnd, WM_ATUALIZAR, 0, 0)

    def encerrar(self) -> None:
        if self._hwnd:
            user32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)
            self.join(2)

    # --- thread da bandeja ---

    def run(self) -> None:
        inst = kernel32.GetModuleHandleW(None)
        self._barra_criada = user32.RegisterWindowMessageW("TaskbarCreated")
        classe = WNDCLASSW(lpfnWndProc=self._proc, hInstance=inst, lpszClassName="IkhnaieBandeja")
        user32.RegisterClassW(ctypes.byref(classe))
        # Janela comum (oculta), e não "message-only": só assim recebe TaskbarCreated
        self._hwnd = user32.CreateWindowExW(0, "IkhnaieBandeja", "Ikhnaie bandeja", 0, 0, 0, 0, 0,
                                            None, None, inst, None)
        if not self._hwnd:
            log.error("Não foi possível criar a bandeja: %s",
                      ctypes.WinError(ctypes.get_last_error()))
            return
        self._trocar_icone()
        msg = w.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _trocar_icone(self) -> None:
        nome = "escuro" if _barra_clara() else "claro"
        lado = user32.GetSystemMetrics(49)  # SM_CXSMICON, já na escala da tela
        novo = user32.LoadImageW(None, str(caminhos.ASSETS / f"ikhnaie-{nome}.ico"), 1,
                                 lado, lado, 0x10)
        antigo, self._icone = self._icone, novo
        self._notificar()
        if antigo:
            user32.DestroyIcon(antigo)

    def _dados(self) -> NOTIFYICONDATAW:
        d = NOTIFYICONDATAW(hWnd=self._hwnd, uID=1, uFlags=NIF_MESSAGE | NIF_ICON | NIF_TIP,
                            uCallbackMessage=WM_BANDEJA, hIcon=self._icone,
                            szTip=self._dica[:127])
        d.cbSize = ctypes.sizeof(d)
        return d

    def _notificar(self) -> None:
        d = self._dados()
        if self._visivel and shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(d)):
            return
        self._visivel = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(d)))
        if self._visivel:
            log.debug("Ícone na bandeja")
        else:
            log.warning("A barra de tarefas ainda não aceitou o ícone")

    def _mensagem(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_BANDEJA:
                if lp == WM_LBUTTONUP:
                    self._ao_clicar()
                elif lp == WM_RBUTTONUP:
                    self._abrir_menu()
                return 0
            if msg == WM_ATUALIZAR:
                self._notificar()
                return 0
            if msg == self._barra_criada:  # o Explorer reiniciou e esqueceu o ícone
                self._visivel = False
                self._notificar()
                return 0
            if msg == WM_SETTINGCHANGE:
                self._trocar_icone()
            elif msg == WM_ENDSESSION and wp:
                log.info("O Windows está encerrando a sessão do usuário")
            elif msg == WM_CLOSE:
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._dados()))
                user32.DestroyWindow(hwnd)
                return 0
            elif msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
        except Exception:
            log.exception("Falha na bandeja")
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def _abrir_menu(self) -> None:
        itens = self._menu()
        menu = user32.CreatePopupMenu()
        for i, item in enumerate(itens, 1):
            if item:
                user32.AppendMenuW(menu, 0, i, item[0])
            else:
                user32.AppendMenuW(menu, 0x800, 0, None)
        user32.SetMenuDefaultItem(menu, 1, 0)
        ponto = w.POINT()
        user32.GetCursorPos(ctypes.byref(ponto))
        user32.SetForegroundWindow(self._hwnd)  # sem isso o menu não fecha ao clicar fora
        # RETURNCMD | RIGHTBUTTON | BOTTOMALIGN
        escolha = user32.TrackPopupMenu(menu, 0x0100 | 0x0002 | 0x0020, ponto.x, ponto.y, 0,
                                        self._hwnd, None)
        user32.DestroyMenu(menu)
        if escolha:
            itens[escolha - 1][1]()
