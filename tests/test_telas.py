import unittest

from ikhnaie import telas
from ikhnaie.console import recortar


def card(id_, coluna, dono="", meu=False, texto=""):
    return {"id": id_, "chave": f"A-{id_}", "resumo": "r", "titulo": f"A-{id_}  r",
            "coluna": coluna, "responsavel": dono, "meu": meu, "texto": texto, "autor": "Bia",
            "quando": "hoje", "campos": [["Coluna", coluna]]}


ESTADO = {"pausado": False, "situacao": "ok", "boards": [
    {"nome": "Suporte", "colunas": ["Primeira", "Fazer"],
     "cards": [card("1", "Fazer"), card("2", "Primeira", "Ana", True), card("3", "", "IA")]},
    {"nome": "Melhorias", "colunas": ["Fazer"], "cards": []}]}


class TestTelas(unittest.TestCase):
    def test_menu(self):
        ops = telas.menu(ESTADO).opcoes
        self.assertEqual([o.texto for o in ops], ["Suporte", "Melhorias", "Opções", "Sair"])
        self.assertEqual(ops[0].detalhe, "3 cards em Primeira e Fazer (2 para pegar)")

    def test_board_segue_a_ordem_das_colunas_e_nao_esconde_cards(self):
        ops = telas.board(ESTADO, 0).opcoes
        self.assertEqual([o.alvo for o in ops], ["2", "1", "3", ""])
        self.assertIn("você", ops[0].texto)
        self.assertIn("sem responsável", ops[1].texto)
        self.assertIsNone(telas.board(ESTADO, 5))

    def test_card(self):
        self.assertEqual([o.texto for o in telas.card(ESTADO, "1", 80, 20).opcoes],
                         ["Atrelar a mim", "Abrir no Jira", "Voltar"])
        self.assertEqual([o.texto for o in telas.card(ESTADO, "2", 80, 20).opcoes],
                         ["Abrir no Jira", "Voltar"])
        self.assertIn("saiu", telas.card(ESTADO, "99", 80, 20).titulo)

    def test_descricao_longa_cabe_na_altura(self):
        estado = {"boards": [{"cards": [card("1", "F", texto="palavra " * 900)]}]}
        t = telas.card(estado, "1", 60, 15)
        self.assertLessEqual(len(t.linhas) + len(t.opcoes), 15)
        self.assertEqual(t.linhas[-1][0], "… continua no Jira")

    def test_recortar_mantem_a_escolhida_visivel(self):
        blocos = [[str(i)] for i in range(30)]
        for escolhida in (0, 15, 29):
            visiveis = recortar(blocos, escolhida, 7)
            self.assertEqual(len(visiveis), 7)
            self.assertIn(str(escolhida), visiveis)
