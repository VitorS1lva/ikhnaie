import tempfile
import unittest
from pathlib import Path

from ikhnaie.config import Board, Config
from ikhnaie.jira import ErroJira, LimiteDeUso, Quadro
from ikhnaie.monitor import FALHAS_PARA_AVISAR, Estado, Monitor

CFG = Config(site="x.atlassian.net", email="a@b.c", token="t", outros=("IA",),
             boards=(Board("S", ("Fila",)), Board("M", ("Fila",))))


def issue(id_, dono=None, comentarios=(), status="3"):
    return {"id": str(id_), "key": f"A-{id_}", "fields": {
        "summary": "s", "status": {"id": status, "name": "x"},
        "created": "2026-12-15T10:00:00.000-0300",
        "assignee": dono and {"accountId": dono, "displayName": dono},
        "comment": {"total": len(comentarios), "comments": [
            {"id": str(n), "created": f"2026-12-15T{n:02}:00:00.000-0300",
             "author": {"accountId": quem, "displayName": quem}} for n, quem in comentarios]}}}


class ApiFalsa:
    def __init__(self):
        self.s, self.m, self.atribuidos = [], [], []
        self.erro = self.erro_acesso = None

    def eu(self):
        if self.erro_acesso:
            raise self.erro_acesso
        return "eu", "Ana"

    def usuario(self, nome):
        return "ia"

    def quadro(self, board, outros):
        return Quadro(board.nome, f"{board.nome} {board.colunas}", {"3": "Fila", "4": "Feito"},
                      board.respostas, board.alertas)

    def buscar(self, jql, comentarios=False):
        if self.erro:
            raise self.erro
        return self.s if jql.startswith("S") else self.m

    def atribuir(self, id_, eu, outros):
        self.atribuidos.append((id_, eu, outros))


class TestMonitor(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.arquivo = Path(pasta.name) / "estado.json"
        self.api, self.agora = ApiFalsa(), 1000.0
        self.avisos, self.falhas, self.situacao, self.telas = [], [], "", 0
        self.m = self.novo(CFG)

    def novo(self, cfg):
        def contar():
            self.telas += 1
        return Monitor(cfg, lambda c: self.avisos.append(
                           c.chave + " lembrete" * c.lembrete + " resposta" * c.resposta),
                       lambda s: setattr(self, "situacao", s), contar, self.falhas.append,
                       lambda cfg: self.api, Estado(self.arquivo), lambda: self.agora)

    def test_avisa_dos_novos_nos_dois_boards_uma_vez(self):
        self.api.s = [issue(1)]
        self.m.passo()
        self.assertEqual(self.avisos, [])
        self.api.s, self.api.m = [issue(1), issue(2)], [issue(3, "eu")]
        self.m.passo()
        self.m.passo()
        self.assertEqual(self.avisos, ["A-2", "A-3"])
        self.assertEqual([[c.chave for c in b.cards] for b in self.m.boards],
                         [["A-1", "A-2"], ["A-3"]])
        self.assertEqual(self.m.boards[0].cards[0].coluna, "Fila")

    def test_lembra_a_cada_30_min_ate_alguem_pegar(self):
        self.api.s = [issue(1), issue(2, "ia"), issue(3, "eu")]
        self.m.passo()
        self.agora += 29 * 60
        self.m.passo()
        self.assertEqual(self.avisos, [])
        self.agora += 60
        self.m.passo()
        self.m.passo()
        self.assertEqual(self.avisos, ["A-1 lembrete", "A-2 lembrete"])
        self.agora += 30 * 60
        self.api.s = [issue(1, "eu")]
        self.m.passo()
        self.assertEqual(len(self.avisos), 2)

    def test_board_sem_alerta_aparece_so_na_janela(self):
        mudo = self.novo(Config(**{**CFG.__dict__, "boards": (
            Board("S", ("Fila",)), Board("M", ("Fila",), alerta=False))}))
        mudo.passo()
        self.api.s, self.api.m = [issue(1)], [issue(2)]
        mudo.passo()
        self.agora += 30 * 60
        mudo.passo()
        self.assertEqual(self.avisos, ["A-1", "A-1 lembrete"])
        self.assertEqual([c.chave for c in mudo.boards[1].cards], ["A-2"])
        self.m.passo()  # alerta religado: nada acumulado
        self.assertEqual(len(self.avisos), 2)

    def test_retorno_visto_so_volta_com_outro_comentario(self):
        cfg = Config(**{**CFG.__dict__, "boards": (
            Board("S", ("Fila",), alerta=False, respostas=("Fila",)),)})
        m = self.novo(cfg)
        self.api.s = [issue(1, comentarios=[(1, "bia")])]
        m.passo()
        self.assertFalse(m.marcar_visto("1", "9", True))  # a janela mostrava outro comentário
        self.assertTrue(m.card("1").respondido)
        self.assertTrue(m.marcar_visto("1", "1", True))
        self.assertFalse(m.card("1").respondido)
        m.passo()
        m = self.novo(cfg)  # também vale depois de reiniciar
        m.passo()
        self.assertFalse(m.card("1").respondido)
        self.assertEqual(self.avisos, [])
        m.marcar_visto("1", "1", False)
        self.assertTrue(m.card("1").respondido)
        m.marcar_visto("1", "1", True)
        self.api.s = [issue(1, comentarios=[(1, "bia"), (2, "bia")])]
        m.passo()
        self.assertTrue(m.card("1").respondido)
        self.assertEqual(self.avisos, ["A-1 resposta"])

    def test_na_coluna_de_respostas_so_avisa_quando_outra_pessoa_comenta(self):
        cfg = Config(**{**CFG.__dict__, "boards": (
            Board("S", ("Fila",), alerta=False, respostas=("Fila",)),)})
        m = self.novo(cfg)
        # O que já estava respondido aparece na janela, sem despejar popups
        self.api.s = [issue(1, "eu", [(1, "eu")]), issue(2, None, [(1, "eu"), (2, "Bia")])]
        m.passo()
        self.assertEqual([c.respondido for c in m.boards[0].cards], [False, True])
        self.assertEqual(self.avisos, [])
        self.api.s = [issue(1, "eu", [(1, "eu"), (3, "Bia")]), self.api.s[1], issue(3)]
        self.agora += 60 * 60
        m.passo()
        m.passo()
        self.novo(cfg).passo()
        self.assertEqual(self.avisos, ["A-1 resposta"])  # uma vez, mesmo após reiniciar
        self.api.s = [issue(1, "eu", [(1, "eu"), (3, "Bia"), (4, "eu")])]
        m.passo()
        self.assertFalse(m.card("1").respondido)
        self.api.s = [issue(1, "eu", [(3, "Bia"), (4, "eu"), (5, "Bia")])]
        m.passo()
        self.assertEqual(self.avisos, ["A-1 resposta"] * 2)

    def test_so_algumas_colunas_alertam(self):
        m = self.novo(Config(**{**CFG.__dict__, "boards": (
            Board("S", ("todas",), alertas=("Fila",)),)}))
        m.passo()
        self.api.s = [issue(1), issue(2, status="4")]
        m.passo()
        self.agora += 30 * 60
        m.passo()
        self.assertEqual(self.avisos, ["A-1", "A-1 lembrete"])
        self.api.s = [issue(1, status="4"), issue(2)]  # um saiu da coluna e o outro entrou
        m.passo()
        self.assertEqual(self.avisos[2:], ["A-2"])
        self.api.s = [issue(1), issue(2)]
        m.passo()
        self.assertEqual(self.avisos[3:], ["A-1"])
        self.assertEqual(m.boards[0].colunas, ("Fila", "Feito"))

    def test_nao_avisa_do_que_quem_usa_acabou_de_mover(self):
        self.m.passo()
        self.m.vou_alterar("1")
        self.api.s = [issue(1), issue(2)]
        self.m.passo()
        self.assertEqual(self.avisos, ["A-2"])

    def test_atualizar_espera_a_consulta_terminar(self):
        self.m.start()
        self.api.s = [issue(1)]
        self.assertTrue(self.m.atualizar(10))
        self.assertEqual(self.m.card("1").chave, "A-1")
        self.api.erro = OSError("sem rede")
        self.assertFalse(self.m.atualizar(10))

    def test_lembrete_desligado(self):
        m = self.novo(Config(**{**CFG.__dict__, "lembrete": 0}))
        self.api.s = [issue(1)]
        m.passo()
        self.agora += 99999
        m.passo()
        self.assertEqual(self.avisos, [])

    def test_lembrete_sobrevive_a_reinicio(self):
        self.api.s = [issue(1)]
        self.m.passo()
        self.agora += 20 * 60
        outro = self.novo(CFG)
        self.api.s = [issue(1), issue(2)]
        outro.passo()
        self.assertEqual(self.avisos, ["A-2"])  # chegou com o programa fechado
        self.agora += 10 * 60
        outro.passo()
        self.assertEqual(self.avisos, ["A-2", "A-1 lembrete"])

    def test_card_que_sai_e_volta_avisa_de_novo(self):
        for s in ([issue(1)], [], [issue(1)]):
            self.api.s = s
            self.m.passo()
        self.assertEqual(self.avisos, ["A-1"])

    def test_atrelar_atualiza_a_lista_na_hora(self):
        self.api.s = [issue(1)]
        self.m.passo()
        antes = self.telas
        self.m.atrelar("1")
        self.assertEqual(self.api.atribuidos, [("1", "eu", ("ia",))])
        self.assertTrue(self.m.card("1").meu)
        self.assertGreater(self.telas, antes)

    def test_atrelar_antes_de_conectar(self):
        with self.assertRaises(ErroJira):
            self.m.atrelar("1")

    def test_malformado_nao_trava_nem_some(self):
        self.m.passo()
        self.api.s = [{"id": "9", "key": "A-9", "fields": None}, issue(2)]
        with self.assertLogs("ikhnaie.monitor", "ERROR"):
            self.m.passo()
        self.assertEqual(self.avisos, ["A-9", "A-2"])

    def test_token_expirado_nao_vira_lista_vazia(self):
        self.api.s = [issue(1)]
        self.m.passo()
        self.api.s, self.api.erro_acesso = [], ErroJira("token")
        with self.assertLogs("ikhnaie.monitor", "ERROR"):
            self.m.passo()
            self.m.passo()
        self.assertEqual(self.falhas, ["token"])  # avisa uma vez só
        self.api.s, self.api.erro_acesso = [issue(1)], None
        self.m.passo()
        self.assertEqual(self.avisos, [])

    def test_rede_so_avisa_apos_varias_falhas_e_se_recupera(self):
        self.api.erro = OSError("sem rede")
        with self.assertLogs("ikhnaie.monitor", "WARNING"):
            for _ in range(FALHAS_PARA_AVISAR - 1):
                self.m.passo()
            self.assertEqual(self.falhas, [])
            self.assertLessEqual(self.m.passo(), 300)
        self.assertEqual(len(self.falhas), 1)
        self.api.erro = None
        self.assertEqual(self.m.passo(), 30)

    def test_respeita_limite_de_uso(self):
        self.api.erro = LimiteDeUso(42)
        with self.assertLogs("ikhnaie.monitor", "WARNING"):
            self.assertEqual(self.m.passo(), 42)

    def test_pausa_nao_perde_cards(self):
        self.m.passo()
        self.m.pausado, self.api.s = True, [issue(1)]
        self.assertIsNone(self.m.passo())
        self.m.pausado = False
        self.m.passo()
        self.assertEqual(self.avisos, ["A-1"])

    def test_sem_configuracao_espera(self):
        self.assertIsNone(self.novo(Config()).passo())
        self.assertIn("JIRA_TOKEN", self.situacao)
