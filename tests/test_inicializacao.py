import unittest
import winreg
from unittest import mock

from ikhnaie import inicializacao

TESTE = r"Software\IkhnaieTeste"


class TestInicializacao(unittest.TestCase):
    def setUp(self):
        # Chaves à parte: a inicialização de verdade de quem roda o teste não é tocada
        for nome, chave in (("_RUN", "Run"), ("_APROVADOS", "Aprovados")):
            troca = mock.patch.object(inicializacao, nome, rf"{TESTE}\{chave}")
            troca.start()
            self.addCleanup(troca.stop)
            winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{TESTE}\{chave}").Close()
        self.addCleanup(self.limpar)

    def limpar(self):
        for chave in (rf"{TESTE}\Run", rf"{TESTE}\Aprovados", TESTE):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, chave)

    def gravar(self, chave, tipo, valor):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{TESTE}\{chave}") as k:
            winreg.SetValueEx(k, inicializacao.NOME, 0, tipo, valor)

    def test_liga_e_desliga(self):
        self.assertFalse(inicializacao.ligada())
        inicializacao.definir(True)
        self.assertTrue(inicializacao.ligada())
        inicializacao.definir(False)
        inicializacao.definir(False)
        self.assertFalse(inicializacao.ligada())

    def test_respeita_o_gerenciador_de_tarefas(self):
        inicializacao.definir(True)
        self.gravar("Aprovados", winreg.REG_BINARY, b"\x03" + bytes(11))
        inicializacao.corrigir()
        self.assertFalse(inicializacao.ligada())
        inicializacao.definir(True)
        self.assertTrue(inicializacao.ligada())

    def test_corrige_so_se_a_pasta_sumiu(self):
        inicializacao.corrigir()
        self.assertFalse(inicializacao.ligada())  # desligada continua desligada
        self.gravar("Run", winreg.REG_SZ, r'"C:\p\pythonw.exe" "C:\nao existe\abrir.pyw" -x')
        inicializacao.corrigir()
        self.assertTrue(inicializacao.ligada())
        with mock.patch.object(inicializacao.Path, "exists", return_value=True):
            outra = r'"C:\p\pythonw.exe" "C:\outra\abrir.pyw" -x'
            self.gravar("Run", winreg.REG_SZ, outra)
            inicializacao.corrigir()
        self.assertEqual(inicializacao._ler(inicializacao._RUN), outra)
