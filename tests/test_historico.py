import logging
import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from ikhnaie import historico, registro
from ikhnaie.card import Card
from ikhnaie.historico import Historico

INICIO = datetime(2026, 1, 10, 9)
CARD = Card("A-1  Relatório", id="1", chave="A-1", resumo="Relatório", origem="Suporte",
            campos=[("Prioridade", "P1 - Crítica")])


class TestHistorico(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.arquivo = Path(pasta.name) / "dados" / "historico.db"
        self.publicados = []
        self.h = self.abrir()

    def abrir(self, inicio=INICIO):
        h = Historico(inicio, self.publicados.append, self.arquivo)
        self.addCleanup(h.close)
        return h

    def textos(self, h=None, **filtros):
        return [e["texto"] for e in (h or self.h).consultar(**filtros)["eventos"]]

    def test_sessao_atual_por_padrao_e_pesquisa_em_todas(self):
        self.h.registrar("Push em fix/A-1", "claude", "1", "A-1", "Relatório de férias", "portal")
        self.h.close()
        h = self.abrir(INICIO + timedelta(days=1))
        h.registrar("Tema: claro", "programa")
        self.assertEqual(self.textos(h), ["Tema: claro"])
        self.assertEqual(self.textos(h, todas=True), ["Tema: claro", "Push em fix/A-1"])
        for busca in ("FERIAS", "férias a-1", "Portal", "rela push"):
            self.assertEqual(self.textos(h, busca=busca), ["Push em fix/A-1"], busca)
        for busca in ("portal tema", "%", "_", "' OR 1 --"):
            self.assertEqual(self.textos(h, busca=busca), [], busca)
        self.assertEqual(self.textos(h, busca="tema", tipo="claude"), [])

    def test_recebe_do_log_com_o_card_e_sem_segredos(self):
        log = logging.Logger("teste")
        log.addHandler(self.h)
        log.debug("detalhe")
        log.info("A-1: nada", extra=registro.no_historico("Nada a fazer", CARD))
        log.warning("Falhou com ATATT3xabc")
        self.assertEqual([(e["tipo"], e["card"], e["texto"])
                          for e in self.h.consultar()["eventos"]],
                         [("erro", "", "Falhou com ATATT***"), ("card", "A-1", "Nada a fazer")])
        self.assertEqual([m["evento"]["id"] for m in self.publicados], [1, 2])

    def test_erro_repetido_entra_uma_vez(self):
        for texto in ("sem rede", "sem rede", "voltou", "sem rede"):
            self.h.registrar(texto, "erro")
        self.assertEqual(self.textos(), ["sem rede", "voltou", "sem rede"])

    def test_card_que_ja_estava_no_board_entra_uma_vez(self):
        self.h.conhecer([CARD, Card("Exemplo")])
        self.h.close()
        h = self.abrir(INICIO + timedelta(days=1))
        h.conhecer([CARD])
        self.assertEqual(self.textos(h, todas=True),
                         ["Já estava em Suporte: P1 - Crítica, sem responsável"])

    def test_paginas(self):
        for i in range(historico.PAGINA + 5):
            self.h.registrar(f"n{i}", "programa")
        r = self.h.consultar()
        self.assertEqual((len(r["eventos"]), r["mais"]), (historico.PAGINA, True))
        r = self.h.consultar(antes=r["eventos"][-1]["id"])
        self.assertEqual(([e["texto"] for e in r["eventos"]], r["mais"]),
                         (["n4", "n3", "n2", "n1", "n0"], False))

    def test_apagar(self):
        self.h.registrar("segredo antigo", "programa", quando=INICIO.timestamp() - 1)
        self.h.registrar("novo", "programa", quando=INICIO.timestamp())
        self.h.registrar("mensagem reservada", "claude", "1", "A-1", autor="voce")
        self.h.registrar("Push", "claude", "1", "A-1")
        self.assertEqual(self.h.apagar_antes(INICIO), 1)
        self.h.esquecer_conversa("1")
        self.assertEqual(self.textos(), ["Push", "novo"])
        self.assertEqual(self.h.resumo()["total"], 2)
        for apagado in (b"segredo antigo", b"mensagem reservada"):
            self.assertNotIn(apagado, self.arquivo.read_bytes())

    def test_banco_estragado_e_guardado_e_recomeca(self):
        self.h.close()
        self.arquivo.write_bytes(b"isto nao e um banco" * 100)
        with self.assertLogs("ikhnaie.historico", "ERROR"):
            h = self.abrir()
        h.registrar("oi", "programa")
        self.assertEqual(self.textos(h), ["oi"])
        self.assertEqual(len(list(self.arquivo.parent.glob("historico-ilegivel-*.db"))), 1)

    def test_falha_ao_gravar_nao_derruba_nem_se_repete(self):
        self.h._banco.close()
        log = logging.getLogger("ikhnaie")
        log.addHandler(self.h)
        self.addCleanup(log.removeHandler, self.h)
        with self.assertLogs("ikhnaie.historico", "ERROR") as vistos:
            log.addHandler(self.h)
            self.h.registrar("a", "programa")
            self.h.registrar("b", "programa")
        self.assertEqual(len(vistos.output), 1)
        with self.assertRaises(sqlite3.Error):
            self.h.consultar()

    def test_varias_threads(self):
        ts = [threading.Thread(target=lambda i=i: [self.h.registrar(f"{i}-{n}", "programa")
                                                   for n in range(20)]) for i in range(5)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(20)
        self.assertEqual(self.h.resumo()["total"], 100)


if __name__ == "__main__":
    unittest.main()
