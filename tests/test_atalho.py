import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ikhnaie import atalho, caminhos


class TestAtalho(unittest.TestCase):
    def test_refaz_so_se_a_pasta_ou_o_tema_mudou(self):
        with tempfile.TemporaryDirectory() as pasta:
            lnk = Path(pasta) / "Ikhnaie.lnk"
            lnk.write_bytes(b"atalho de outra pasta")
            for tema in ("claro", "escuro"):
                icone = caminhos.ASSETS / f"app-{tema}.ico"
                self.assertTrue(icone.exists())
                atalho.garantir(tema, lnk)
                self.assertIn(str(icone).encode("utf-16-le"), lnk.read_bytes())
            with mock.patch.object(atalho.subprocess, "run") as run:
                atalho.garantir("escuro", lnk)
            run.assert_not_called()
