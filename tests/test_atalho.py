import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ikhnaie import atalho


class TestAtalho(unittest.TestCase):
    def test_cria_uma_vez_e_refaz_se_a_pasta_mudou(self):
        with tempfile.TemporaryDirectory() as pasta:
            lnk = Path(pasta) / "Ikhnaie.lnk"
            lnk.write_bytes(b"atalho de outra pasta")
            atalho.garantir(lnk)
            self.assertIn(str(atalho.ICONE).encode("utf-16-le"), lnk.read_bytes())
            with mock.patch.object(atalho.subprocess, "run") as run:
                atalho.garantir(lnk)
            run.assert_not_called()

    def test_icone_existe(self):
        self.assertTrue(atalho.ICONE.exists())
