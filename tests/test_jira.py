import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from ikhnaie.config import Config
from ikhnaie.jira import (FALHAS_PARA_AVISAR, Api, ErroJira, Estado, LimiteDeUso, Monitor,
                          NaoEncontrado)

CFG = Config(site="x.atlassian.net", email="a@b.c", token="t")


class ApiFalsa:
    def __init__(self):
        self.filtro, self.excluidos, self.malformados = [], set(), set()
        self.erro = self.erro_acesso = None

    def conferir_acesso(self):
        if self.erro_acesso:
            raise self.erro_acesso
        return "Ana"

    def ids(self, jql):
        if self.erro:
            raise self.erro
        return [str(i) for i in self.filtro]

    def issue(self, id_):
        if int(id_) in self.excluidos:
            raise NaoEncontrado
        if int(id_) in self.malformados:
            return {"key": f"A-{id_}", "fields": None}
        return {"key": f"A-{id_}", "fields": {"summary": "s", "created":
                                              "2026-12-15T10:00:00.000-0300"}}


class TestMonitor(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.arquivo = Path(pasta.name) / "estado.json"
        self.api = ApiFalsa()
        self.cards, self.avisos, self.situacao = [], [], ""
        self.m = self.novo(CFG)

    def novo(self, cfg):
        return Monitor(cfg, lambda c: self.cards.append(c.titulo.split()[0]),
                       lambda s: setattr(self, "situacao", s), self.avisos.append,
                       lambda cfg: self.api, Estado(self.arquivo))

    def test_so_avisa_dos_novos_e_uma_vez(self):
        self.api.filtro = [1, 2]
        self.m.passo()
        self.assertEqual(self.cards, [])
        self.api.filtro = [1, 2, 3, 4]
        self.m.passo()
        self.m.passo()
        self.assertEqual(self.cards, ["A-3", "A-4"])
        self.assertEqual(self.situacao, "monitorando o Jira (4 no filtro)")

    def test_card_que_sai_e_volta_avisa_de_novo(self):
        for filtro in ([1], [], [1]):
            self.api.filtro = filtro
            self.m.passo()
        self.assertEqual(self.cards, ["A-1"])

    def test_filtro_vazio_no_inicio(self):
        self.m.passo()
        self.api.filtro = [5]
        self.m.passo()
        self.assertEqual(self.cards, ["A-5"])

    def test_reinicio_recupera_o_que_chegou_desligado(self):
        self.api.filtro = [1]
        self.m.passo()
        self.api.filtro = [1, 2]
        self.novo(CFG).passo()
        self.assertEqual(self.cards, ["A-2"])

    def test_trocar_o_filtro_nao_despeja_cards(self):
        self.m.passo()
        self.api.filtro = [1, 2, 3]
        self.novo(Config(site=CFG.site, email=CFG.email, token="t", jql="project = B")).passo()
        self.assertEqual(self.cards, [])

    def test_falha_no_meio_nao_perde_nem_repete(self):
        self.m.passo()
        self.api.filtro = [1, 2]
        original = self.api.issue

        def cair(id_):
            if id_ == "2":
                raise OSError("caiu")
            return original(id_)
        self.api.issue = cair
        with self.assertLogs("ikhnaie.jira", "WARNING"):
            self.m.passo()
        self.api.issue = original
        self.m.passo()
        self.assertEqual(self.cards, ["A-1", "A-2"])

    def test_excluido_e_malformado_nao_travam(self):
        self.m.passo()
        self.api.filtro, self.api.excluidos, self.api.malformados = [1, 2, 3], {1}, {2}
        with self.assertLogs("ikhnaie.jira", "WARNING"):
            self.m.passo()
        self.assertEqual(self.cards, ["A-2", "A-3"])

    def test_token_expirado_nao_vira_filtro_vazio(self):
        self.api.filtro = [1]
        self.m.passo()
        self.api.filtro, self.api.erro_acesso = [], ErroJira("token")
        with self.assertLogs("ikhnaie.jira", "ERROR"):
            self.m.passo()
            self.m.passo()
        self.assertEqual(self.avisos, ["token"])  # avisa uma vez só
        self.api.filtro, self.api.erro_acesso = [1], None
        self.m.passo()
        self.assertEqual(self.cards, [])

    def test_rede_so_avisa_apos_varias_falhas_e_se_recupera(self):
        self.api.erro = OSError("sem rede")
        with self.assertLogs("ikhnaie.jira", "WARNING"):
            for _ in range(FALHAS_PARA_AVISAR - 1):
                self.m.passo()
            self.assertEqual(self.avisos, [])
            espera = self.m.passo()
        self.assertEqual(len(self.avisos), 1)
        self.assertLessEqual(espera, 300)
        self.api.erro = None
        self.assertEqual(self.m.passo(), 30)

    def test_respeita_limite_de_uso(self):
        self.api.erro = LimiteDeUso(42)
        with self.assertLogs("ikhnaie.jira", "WARNING"):
            self.assertEqual(self.m.passo(), 42)

    def test_pausa_nao_perde_cards(self):
        self.m.passo()
        self.m.pausado = True
        self.api.filtro = [1]
        self.assertIsNone(self.m.passo())
        self.m.pausado = False
        self.m.passo()
        self.assertEqual(self.cards, ["A-1"])

    def test_sem_configuracao_espera(self):
        self.assertIsNone(self.novo(Config()).passo())
        self.assertIn("jira.token", self.situacao)


class Servidor(BaseHTTPRequestHandler):
    respostas: dict = {}
    pedidos: list = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        url = urlsplit(self.path)
        consulta = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.pedidos.append((url.path, consulta, self.headers["Authorization"]))
        codigo, cabecalhos, corpo = self.respostas[
            url.path.rsplit("/", 1)[1] + consulta.get("nextPageToken", "")]
        dados = json.dumps(corpo).encode()
        self.send_response(codigo)
        for k, v in {**cabecalhos, "Content-Length": str(len(dados))}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(dados)


class TestApi(unittest.TestCase):
    def setUp(self):
        servidor = HTTPServer(("127.0.0.1", 0), Servidor)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        self.url = f"http://127.0.0.1:{servidor.server_port}/"
        Servidor.respostas, Servidor.pedidos = {}, []
        self.api = Api(CFG)
        self.api._base = self.url

    def test_paginacao_e_ordem(self):
        Servidor.respostas = {
            "jql": (200, {}, {"issues": [{"id": "10"}, {"id": "9"}], "nextPageToken": "B"}),
            "jqlB": (200, {}, {"issues": [{"id": "2"}], "isLast": True})}
        self.assertEqual(self.api.ids('project = "A B"'), ["2", "9", "10"])
        _, consulta, autorizacao = Servidor.pedidos[0]
        self.assertEqual(consulta["jql"], 'project = "A B"')
        self.assertEqual(autorizacao, "Basic YUBiLmM6dA==")

    def test_erros(self):
        for codigo, cabecalhos, corpo, erro in (
                (400, {}, {"errorMessages": ["campo X não existe"]}, ErroJira),
                (401, {}, {}, ErroJira), (403, {}, {}, ErroJira), (404, {}, {}, ErroJira),
                (429, {"Retry-After": "7"}, {}, LimiteDeUso), (503, {}, {}, OSError)):
            with self.subTest(codigo), self.assertRaises(erro) as e:
                Servidor.respostas = {"myself": (codigo, cabecalhos, corpo)}
                self.api.conferir_acesso()
            if codigo == 400:
                self.assertIn("campo X não existe", str(e.exception))

    def test_token_nao_segue_redirecionamento(self):
        Servidor.respostas = {"myself": (302, {"Location": self.url + "outro"}, {}),
                              "outro": (200, {}, {})}
        with self.assertRaises(OSError):
            self.api.conferir_acesso()
        self.assertEqual(len(Servidor.pedidos), 1)
