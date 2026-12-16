import unittest

from ikhnaie.card import Card, cor_da_prioridade, cor_do_dono, do_jira


def p(*filhos):
    return {"type": "paragraph", "content": list(filhos)}


def t(texto, link=None):
    marcas = [{"type": "link", "attrs": {"href": link}}] if link else []
    return {"type": "text", "text": texto, "marks": marcas}


def card(descricao=None, **campos):
    return do_jira({"id": "1", "key": "ABC-7", "fields": {
        "summary": "Login  falha", "status": {"name": "A Fazer"}, "priority": None,
        "issuetype": {"name": "Suporte"}, "assignee": None, "reporter": {"displayName": "Ana"},
        "project": {"name": "Projeto"}, "created": "2026-12-15T10:00:00.000-0300",
        "description": descricao and {"type": "doc", "content": descricao}, **campos,
    }}, "x.atlassian.net")


class TestCard(unittest.TestCase):
    def test_campos(self):
        c = card(duedate="2026-12-20")
        self.assertEqual((c.titulo, c.autor, c.origem), ("ABC-7  Login falha", "Ana", "Projeto"))
        self.assertEqual(c.campos, [("Status", "A Fazer"), ("Tipo", "Suporte"),
                                    ("Responsável", "ninguém"), ("Prazo", "20/12/2026")])
        self.assertEqual(c.permalink, "https://x.atlassian.net/browse/ABC-7")
        self.assertEqual(c.texto, "")

    def test_cores(self):
        self.assertEqual([cor_do_dono(c) for c in (
            Card("", meu=True, responsavel="Eu"), Card(""), Card("", responsavel="Bia"))],
            ["verde", "vermelho", "amarelo"])
        for cor, nomes in {"vermelho": ("P1 - Crítica", "p2"), "amarelo": ("P3 - Média", "P4"),
                           "azul": ("P5", "P10", "Alta", "")}.items():
            self.assertEqual({cor_da_prioridade(n) for n in nomes}, {cor})

    def test_descricao(self):
        c = card([
            p(t("Oi "), {"type": "mention", "attrs": {"text": "@Bia"}}, t(", veja "),
              t("o painel", "https://exemplo.com")),
            {"type": "bulletList", "content": [
                {"type": "listItem", "content": [p(t("um")), {"type": "orderedList", "content": [
                    {"type": "listItem", "content": [p(t("dentro"))]}]}]},
                {"type": "listItem", "content": [p(t("dois"))]}]},
            {"type": "mediaSingle", "content": [{"type": "media", "attrs": {}}]},
            {"type": "tipoNovo", "content": [p(t("fim"))]}])
        self.assertEqual(c.texto, "Oi @Bia, veja o painel\n• um\n   1. dentro\n• dois\n[anexo]\nfim")
        self.assertEqual(c.links, [("o painel", "https://exemplo.com")])

    def test_link_perigoso_e_caracteres_de_controle(self):
        c = card([p(t("clique", "file:///C:/x.exe"))], summary="a\x1b[2Jb")
        self.assertEqual(c.links, [])
        self.assertNotIn("\x1b", c.titulo)

    def test_coluna_e_dono(self):
        issue = {"id": 7, "key": "A-1", "fields": {
            "summary": "s", "created": "2026-12-15T10:00:00.000-0300",
            "assignee": {"accountId": "eu", "displayName": "Ana"}}}
        c = do_jira(issue, "x.atlassian.net", "A Fazer", "eu")
        self.assertEqual((c.id, c.coluna, c.meu, c.responsavel), ("7", "A Fazer", True, "Ana"))
        self.assertIn(("Coluna", "A Fazer"), c.campos)
        self.assertFalse(do_jira(issue, "x.atlassian.net", "A Fazer", "outro").meu)
