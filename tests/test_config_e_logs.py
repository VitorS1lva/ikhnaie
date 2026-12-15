import logging
import sys
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path

from ikhnaie import caminhos, registro
from ikhnaie.config import Config, ErroConfig, carregar


class TestConfig(unittest.TestCase):
    def ler(self, texto, codificacao="utf-8"):
        with tempfile.TemporaryDirectory() as p:
            arq = Path(p) / "config.toml"
            arq.write_text(texto, encoding=codificacao)
            return carregar(arq)

    def test_exemplo_equivale_aos_padroes(self):
        self.assertEqual(carregar(caminhos.CONFIG_EXEMPLO), Config())

    def test_aceita_link_do_jira_e_bom(self):
        c = self.ler('[jira]\nsite = "https://Empresa.atlassian.net/browse/A-1"', "utf-8-sig")
        self.assertEqual(c.site, "empresa.atlassian.net")

    def test_recusa_valores_invalidos(self):
        for texto in ('[jira]\nsite = "https://mau.com/x.atlassian.net"', '[jira]\nsite = "empresa"',
                      "[jira]\nintervalo_segundos = 1",
                      '[popup]\nsom = "sim"', '[log]\nnivel = "x"', "[jira"):
            with self.subTest(texto), self.assertRaises(ErroConfig):
                self.ler(texto)

    def test_token_nao_aparece(self):
        self.assertNotIn("ATATT3x", repr(Config(token="ATATT3x")))


class TestLogs(unittest.TestCase):
    def test_arquivo_da_sessao(self):
        ganchos = sys.excepthook, threading.excepthook
        raiz = logging.getLogger("ikhnaie")
        with tempfile.TemporaryDirectory() as p:
            arq = registro.iniciar(datetime(2026, 12, 5, 9, 8, 7), Path(p))
            try:
                self.assertEqual(arq.name, "[LOG] Sessão 05-12-2026_09-08-07.log")
                registro.obter("jira").log(registro.TRACE, "token ATATT3xFf-123-abc_d=9 fim")
                registro.obter("jira").error("ops")
            finally:
                for h in list(raiz.handlers):
                    h.close()
                    raiz.removeHandler(h)
                raiz.propagate = True
                sys.excepthook, threading.excepthook = ganchos
            texto = arq.read_text(encoding="utf-8")
        self.assertIn("TRACE", texto)
        self.assertIn("ERROR", texto)
        self.assertNotIn("123-abc", texto)
