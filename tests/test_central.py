import runpy
import unittest
from unittest import mock
from xml.dom.minidom import parseString

from ikhnaie import caminhos, central, lancador
from ikhnaie.card import Card


class TestCentral(unittest.TestCase):
    def test_texto_do_card_nao_vira_xml(self):
        card = Card('A-1  <b>&"x"</b>', "]]></text><action/>" + "z" * 500, id="7", coluna="Fila")
        raiz = parseString(central.montar(card)).documentElement
        self.assertEqual(raiz.getAttribute("launch"), "ikhnaie:7")
        textos = [t.firstChild.data for t in raiz.getElementsByTagName("text")]
        self.assertEqual(textos[:2], [card.titulo, "Fila"])
        self.assertEqual(len(textos[2]), central.TEXTO_MAX)
        self.assertEqual(raiz.getElementsByTagName("action").length, 0)

    def test_exemplo_nao_tem_o_que_abrir(self):
        self.assertNotIn("launch", central.montar(Card("exemplo")))

    def test_endereco_aceita_apenas_um_id(self):
        for endereco, esperado in (("ikhnaie:104", ["104"]), ("ikhnaie:104/", ["104"]),
                                   ("ikhnaie:", []), ("ikhnaie:1&calc", []), ("outro:1", []),
                                   ("ikhnaie:1\n", [])):
            chamadas = []
            with (self.subTest(endereco), mock.patch("sys.argv", ["abrir.pyw", endereco]),
                  mock.patch.object(lancador, "mostrar", lambda i: chamadas.append(i) or 0)):
                try:
                    runpy.run_path(str(caminhos.RAIZ / "abrir.pyw"))
                except SystemExit:
                    pass
                self.assertEqual(chamadas, esperado)
