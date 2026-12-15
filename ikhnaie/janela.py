"""Dá à janela do terminal a identidade do Ikhnaie na barra de tarefas.

A janela pertence ao Windows Terminal, que mostraria o ícone dele e a agruparia com os
outros terminais. O Windows aceita que outro processo defina o ícone e o grupo dela.
"""
from __future__ import annotations

import ctypes
import threading
import time
import uuid
from ctypes import wintypes as w

from . import caminhos

APP = "Ikhnaie.Console"
ICONE = caminhos.ASSETS / "ikhnaie.ico"
WM_SETICON, IMAGE_ICON, LR_LOADFROMFILE, VT_LPWSTR = 0x80, 1, 0x10, 31


class _Chave(ctypes.Structure):  # PROPERTYKEY
    _fields_ = [("grupo", ctypes.c_byte * 16), ("pid", w.DWORD)]


class _Valor(ctypes.Structure):  # PROPVARIANT, só com texto
    _fields_ = [("tipo", w.USHORT), ("r1", w.USHORT), ("r2", w.USHORT), ("r3", w.USHORT),
                ("texto", w.LPWSTR), ("resto", ctypes.c_void_p)]


def _guid(texto: str):
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(texto).bytes_le)


_APP_USER_MODEL = _guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3")
_IPROPERTYSTORE = _guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")


def atual() -> w.HWND:
    k, u = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32")
    k.GetConsoleWindow.restype = u.GetAncestor.restype = w.HWND
    # No Windows Terminal a janela do console é fictícia; a dona dela é a real
    return w.HWND(u.GetAncestor(w.HWND(k.GetConsoleWindow()), 3))


def focar() -> None:
    u, janela = ctypes.WinDLL("user32"), atual()
    if u.IsIconic(janela):
        u.ShowWindow(janela, 9)
    u.SetForegroundWindow(janela)


def identificar() -> None:
    """Só aparência: se o Windows recusar, a janela fica com o ícone do terminal."""
    threading.Thread(target=_identificar, name="janela", daemon=True).start()


def _identificar() -> None:
    # O terminal leva um instante para ligar a janela fictícia, que é invisível, à real
    limite = time.monotonic() + 5
    while not ctypes.WinDLL("user32").IsWindowVisible(janela := atual()):
        if time.monotonic() > limite:
            return
        time.sleep(0.05)
    try:
        _definir_icone(janela)
        _definir_grupo(janela)
    except OSError:
        pass


def _definir_icone(janela: w.HWND) -> None:
    u = ctypes.WinDLL("user32")
    u.LoadImageW.restype = w.HANDLE
    u.LoadImageW.argtypes = [w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT]
    u.SendNotifyMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    u.GetDpiForWindow.argtypes = [w.HWND]
    escala = (u.GetDpiForWindow(janela) or 96) / 96
    for tipo, lado in ((0, 16), (1, 24)):  # título e barra de tarefas
        n = round(lado * escala)
        # O ícone pertence a este processo, que vive enquanto a janela estiver aberta
        if icone := u.LoadImageW(None, str(ICONE), IMAGE_ICON, n, n, LR_LOADFROMFILE):
            u.SendNotifyMessageW(janela, WM_SETICON, tipo, icone)


def _definir_grupo(janela: w.HWND) -> None:
    ctypes.WinDLL("ole32").CoInitializeEx(None, 0)  # recusa se a thread já iniciou: tudo bem
    loja = ctypes.c_void_p()
    obter = ctypes.OleDLL("shell32").SHGetPropertyStoreForWindow
    obter.argtypes = [w.HWND, ctypes.c_void_p, ctypes.c_void_p]
    obter(janela, _IPROPERTYSTORE, ctypes.byref(loja))
    tabela = ctypes.cast(loja, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    definir = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, ctypes.c_void_p,
                                 ctypes.c_void_p)(tabela[6])
    soltar = ctypes.WINFUNCTYPE(w.ULONG, ctypes.c_void_p)(tabela[2])
    try:
        # O que abrir, com que ícone e nome, se a janela for fixada na barra.
        # O grupo (5) vai por último: é ele que faz a barra ler os outros.
        for pid, texto in ((2, f'"{caminhos.RAIZ / "Ikhnaie.bat"}"'), (3, f"{ICONE},0"),
                           (4, "Ikhnaie"), (5, APP)):
            definir(loja, ctypes.byref(_Chave(_APP_USER_MODEL, pid)),
                    ctypes.byref(_Valor(VT_LPWSTR, 0, 0, 0, texto)))
    finally:
        soltar(loja)
