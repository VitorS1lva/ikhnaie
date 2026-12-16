import logging
import sys
import tempfile
import threading
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from ikhnaie import caminhos, registro
from ikhnaie.config import Board, Config, ErroConfig, Vigia, carregar


class TestConfig(unittest.TestCase):
    def ler(self, texto, codificacao="utf-8"):
        with tempfile.TemporaryDirectory() as p:
            arq = Path(p) / ".env"
            arq.write_text(texto, encoding=codificacao)
            return carregar(arq)

    def test_exemplo_equivale_aos_padroes(self):
        c = carregar(caminhos.CONFIG_EXEMPLO)
        self.assertEqual(replace(c, boards=()), Config())
        self.assertEqual(c.boards, (
            Board("Bloqueios", ("Aguardando cliente", "Bloqueado"), False, "amarelo",
                  ("Aguardando cliente",)),
            Board("Suporte", ("todas",), alertas=("Primeira resposta", "A Fazer")),
            Board("Melhorias e estabilização", ("todas",), False, "verde"),
            Board("Revisão, teste e deploy", ("todas",), False, "azul")))
        self.assertEqual(c.pendencias, ["JIRA_SITE", "JIRA_EMAIL", "JIRA_TOKEN"])

    def test_coluna_de_respostas_precisa_ser_monitorada(self):
        base = "BOARD_1_NOME=S\nBOARD_1_COLUNAS=A, B\nBOARD_1_RESPOSTAS="
        self.assertEqual(self.ler(base + "b").boards[0].respostas, ("b",))
        with self.assertRaises(ErroConfig):
            self.ler(base + "C")

    def test_alerta_pode_ser_so_de_algumas_colunas(self):
        base = "BOARD_1_NOME=S\nBOARD_1_COLUNAS="
        b = self.ler(base + "A, B\nBOARD_1_ALERTA=b").boards[0]
        self.assertEqual((b.alerta, b.alertas), (True, ("b",)))
        self.assertEqual(self.ler(base + "Todas\nBOARD_1_ALERTA=X").boards[0].alertas, ("X",))
        with self.assertRaises(ErroConfig):
            self.ler(base + "A\nBOARD_1_ALERTA=nao sei")

    def test_cor_do_board_tem_padrao(self):
        c = self.ler("BOARD_1_NOME=S\nBOARD_1_COLUNAS=A\nBOARD_3_NOME=M\nBOARD_3_COLUNAS=A\n")
        self.assertEqual([b.cor for b in c.boards], ["vermelho", "verde"])

    def test_formato_do_env(self):
        c = self.ler("""# comentário
JIRA_SITE = https://Empresa.atlassian.net/browse/A-1
export JIRA_EMAIL="a@b.c"
JIRA_TOKEN=ATATT3x=#y=1  # nota
OUTROS_RESPONSAVEIS=Ana, Bia ,
POPUP_SOM=não
""", "utf-8-sig")
        self.assertEqual((c.site, c.email, c.token), ("empresa.atlassian.net", "a@b.c",
                                                      "ATATT3x=#y=1"))
        self.assertEqual((c.outros, c.som), (("Ana", "Bia"), False))

    def test_recusa_valores_invalidos(self):
        for texto in ("JIRA_SITE=https://mau.com/x.atlassian.net", "JIRA_SITE=empresa",
                      "INTERVALO_SEGUNDOS=1", "POPUP_SEGUNDOS=dez", "POPUP_SOM=talvez",
                      "LOG_NIVEL=x", "NAVEGADOR=opera", "BOARD_1_NOME=Suporte",
                      "BOARD_1_NOME=S\nBOARD_1_COLUNAS=A\nBOARD_1_ALERTA=talvez",
                      "BOARD_1_NOME=S\nBOARD_1_COLUNAS=A\nBOARD_1_COR=rosa", "linha solta"):
            with self.subTest(texto), self.assertRaises(ErroConfig):
                self.ler(texto)

    def test_vigia_percebe_gravacao_completa(self):
        with tempfile.TemporaryDirectory() as p:
            arq = Path(p) / ".env"
            arq.write_text("a")
            v = Vigia(arq)
            self.assertFalse(v.mudou())
            arq.write_text("ab")
            self.assertFalse(v.mudou())  # pode estar no meio da gravação
            arq.write_text("abc")
            self.assertFalse(v.mudou())
            self.assertTrue(v.mudou())
            v.marcar()
            self.assertFalse(v.mudou())
            arq.unlink()
            self.assertFalse(v.mudou() or v.mudou())

    def test_token_nao_aparece(self):
        self.assertNotIn("ATATT3x", repr(Config(token="ATATT3x")))
        with self.assertRaises(ErroConfig) as e:
            self.ler("ATATT3xSegredo")
        self.assertNotIn("Segredo", str(e.exception))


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
