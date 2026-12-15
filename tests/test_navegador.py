import unittest
from unittest import mock

from ikhnaie import navegador

URL = "https://x.atlassian.net/browse/A-1"


class TestNavegador(unittest.TestCase):
    def abrir(self, url, escolha, chrome="C:/chrome.exe"):
        with (mock.patch.object(navegador, "_chrome", return_value=chrome),
              mock.patch.object(navegador.subprocess, "Popen") as popen,
              mock.patch.object(navegador.os, "startfile") as padrao):
            navegador.abrir(url, escolha)
        return popen.call_args and popen.call_args[0][0], padrao.call_args and padrao.call_args[0][0]

    def test_escolha(self):
        self.assertEqual(self.abrir(URL, "chrome"), (["C:/chrome.exe", URL], None))
        self.assertEqual(self.abrir(URL, "padrão"), (None, URL))

    def test_sem_chrome_usa_o_padrao(self):
        with self.assertLogs("ikhnaie.navegador", "WARNING"):
            self.assertEqual(self.abrir(URL, "chrome", None), (None, URL))

    def test_recusa_o_que_nao_e_pagina(self):
        for url in ("--load-extension=x", "file:///c:/x.exe", "calc.exe", "", None):
            with self.subTest(url), self.assertLogs("ikhnaie.navegador", "WARNING"):
                self.assertEqual(self.abrir(url, "chrome"), (None, None))
