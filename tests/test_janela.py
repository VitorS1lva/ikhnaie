import ctypes
import tkinter as tk
import unittest
from ctypes import wintypes

from ikhnaie import janela


class TestJanela(unittest.TestCase):
    def test_define_icone_e_grupo_de_uma_janela(self):
        raiz = tk.Tk()
        self.addCleanup(raiz.destroy)
        raiz.geometry("+-3000+-3000")
        raiz.update()
        u = ctypes.WinDLL("user32")
        u.GetAncestor.restype = wintypes.HWND
        u.SendMessageW.restype = ctypes.c_ssize_t
        hwnd = wintypes.HWND(u.GetAncestor(wintypes.HWND(raiz.winfo_id()), 2))
        antes = u.SendMessageW(hwnd, 0x7F, 1, 0)  # WM_GETICON, grande
        janela._definir_icone(hwnd)
        janela._definir_grupo(hwnd)  # levanta OSError se o Windows recusar
        raiz.update()
        depois = u.SendMessageW(hwnd, 0x7F, 1, 0)
        self.assertTrue(depois)
        self.assertNotEqual(antes, depois)
