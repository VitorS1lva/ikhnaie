import unittest

from ikhnaie import ficha
from ikhnaie.card import texto_adf
from ikhnaie.jira import igual


def campo(tipo, **extra):
    return {"nome": "C", "tipo": tipo, "opcoes": [], **extra}


class TestFicha(unittest.TestCase):
    def test_texto_vai_e_volta(self):
        texto = "Oi\nveja https://x.com/a?b=1.\n\nAté"
        doc = ficha.adf(texto)
        self.assertEqual(texto_adf(doc).replace("\n\n", "\n"), texto.replace("\n\n", "\n"))
        links = [n["text"] for p in doc["content"] for n in p["content"] if n.get("marks")]
        self.assertEqual(links, ["https://x.com/a?b=1"])
        self.assertFalse(ficha._formatado(doc))
        self.assertTrue(ficha._formatado({"type": "doc", "content": [{"type": "bulletList"}]}))

    def test_valores_para_o_jira(self):
        opcoes = [{"id": "1", "nome": "A", "filhas": [{"id": "2", "nome": "B"}]}]
        for tipo, valor, esperado in (
                ("pessoa", "abc", {"accountId": "abc"}), ("pessoa", "", None),
                ("opcao", "1", {"id": "1"}), ("numero", 2.5, 2.5), ("numero", None, None),
                ("opcao_dupla", ["1", "2"], {"id": "1", "child": {"id": "2"}}),
                ("opcao_dupla", ["", ""], None), ("data", "2026-12-20", "2026-12-20"),
                ("texto", " a ", "a"), ("texto_longo", "", None)):
            with self.subTest(tipo, valor=valor):
                self.assertEqual(ficha.para_o_jira(campo(tipo, opcoes=opcoes), valor), esperado)
        for tipo, valor in (("opcao", "9"), ("numero", "x"), ("numero", True), ("data", "ontem"),
                            ("opcao_dupla", ["1", "9"]), ("texto", "a" * 256)):
            with self.subTest(tipo, valor=valor), self.assertRaises(ficha.ValorInvalido):
                ficha.para_o_jira(campo(tipo, opcoes=opcoes), valor)

    def test_le_so_os_campos_que_o_card_tem(self):
        metas = {"assignee": {"name": "Responsável", "schema": {"type": "user"}},
                 "c1": {"name": "Causa raiz", "schema": {"type": "string",
                                                         "custom": "x:textarea"}},
                 "c2": {"name": "Anexo", "schema": {"type": "array"}}}
        issue = {"fields": {"assignee": {"accountId": "eu", "displayName": "Ana"}, "c1": None},
                 "editmeta": {"fields": metas}}
        lidos = ficha.campos(issue, ("causa RAIZ", "Solução", "Anexo"), igual)
        self.assertEqual([(c["nome"], c["tipo"], c["valor"], c["rotulo"]) for c in lidos],
                         [("Responsável", "pessoa", "eu", "Ana"),
                          ("Causa raiz", "texto_longo", "", "")])
