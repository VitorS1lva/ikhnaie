import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ikhnaie import caminhos, janela, tema


class TestTema(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.arquivo = Path(pasta.name) / "novo" / "preferencias.json"
        troca = mock.patch.object(caminhos, "PREFERENCIAS", self.arquivo)
        troca.start()
        self.addCleanup(troca.stop)

    def test_padrao_e_escolha(self):
        self.assertEqual((tema.escolhido(), tema.em_uso()), ("claro", "claro"))
        tema.escolher("escuro")
        self.assertEqual((tema.escolhido(), tema.em_uso()), ("escuro", "escuro"))
        tema.escolher("sistema")
        self.assertIn(tema.em_uso(), tema.CORES)
        self.arquivo.write_text("estragado")
        self.assertEqual(tema.escolhido(), "claro")

    def test_cores_iguais_as_da_janela(self):
        css = (caminhos.UI / "estilo.css").read_text(encoding="utf-8").upper()
        claro, escuro = css.split('DATA-TEMA="ESCURO"')[:2]
        for parte, nome in ((claro, "claro"), (escuro, "escuro")):
            self.assertIn(f"--DESTAQUE: {tema.CORES[nome]['destaque']};", parte)
            self.assertEqual(set(tema.CORES[nome]), set(tema.CORES["claro"]))
            # A barra de título só parece parte da janela se o fundo for idêntico
            b = janela.BARRA[nome][0]
            rgb = f"#{b & 255:02X}{b >> 8 & 255:02X}{b >> 16:02X}"
            self.assertIn(f"--FUNDO: {rgb};", parte)
            for cor, valor in tema.SINAIS[nome].items():
                self.assertIn(f"--{cor}: {valor};".upper(), parte)
