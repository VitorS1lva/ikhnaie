import tempfile
import tkinter as tk
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from ikhnaie.alerta import Alertas
from ikhnaie.notificacoes import Invalida, Notificacoes, ler
from ikhnaie.popup import area_util
from tests.test_popup import clicar

QUINTA = datetime(2026, 12, 17, 10, 0)


def dados(**extra):
    return {"titulo": "Bater o ponto", "texto": "", "repete": "nao", "data": "2026-12-17",
            "dias": [], "dia": 1, "horas": ["12:00"]} | extra


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.arquivo = Path(pasta.name) / "novo" / "notificacoes.json"
        self.mudancas = []
        self.n = self.abrir()

    def abrir(self):
        return Notificacoes(lambda: self.mudancas.append(1), self.arquivo)

    def vencidas(self, momento):
        return [n.titulo for n in self.n.vencidas(momento)]


class TestAgenda(unittest.TestCase):
    def proximas(self, momento, quantas, **extra):
        n, saida = ler(dados(**extra)), []
        while len(saida) < quantas and (momento := n.depois_de(momento)):
            saida.append(f"{momento:%d/%m/%Y %H:%M}")
        return saida

    def test_uma_vez(self):
        self.assertEqual(self.proximas(QUINTA, 3, horas=["12:00", "09:00"]), ["17/12/2026 12:00"])

    def test_semana_com_varios_horarios(self):
        self.assertEqual(self.proximas(QUINTA, 4, repete="semana", dias=[3, 0],
                                       horas=["18:00", "09:00"]),
                         ["17/12/2026 18:00", "21/12/2026 09:00", "21/12/2026 18:00",
                          "24/12/2026 09:00"])

    def test_mes_curto_usa_o_ultimo_dia(self):
        self.assertEqual(self.proximas(datetime(2027, 1, 31, 12), 3, repete="mes", dia=31),
                         ["28/02/2027 12:00", "31/03/2027 12:00", "30/04/2027 12:00"])

    def test_dados_ruins(self):
        for extra in ({"titulo": " \n"}, {"titulo": "x" * 121}, {"texto": "x" * 1001},
                      {"repete": "ano"}, {"data": "2026-02-30"}, {"data": None},
                      {"repete": "semana"}, {"repete": "semana", "dias": [7, True]},
                      {"repete": "mes", "dia": 32}, {"repete": "mes", "dia": "5"},
                      {"horas": []}, {"horas": [""]}, {"horas": ["25:00"]}, {"horas": None}):
            with self.subTest(extra), self.assertRaises(Invalida):
                ler(dados(**extra))


class TestNotificacoes(Base):
    def test_feita_uma_vez_nao_volta(self):
        n = self.n.salvar(dados(), agora=QUINTA)
        self.assertEqual(self.vencidas(QUINTA), [])
        tarde = QUINTA + timedelta(hours=3)
        self.assertEqual(self.vencidas(tarde), ["Bater o ponto"])
        self.n.responder(n.id, True, tarde)
        self.assertEqual(self.vencidas(tarde + timedelta(days=400)), [])

    def test_adiar_por_30_minutos(self):
        n = self.n.salvar(dados(), agora=QUINTA)
        meio_dia = QUINTA.replace(hour=12)
        self.vencidas(meio_dia)
        self.n.responder(n.id, False, meio_dia)
        self.assertEqual(self.vencidas(meio_dia + timedelta(minutes=29)), [])
        self.assertEqual(self.vencidas(meio_dia + timedelta(minutes=30)), ["Bater o ponto"])

    def test_sem_resposta_sobrevive_ao_reinicio(self):
        self.n.salvar(dados(), agora=QUINTA)
        self.vencidas(QUINTA.replace(hour=12))
        self.n = self.abrir()
        self.assertEqual(self.vencidas(QUINTA.replace(hour=13)), ["Bater o ponto"])

    def test_varios_horarios_perdidos_viram_um_aviso(self):
        n = self.n.salvar(dados(repete="semana", dias=list(range(7))), agora=QUINTA)
        depois = QUINTA + timedelta(days=5)
        self.assertEqual(self.vencidas(depois), ["Bater o ponto"])
        self.n.responder(n.id, True, depois)
        self.assertEqual(self.vencidas(depois), [])
        self.assertEqual(self.vencidas(depois + timedelta(hours=2)), ["Bater o ponto"])

    def test_data_passada_e_recusada(self):
        with self.assertRaisesRegex(Invalida, "já passaram"):
            self.n.salvar(dados(horas=["09:00"]), agora=QUINTA)
        self.assertEqual(self.n.resumos(), [])

    def test_editar(self):
        n = self.n.salvar(dados(), agora=QUINTA)
        tarde = QUINTA.replace(hour=12)
        self.vencidas(tarde)
        self.n.responder(n.id, False, tarde)
        adiada = self.n.resumos()[0]["pendente"]
        self.n.salvar(dados(titulo="Outro"), n.id, tarde)  # só o texto: continua adiada
        self.assertEqual(self.n.resumos()[0]["pendente"], adiada)
        self.n.salvar(dados(data="2026-12-18"), n.id, tarde)
        self.assertIsNone(self.n.resumos()[0]["pendente"])
        self.assertEqual(self.n.resumos()[0]["proxima"], "2026-12-18T12:00:00")
        self.assertEqual(len(self.n.resumos()), 1)

    def test_desligar_e_ligar(self):
        n = self.n.salvar(dados(repete="semana", dias=[3]), agora=QUINTA)
        self.n.ligar(n.id, False)
        self.assertEqual(self.vencidas(QUINTA + timedelta(days=30)), [])
        self.n.ligar(n.id, True, QUINTA + timedelta(days=1))
        self.assertEqual(self.n.resumos()[0]["proxima"], "2026-12-24T12:00:00")

    def test_apagar(self):
        n = self.n.salvar(dados(), agora=QUINTA)
        self.n.apagar(n.id)
        self.assertEqual(self.abrir().resumos(), [])
        self.n.responder(n.id, True)  # o alerta ainda podia estar na tela
        with self.assertRaises(Invalida):
            self.n.ligar(n.id, True)

    def test_arquivo_estragado_e_guardado(self):
        self.arquivo.parent.mkdir()
        self.arquivo.write_text("estragado")
        with self.assertLogs("ikhnaie.notificar", "ERROR"):
            self.assertEqual(self.abrir().resumos(), [])
        copia, = self.arquivo.parent.glob("notificacoes-ilegivel-*.json")
        self.assertEqual(copia.read_text(), "estragado")


class TestAlertas(Base):
    """Abre o alerta de verdade por um instante, no meio da tela."""

    def setUp(self):
        super().setUp()
        self.raiz = tk.Tk()
        self.raiz.withdraw()
        self.addCleanup(self.raiz.destroy)
        self.agora = QUINTA.replace(hour=12)
        self.alertas = Alertas(self.raiz, self.responder, som=lambda: False)
        self.addCleanup(self.alertas.fechar)

    def responder(self, id_, feito):
        self.n.responder(id_, feito, self.agora)
        self.olhar()

    def olhar(self):
        self.alertas.sincronizar(self.n.vencidas(self.agora))

    def aberto(self):
        return self.alertas.aberto and self.alertas.aberto.notificacao.titulo

    def test_um_por_vez_e_os_dois_botoes(self):
        self.n.salvar(dados(titulo="a", horas=["11:00"]), agora=QUINTA)
        self.n.salvar(dados(titulo="b", texto="linha\n" * 40), agora=QUINTA)
        self.olhar()
        janela = self.alertas.aberto.janela
        self.olhar()
        self.assertIs(self.alertas.aberto.janela, janela)  # não pisca a cada conferência
        self.assertEqual(self.aberto(), "a")
        self.assertIn("Mais 1", self.alertas.aberto._fila.cget("text"))
        self.assertTrue(clicar(janela, "Já fiz"))
        self.assertEqual(self.aberto(), "b")
        self.assertTrue(clicar(self.alertas.aberto.janela, "Me notifique em 30 minutos"))
        self.assertIsNone(self.aberto())
        self.agora += timedelta(minutes=30)
        self.olhar()
        self.assertEqual(self.aberto(), "b")

    def test_fica_no_meio_da_tela(self):
        self.n.salvar(dados(), agora=QUINTA)
        self.olhar()
        self.raiz.update()
        j, area = self.alertas.aberto.janela, area_util()
        self.assertAlmostEqual(j.winfo_x() + j.winfo_width() / 2,
                               (area.left + area.right) / 2, delta=2)
        self.assertAlmostEqual(j.winfo_y() + j.winfo_height() / 2,
                               (area.top + area.bottom) / 2, delta=2)

    def test_acompanha_o_que_muda_na_janela(self):
        n = self.n.salvar(dados(), agora=QUINTA)
        self.olhar()
        self.n.salvar(dados(titulo="Corrigido"), n.id, self.agora)
        self.olhar()
        self.assertEqual(self.aberto(), "Corrigido")
        self.n.apagar(n.id)
        self.olhar()
        self.assertIsNone(self.aberto())
