import base64
import tempfile
import threading
import unittest
from pathlib import Path

from ikhnaie.conversa import ARQUIVO_DE_IMAGEM, IMAGENS_MAX, Conversa, Conversas, botao


class TestConversa(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.mensagens = []
        self.esperando = threading.Event()

    def publicar(self, msg):
        self.mensagens.append(msg)
        if msg.get("pendente"):
            self.esperando.set()

    def test_texto_em_partes_vira_uma_mensagem_so(self):
        c = Conversa("1", "A-1", "t", self.publicar)
        for texto, pronto in (("O", False), ("Olá", False), ("Olá!", True)):
            c.falar(texto, pronto)
        c.passo("Leu a")
        c.passo("Leu b")
        c.nota("fim")
        self.assertEqual([i["tipo"] for i in c.itens], ["claude", "passos", "nota"])
        self.assertEqual(c.itens[0], {"tipo": "claude", "texto": "Olá!"})
        self.assertEqual(c.itens[1]["passos"], ["Leu a", "Leu b"])
        self.assertFalse([i for i in c.itens if "andando" in i])
        versoes = [m["versao"] for m in self.mensagens]
        self.assertEqual(versoes, sorted(set(versoes)))  # a janela depende desta ordem

    def test_resposta_invalida_ou_atrasada_e_recusada(self):
        recebidas = []

        def fluxo(c):
            recebidas.append(c.perguntar([botao("a", "A")]))
            recebidas.append(c.perguntar([], "escreva"))

        todas = Conversas(self.publicar, self.pasta)
        c = todas.iniciar("1", "A-1", "t", fluxo)
        self.assertTrue(self.esperando.wait(5))
        self.esperando.clear()
        self.assertFalse(c.responder(1, {"botao": "b"}))
        self.assertFalse(c.responder(1, {"texto": "só os botões valem"}))
        self.assertFalse(todas.apagar("1"))  # em andamento
        self.assertIs(todas.iniciar("1", "A-1", "t", fluxo), c)  # não começa outra
        self.assertTrue(c.responder(1, {"botao": "a"}))
        self.assertTrue(self.esperando.wait(5))
        self.assertFalse(c.responder(1, {"botao": "a"}))
        self.assertFalse(c.responder(2, {"texto": "  "}))
        fim = [t for t in threading.enumerate() if t.name == "conversa-A-1"]
        self.assertTrue(c.responder(2, {"texto": "oi"}))
        fim[0].join(5)
        self.assertEqual(recebidas, [{"botao": "a", "campos": {}},
                                     {"texto": "oi", "imagens": []}])
        self.assertEqual(c.estado, "encerrada")
        self.assertTrue(todas.apagar("1"))
        self.assertEqual(list(self.pasta.iterdir()), [])

    def test_imagens_sao_conferidas_guardadas_e_apagadas(self):
        png = base64.b64encode(b"\x89PNG\r\n\x1a\nabc").decode()
        todas = Conversas(self.publicar, self.pasta)
        c = todas.iniciar("1", "A-1", "t", lambda c: c.perguntar([], "escreva"))
        self.assertTrue(self.esperando.wait(5))
        fim = [t for t in threading.enumerate() if t.name == "conversa-A-1"]
        svg = base64.b64encode(b"<svg onload=x>").decode()
        for ruins in ([svg], ["%%"], [7], "x", [png] * (IMAGENS_MAX + 1)):
            self.assertFalse(c.responder(1, {"texto": "oi", "imagens": ruins}))
        self.assertEqual([p.suffix for p in self.pasta.iterdir()], [".json"])
        self.assertTrue(c.responder(1, {"texto": "", "imagens": [png]}))
        fim[0].join(5)
        (nome,) = c.itens[0]["imagens"]
        self.assertRegex(nome, ARQUIVO_DE_IMAGEM)
        self.assertTrue((self.pasta / nome).exists())
        (self.pasta / "11-x.png").touch()
        self.assertTrue(todas.apagar("1"))
        self.assertEqual([p.name for p in self.pasta.iterdir()], ["11-x.png"])

    def test_pastas_e_uso(self):
        c = Conversa("1", "A-1", "t", self.publicar, self.pasta)
        c.juntar_pasta("C:/a")
        c.juntar_pasta("C:/a")
        c.juntar_pasta("C:/b")
        c.tirar_pasta("C:/a")
        c.medir({"conversa": {"tokens": 1, "limite": 2}, "semana": {"uso": 0.5}})
        self.assertEqual(self.mensagens[-1], {"tipo": "uso", "semana": {"uso": 0.5}})
        c.guardar()
        lida = Conversa.ler(self.pasta / "1.json", self.publicar)
        self.assertEqual((lida.pastas, lida.medida), (["C:/b"], {"tokens": 1, "limite": 2}))

    def test_registra_so_o_que_ficou_pronto(self):
        prontos = []
        c = Conversa("1", "A-1", "t", registrar=lambda c, item: prontos.append(dict(item)))
        c.falar("Ol", False)
        c.falar("Olá", True)
        c.falar("sem fim", False)
        c.passo("Leu a")
        c.usuario("oi")
        self.assertEqual([(i["tipo"], i.get("texto")) for i in prontos if i["tipo"] != "passos"],
                         [("claude", "Olá"), ("claude", "sem fim"), ("usuario", "oi")])

    def test_historico_sobrevive_ao_fechamento(self):
        todas = Conversas(self.publicar, self.pasta)
        todas.iniciar("1", "A-1", "t", lambda c: c.perguntar([botao("a", "A")]))
        self.assertTrue(self.esperando.wait(5))
        fim = [t for t in threading.enumerate() if t.name == "conversa-A-1"]
        todas.abandonar()
        fim[0].join(5)
        (self.pasta / "2.json").write_text("estragado")
        c = Conversas(self.publicar, self.pasta).obter("1")
        self.assertEqual(c.estado, "encerrada")
        self.assertIn("foi fechado durante", c.itens[-1]["texto"])

    def test_falha_do_fluxo_aparece_na_conversa(self):
        def fluxo(c):
            raise RuntimeError("x")

        with self.assertLogs("ikhnaie.conversa", "ERROR"):
            c = Conversas(self.publicar, self.pasta).iniciar("1", "A-1", "t", fluxo)
            for t in threading.enumerate():
                if t.name == "conversa-A-1":
                    t.join(5)
        self.assertEqual((c.estado, c.itens[-1]["nivel"]), ("encerrada", "erro"))
