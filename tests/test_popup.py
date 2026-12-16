"""Abre popups de verdade por um instante, no canto da tela."""
import tkinter as tk
import unittest
from datetime import datetime
from unittest import mock

from ikhnaie import popup
from ikhnaie.card import Card, Comentario, aviso_de_resposta
from ikhnaie.config import Config


def clicar(pai, texto):
    for f in pai.winfo_children():
        if isinstance(f, tk.Label) and f.cget("text").startswith(texto):
            f.event_generate("<Button-1>")
            return True
        if clicar(f, texto):
            return True
    return False


class TestPopups(unittest.TestCase):
    def setUp(self):
        self.raiz = tk.Tk()
        self.raiz.withdraw()
        self.addCleanup(self.raiz.destroy)
        self.addCleanup(lambda: self.p.fechar_todos())
        self.central, self.agiu = [], []
        self.pedidos, self.resolvidos, self.motivo = [], [], ""
        self.p = popup.Popups(self.raiz, Config(som=False, popup_maximo=2), self.atrelar,
                              self.resolver, lambda c: self.central.append(c.id),
                              lambda c: self.agiu.append(c.id))

    def atrelar(self, card, ao_terminar):
        self.pedidos.append((card, ao_terminar))

    def resolver(self, card, com_contexto):
        self.resolvidos.append(card.id + (" contexto" * com_contexto))
        return self.motivo

    def titulos(self):
        return [a.card.titulo for a in self.p._abertos]

    def test_fila_anda_ao_fechar(self):
        for t in "abc":
            self.p.mostrar(Card(t))
        self.assertEqual(self.titulos(), ["a", "b"])
        self.assertTrue(clicar(self.p._abertos[0].janela, "✕"))
        self.assertEqual(self.titulos(), ["b", "c"])

    def test_fechar_todos(self):
        for t in "abc":
            self.p.mostrar(Card(t))
        self.assertTrue(clicar(self.p._abertos[0].janela, "Mais 1"))
        self.assertEqual(self.titulos(), [])

    def test_resposta_toma_o_lugar_do_aviso_antigo(self):
        quando = datetime(2026, 12, 16, 9, 30)
        card = Card("a", "descrição", id="1", acoes=True, permalink="https://x.com/1",
                    comentario=Comentario("9", "Bia", "Pode seguir", quando, False))
        self.p.mostrar(card)
        self.p.mostrar(aviso_de_resposta(card))
        self.assertEqual(len(self.p._abertos), 1)
        aberto = self.p._abertos[0]
        self.assertEqual(aberto.card.texto, "Pode seguir")
        self.assertFalse(clicar(aberto.janela, "Resolver"))
        with mock.patch.object(popup.navegador, "abrir") as abrir:
            self.assertTrue(clicar(aberto.janela, "Abrir no Jira"))
        abrir.assert_called_once_with("https://x.com/1", "chrome")
        self.assertEqual((self.titulos(), self.agiu), ([], ["1"]))

    def test_altura_acompanha_o_texto(self):
        self.p.mostrar(Card("a", "uma linha"))
        self.p.mostrar(Card("b", "linha\n" * 100))
        curto, longo = self.p._abertos
        self.assertLess(curto.altura, self.p.px(200))
        self.assertFalse(clicar(curto.janela, "Role para"))
        self.assertTrue(clicar(longo.janela, "Role para"))

    def test_botoes(self):
        self.p.mostrar(Card("a", campos=[("Status", "Aberto")], permalink="https://x.com/1"))
        janela = self.p._abertos[0].janela
        with mock.patch.object(popup.navegador, "abrir") as abrir:
            clicar(janela, "Abrir no Jira")
        abrir.assert_called_once_with("https://x.com/1", "chrome")
        # A área de transferência real do usuário não é tocada pelo teste
        with mock.patch.object(self.raiz, "clipboard_clear"), \
                mock.patch.object(self.raiz, "clipboard_append") as copiar:
            clicar(janela, "Copiar")
        copiar.assert_called_once_with("a\nStatus: Aberto\nhttps://x.com/1")

    def acao(self, **extra):
        self.p.mostrar(Card("A-1  x", id="1", chave="A-1", acoes=True, **extra))
        return self.p._abertos[0]

    def test_nao_fazer_nada_apos_o_tempo(self):
        self.p.cfg = Config(som=False, popup_segundos=1)
        p = self.acao()
        self.assertEqual(p._contador.cget("text"), "1 s   Não fazer nada")
        self.raiz.after(1300, self.raiz.quit)
        self.raiz.mainloop()
        self.assertEqual((self.titulos(), self.pedidos), ([], []))
        self.assertEqual((self.central, self.agiu), (["1"], []))

    def test_quem_agiu_nao_recebe_na_central(self):
        self.p.cfg = Config(som=False, popup_segundos=1)
        with mock.patch.object(popup.navegador, "abrir"):
            clicar(self.acao(permalink="https://x.com/1").janela, "Abrir no Jira")
        self.raiz.after(1300, self.raiz.quit)
        self.raiz.mainloop()
        self.assertEqual((self.titulos(), self.central, self.agiu), ([], [], ["1"]))
        for botao in ("Atrelar a mim", "Resolver sem", "1 s", "✕"):
            p = self.acao()
            self.assertTrue(clicar(p.janela, botao), botao)
            p.fechar()
        self.assertEqual(self.central, [])

    def test_aviso_sem_acoes_nao_expira(self):
        self.p.mostrar(Card("erro"))
        self.assertIsNone(self.p._abertos[0]._relogio)

    def test_atrelar_com_sucesso(self):
        p = self.acao()
        self.assertTrue(clicar(p.janela, "Atrelar a mim"))
        self.assertIsNone(p._relogio)  # o tempo não pode fechar no meio do pedido
        self.assertFalse(clicar(p.janela, "Atrelar a mim"))  # sem clique duplo
        self.pedidos[0][1](True, "A-1 atrelado a você.")
        self.assertTrue(clicar(p.janela, "A-1 atrelado"))

    def test_atrelar_com_falha_devolve_os_botoes(self):
        p = self.acao()
        clicar(p.janela, "Atrelar a mim")
        self.pedidos[0][1](False, "o card já está com Bia")
        self.assertTrue(clicar(p.janela, "Não foi possível atrelar: o card já está com Bia"))
        self.assertTrue(clicar(p.janela, "Atrelar a mim"))
        self.assertEqual(len(self.pedidos), 2)

    def test_resposta_depois_de_fechar(self):
        p = self.acao()
        clicar(p.janela, "Atrelar a mim")
        p.fechar()
        self.pedidos[0][1](True, "ok")

    def test_resolver_fecha_o_popup(self):
        clicar(self.acao().janela, "Resolver sem atrelar a mim")
        self.assertEqual((self.resolvidos, self.pedidos, self.titulos()), (["1"], [], []))
        clicar(self.acao().janela, "Resolver dando contexto")
        self.assertEqual((self.resolvidos, self.titulos()), (["1", "1 contexto"], []))

    def test_resolver_indisponivel_mostra_o_motivo(self):
        self.motivo = "Preencha RESOLVER_PASTA"
        p = self.acao()
        clicar(p.janela, "Resolver sem atrelar a mim")
        self.assertTrue(clicar(p.janela, "Preencha RESOLVER_PASTA"))
        self.assertTrue(clicar(p.janela, "40 s"))  # os outros botões continuam lá
        self.assertEqual(self.titulos(), [])

    def test_meu_card_nao_oferece_atrelar(self):
        self.assertFalse(clicar(self.acao(meu=True).janela, "Atrelar a mim"))

    def test_mesmo_card_nao_empilha(self):
        self.acao()
        self.acao()
        self.assertEqual(len(self.titulos()), 1)
