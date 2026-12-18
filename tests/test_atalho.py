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
                with mock.patch.object(atalho.sys, "executable", r"C:\outro\python.exe"):
                    run.return_value.returncode = 0
                    atalho.garantir(lnk)
                run.assert_called_once()

    def test_atalho_antigo_que_abria_o_console_e_trocado(self):
        with tempfile.TemporaryDirectory() as pasta:
            lnk = Path(pasta) / "Ikhnaie.lnk"
            lnk.write_bytes("".join(map(str, (caminhos.RAIZ / "Ikhnaie.bat",
                                             caminhos.ASSETS / "app.ico"))).encode("utf-16-le"))
            atalho.corrigir_copias([Path(pasta)])
            dados = lnk.read_bytes()
            self.assertIn(str(caminhos.RAIZ / "abrir.pyw").encode("utf-16-le"), dados)
            self.assertNotIn("Ikhnaie.bat".encode("utf-16-le"), dados)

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
