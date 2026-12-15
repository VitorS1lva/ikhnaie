"""Abre popups de verdade por um instante, no canto da tela."""
import tkinter as tk
import unittest
from unittest import mock

from ikhnaie import popup
from ikhnaie.card import Card
from ikhnaie.config import Config


def clicar(pai, texto):
    for f in pai.winfo_children():
        if isinstance(f, tk.Label) and f.cget("text").startswith(texto):
            f.event_generate("<Button-1>")
            return True
        if clicar(f, texto):
            return True
    return False


class TestPopups(unittest.TestCase):
    def setUp(self):
        self.raiz = tk.Tk()
        self.raiz.withdraw()
        self.addCleanup(self.raiz.destroy)
        self.p = popup.Popups(self.raiz, Config(som=False, max_visiveis=2))

    def titulos(self):
        return [a.card.titulo for a in self.p._abertos]

    def test_fila_anda_ao_fechar(self):
        for t in "abc":
            self.p.mostrar(Card(t))
        self.assertEqual(self.titulos(), ["a", "b"])
        self.assertTrue(clicar(self.p._abertos[0].janela, "✕"))
        self.assertEqual(self.titulos(), ["b", "c"])

    def test_fechar_todos(self):
        for t in "abc":
            self.p.mostrar(Card(t))
        self.assertTrue(clicar(self.p._abertos[0].janela, "Mais 1"))
        self.assertEqual(self.titulos(), [])

    def test_altura_acompanha_o_texto(self):
        self.p.mostrar(Card("a", "uma linha"))
        self.p.mostrar(Card("b", "linha\n" * 100))
        curto, longo = self.p._abertos
        self.assertLess(curto.altura, self.p.px(200))
        self.assertFalse(clicar(curto.janela, "Role para"))
        self.assertTrue(clicar(longo.janela, "Role para"))

    def test_botoes(self):
        self.p.mostrar(Card("a", campos=[("Status", "Aberto")], permalink="https://x.com/1"))
        janela = self.p._abertos[0].janela
        with mock.patch.object(popup.os, "startfile") as abrir:
            clicar(janela, "Abrir no Jira")
        abrir.assert_called_once_with("https://x.com/1")
        # A área de transferência real do usuário não é tocada pelo teste
        with mock.patch.object(self.raiz, "clipboard_clear"), \
                mock.patch.object(self.raiz, "clipboard_append") as copiar:
            clicar(janela, "Copiar")
        copiar.assert_called_once_with("a\nStatus: Aberto\nhttps://x.com/1")

    def test_fecha_sozinho(self):
        self.p.cfg = Config(som=False, fechar_apos=1)
        self.p.mostrar(Card("a"))
        self.raiz.after(1300, self.raiz.quit)
        self.raiz.mainloop()
        self.assertEqual(self.titulos(), [])
