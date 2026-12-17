import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ikhnaie import atalho, caminhos


class TestAtalho(unittest.TestCase):
    def test_refaz_so_se_a_pasta_mudou(self):
        with tempfile.TemporaryDirectory() as pasta:
            lnk = Path(pasta) / "Ikhnaie.lnk"
            lnk.write_bytes(b"atalho de outra pasta")
            icone = caminhos.ASSETS / "app.ico"
            self.assertTrue(icone.exists())
            atalho.garantir(lnk)
            self.assertIn(str(icone).encode("utf-16-le"), lnk.read_bytes())
            with mock.patch.object(atalho.subprocess, "run") as run:
                atalho.garantir(lnk)
            run.assert_not_called()

    def test_copias_com_icone_antigo_sao_corrigidas(self):
        with tempfile.TemporaryDirectory() as pasta:
            copia, outro = Path(pasta) / "Meu.lnk", Path(pasta) / "Outro.lnk"
            with mock.patch.object(caminhos, "ASSETS", caminhos.RAIZ / "antigo"):
                atalho.garantir(copia)
            outro.write_bytes(b"atalho de outro programa")
            icone = str(caminhos.ASSETS / "app.ico").encode("utf-16-le")
            self.assertNotIn(icone, copia.read_bytes())
            atalho.corrigir_copias([Path(pasta), Path(pasta) / "nao existe"])
            self.assertIn(icone, copia.read_bytes())
            self.assertEqual(outro.read_bytes(), b"atalho de outro programa")
