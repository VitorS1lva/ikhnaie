import io
import unittest
from contextlib import redirect_stdout

from ikhnaie import telas
from ikhnaie.console import Console, recortar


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
                         ["Atrelar a mim", "Abrir no Jira", "Resolver com o Claude",
                          "Resolver com o Claude dando contexto", "Voltar"])
        self.assertEqual([o.texto for o in telas.card(ESTADO, "2", 80, 20).opcoes],
                         ["Abrir no Jira", "Resolver com o Claude",
                          "Resolver com o Claude dando contexto", "Voltar"])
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


class CanalFalso:
    def __init__(self):
        self.pedidos = []

    def enviar(self, msg):
        self.pedidos.append((msg["cmd"], msg["id"]))


class TestTeclado(unittest.TestCase):
    def setUp(self):
        self.canal = CanalFalso()
        self.c = Console(self.canal)
        self.c._estado, self.c._tamanho = ESTADO, (116, 42)

    def teclar(self, teclas):
        return [self.c._tecla(t) for t in teclas][-1]

    def tela(self):
        return [p[0] for p in self.c._pilha]

    def test_numero_abre_direto(self):
        self.teclar("12")
        self.assertEqual(self.tela(), ["menu", "board", "card"])
        self.assertEqual(self.c._pilha[-1][1], "1")
        self.teclar("5")  # Voltar
        self.assertEqual(self.tela(), ["menu", "board"])
        self.assertFalse(self.teclar("\x1b4"))  # Sair

    def test_atrelar_e_encerrar_pedem_enter(self):
        self.teclar("121")
        self.assertEqual(self.canal.pedidos, [])
        self.assertIn("Enter", self.c._resposta)
        self.teclar("\r")
        self.assertEqual(self.canal.pedidos, [("atrelar", "1")])
        self.teclar("\x1b\x1b36")
        self.assertEqual(len(self.canal.pedidos), 1)
        self.teclar("2\r")
        self.assertNotIn(("encerrar", ""), self.canal.pedidos)

    def test_numero_sem_opcao_e_ignorado(self):
        self.teclar("90x")
        self.assertEqual((self.tela(), self.canal.pedidos), (["menu"], []))

    def test_erro_aparece_em_vermelho(self):
        for erro, cor in ((True, "\x1b[91m"), (False, "\x1b[38;2;190;166;120m")):
            self.c._resposta, self.c._recusado = "mensagem", erro
            tela = io.StringIO()
            with redirect_stdout(tela):
                self.c._corpo()
            self.assertIn(f"{cor}mensagem", tela.getvalue())
