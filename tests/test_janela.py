import ctypes
import tkinter as tk
import tempfile
import unittest
from ctypes import wintypes
from pathlib import Path
from unittest import mock

from ikhnaie import caminhos, janela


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
        icone = str(caminhos.ASSETS / "app-claro.ico")
        janela._definir_icone(hwnd, icone)
        janela._definir_grupo(hwnd, icone)  # levanta OSError se o Windows recusar
        raiz.update()
        depois = u.SendMessageW(hwnd, 0x7F, 1, 0)
        self.assertTrue(depois)
        self.assertNotEqual(antes, depois)

    def test_posicao_estragada_ou_fora_da_tela_volta_ao_padrao(self):
        with tempfile.TemporaryDirectory() as p, \
                mock.patch.object(caminhos, "POSICAO", Path(p) / "janela.json"):
            padrao = janela._lembrar_posicao()
            for ruim in ("x", "[1]", "[90000, 90000, 800, 600, false]", '["a", 1, 2, 3, 4]'):
                caminhos.POSICAO.write_text(ruim)
                self.assertEqual(janela._lembrar_posicao(), padrao)
            caminhos.POSICAO.write_text("[50, 60, 800, 600, true]")
            self.assertEqual(janela._lembrar_posicao(), (50, 60, 800, 600, True))

    def test_webview_esta_no_windows(self):
        self.assertTrue(janela._motor())
