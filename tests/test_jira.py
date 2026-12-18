import json
import threading
import unittest
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

from ikhnaie.config import Board, Config
from ikhnaie.jira import Api, ErroJira, LimiteDeUso, igual

CFG = Config(site="x.atlassian.net", email="a@b.c", token="t")
CONFIG_BOARD = {"filter": {"id": "10"}, "subQuery": {"query": ""}, "columnConfig": {"columns": [
    {"name": "Backlog", "statuses": [{"id": "1"}]},
    {"name": "Primeira resposta", "statuses": [{"id": "2"}]},
    {"name": "A Fazer", "statuses": [{"id": "3"}, {"id": "4"}]}]}}


class Servidor(BaseHTTPRequestHandler):
    """Responde por (último trecho do caminho + página)."""
    respostas: dict = {}
    pedidos: list = []

    def log_message(self, *a):
        pass

    def responder(self):
        url = urlsplit(self.path)
        consulta = {k: v[0] for k, v in parse_qs(url.query).items()}
        corpo = self.rfile.read(int(self.headers["Content-Length"] or 0))
        self.pedidos.append((self.command, url.path, consulta, self.headers["Authorization"],
                             json.loads(corpo) if corpo else None))
        codigo, cabecalhos, corpo = self.respostas[
            url.path.rsplit("/", 1)[1] + consulta.get("nextPageToken", "")]
        dados = b"" if corpo is None else json.dumps(corpo).encode()
        self.send_response(codigo)
        for k, v in {**cabecalhos, "Content-Length": str(len(dados))}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(dados)

    do_GET = do_PUT = do_POST = responder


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

    def test_busca_paginada(self):
        Servidor.respostas = {
            "jql": (200, {}, {"issues": [{"id": "1"}], "nextPageToken": "B"}),
            "jqlB": (200, {}, {"issues": [{"id": "2"}], "isLast": True})}
        self.assertEqual([i["id"] for i in self.api.buscar('x = "A B"')], ["1", "2"])
        _, _, consulta, autorizacao, _ = Servidor.pedidos[0]
        self.assertEqual(consulta["jql"], 'x = "A B"')
        self.assertEqual(autorizacao, "Basic YUBiLmM6dA==")

    def test_busca_o_ultimo_comentario_quando_a_lista_vem_cortada(self):
        Servidor.respostas = {
            "jql": (200, {}, {"issues": [
                {"id": "1", "fields": {"comment": {"total": 1, "comments": [{"id": "5"}]}}},
                {"id": "2", "fields": {"comment": {"total": 9, "comments": [{"id": "6"}]}}}]}),
            "comment": (200, {}, {"comments": [{"id": "14"}]})}
        achados = self.api.buscar("x", comentarios=True)
        self.assertEqual([i["fields"]["comment"]["comments"][0]["id"] for i in achados],
                         ["5", "14"])
        self.assertEqual(Servidor.pedidos[-1][2]["orderBy"], "-created")
        self.assertEqual(len(Servidor.pedidos), 2)

    def test_entregues_no_periodo(self):
        def feito(id_, quando):
            return {"id": id_, "fields": {"statuscategorychangedate": quando.astimezone().strftime(
                "%Y-%m-%dT%H:%M:%S.000%z")}}
        Servidor.respostas = {
            "field": (200, {}, [
                {"name": "Desenvolvedor", "schema": {"type": "user", "customId": 77}},
                {"name": "Desenvolvedor", "schema": {"type": "string", "customId": 78}},
                {"name": "Resumo"}]),
            "myself": (200, {}, {"accountId": "eu"}),
            "jql": (200, {}, {"issues": [feito("4", datetime(2026, 11, 1, 0, 1)),
                                         feito("3", datetime(2026, 10, 31, 23, 59))],
                              "nextPageToken": "B"}),
            "jqlB": (200, {}, {"issues": [feito("2", datetime(2026, 10, 1, 0, 0)),
                                          feito("1", datetime(2026, 9, 30, 23, 59))]})}
        achados = self.api.entregues(date(2026, 10, 1), date(2026, 10, 31))
        self.assertEqual([(d.day, i["id"]) for d, i in achados], [(31, "3"), (1, "2")])
        jql = Servidor.pedidos[1][2]["jql"]
        self.assertIn("(assignee = currentUser() OR cf[77] = currentUser())", jql)
        self.assertIn('>= "2026-09-30"', jql)
        self.assertIn('< "2026-11-02"', jql)
        Servidor.respostas["jql"] = (200, {}, {"issues": []})
        Servidor.respostas["myself"] = (401, {}, {})
        with self.assertRaises(ErroJira):  # vazio pode ser token inválido
            self.api.entregues(None, date(2026, 10, 31))
        self.assertEqual(sum(p[1].endswith("field") for p in Servidor.pedidos), 1)

    def test_board_e_colunas(self):
        Servidor.respostas = {
            "board": (200, {}, {"values": [{"id": 5, "name": "Suporte"},
                                           {"id": 6, "name": "Suporte antigo"}], "isLast": True}),
            "configuration": (200, {}, CONFIG_BOARD)}
        q = self.api.quadro(Board("suporte", ("primeira RESPOSTA", "Á fazer")), ("id:1",))
        self.assertEqual(q.colunas, {"2": "Primeira resposta", "3": "A Fazer", "4": "A Fazer"})
        self.assertEqual(q.jql, 'filter = 10 AND status IN (2, 3, 4) AND (assignee = currentUser()'
                         ' OR assignee IS EMPTY OR assignee IN ("id:1")) ORDER BY created ASC')
        with self.assertRaises(ErroJira) as e:
            self.api.quadro(Board("Suporte", ("Feito",)), ())
        self.assertIn("Backlog, Primeira resposta, A Fazer", str(e.exception))
        with self.assertRaises(ErroJira):
            self.api.quadro(Board("Outro", ("A Fazer",)), ())

    def test_todas_as_colunas(self):
        Servidor.respostas = {
            "board": (200, {}, {"values": [{"id": 5, "name": "Suporte"}], "isLast": True}),
            "configuration": (200, {}, CONFIG_BOARD | {"columnConfig": {"columns": [
                *CONFIG_BOARD["columnConfig"]["columns"],
                {"name": "Feito", "statuses": [{"id": "8"}]}]}}),
            "status": (200, {}, [{"id": "3", "statusCategory": {"key": "new"}},
                                 {"id": "8", "statusCategory": {"key": "done"}}])}
        q = self.api.quadro(Board("Suporte", ("Todas",), alertas=("a fazer",)), ())
        self.assertEqual(list(dict.fromkeys(q.colunas.values()))[-2:],
                         ["Primeira resposta", "A Fazer"])
        self.assertNotIn("8", q.colunas)
        self.assertIn("status IN (1, 2, 3, 4)", q.jql)
        # Escrita pelo nome, a coluna de concluídos aparece
        self.assertEqual(self.api.quadro(Board("Suporte", ("Feito",)), ()).colunas,
                         {"8": "Feito"})
        self.assertEqual(q.alertas, ("A Fazer",))
        with self.assertRaises(ErroJira):
            self.api.quadro(Board("Suporte", ("todas",), alertas=("Nada",)), ())

    def completo(self, **campos):
        Servidor.pedidos.clear()
        Servidor.respostas = {
            "7": (200, {}, {"id": "7", "key": "A-7", "fields": {
                "status": {"id": "1", "name": "Fazendo"}, "tam": {"id": "11", "value": "P"},
                **campos},
                "editmeta": {"fields": {
                    "tam": {"name": "Tamanho", "schema": {"type": "option"}, "allowedValues": [
                        {"id": "11", "value": "P"}, {"id": "12", "value": "M"}]}}},
                "transitions": [{"id": "90", "name": "Bloquear", "to": {"id": "2",
                                 "name": "Bloqueado"}, "fields": {"mot": {
                                     "name": "Motivo", "required": True,
                                     "schema": {"type": "option"},
                                     "allowedValues": [{"id": "5", "value": "Cliente"}]}}}]}),
            "comment": (201, {}, {"id": "1"}), "transitions": (204, {}, None)}

    def escritas(self):
        return [(p[0], p[1].split("/")[-1], p[4]) for p in Servidor.pedidos if p[0] != "GET"]

    def test_editar_campo(self):
        self.completo()
        self.assertEqual(self.api.editar("7", "tam", "12", "11"), "Tamanho")
        self.assertEqual(self.escritas(), [("PUT", "7", {"fields": {"tam": {"id": "12"}}})])
        for campo, valor, visto in (("tam", "12", ""), ("tam", "99", "11"), ("outro", "x", "")):
            self.completo()
            with self.subTest((campo, valor)), self.assertRaises((ErroJira, ValueError)):
                self.api.editar("7", campo, valor, visto)
            self.assertEqual(self.escritas(), [])

    def test_mover_com_os_campos_da_tela(self):
        self.completo()
        self.assertEqual(self.api.mover("7", "90", {"mot": "5"}), "Bloqueado")
        self.assertEqual(self.escritas(), [("POST", "transitions", {
            "transition": {"id": "90"}, "fields": {"mot": {"id": "5"}}})])
        for transicao, valores in (("90", {}), ("91", {"mot": "5"})):
            self.completo()
            with self.subTest(transicao), self.assertRaises(ErroJira):
                self.api.mover("7", transicao, valores)
            self.assertEqual(self.escritas(), [])

    def test_comentar(self):
        self.completo()
        self.api.comentar("7", " oi ")
        self.assertEqual(self.escritas()[0][2]["body"]["content"],
                         [{"type": "paragraph", "content": [{"type": "text", "text": "oi"}]}])
        with self.assertRaises(ValueError):
            self.api.comentar("7", "  ")
        self.assertEqual(len(self.escritas()), 1)

    def test_usuario_exige_nome_exato(self):
        Servidor.respostas = {"search": (200, {}, [{"accountId": "1", "displayName": "Rui Alves"},
                                                   {"accountId": "2", "displayName": "Rui AI"}])}
        self.assertEqual(self.api.usuario("rui ai"), "2")
        with self.assertRaises(ErroJira):
            self.api.usuario("Rui")

    def dono(self, quem):
        Servidor.respostas = {"7": (200, {}, {"fields": {"assignee": quem and {
            "accountId": quem, "displayName": quem}}}), "assignee": (204, {}, None)}
        Servidor.pedidos.clear()
        self.api.atribuir("7", "eu", ("ia",))
        return [(p[0], p[4]) for p in Servidor.pedidos if p[0] != "GET"]

    def test_atribuir(self):
        self.assertEqual(self.dono(None), [("PUT", {"accountId": "eu"})])
        self.assertEqual(self.dono("ia"), [("PUT", {"accountId": "eu"})])
        self.assertEqual(self.dono("eu"), [])

    def test_atribuir_nao_tira_de_outra_pessoa(self):
        with self.assertRaises(ErroJira) as e:
            self.dono("Bia")
        self.assertIn("já está com Bia", str(e.exception))
        self.assertEqual([p[0] for p in Servidor.pedidos], ["GET"])

    def test_erros(self):
        for codigo, cabecalhos, corpo, erro in (
                (400, {}, {"errorMessages": ["campo X não existe"]}, ErroJira),
                (401, {}, {}, ErroJira), (403, {}, {}, ErroJira), (404, {}, {}, ErroJira),
                (429, {"Retry-After": "7"}, {}, LimiteDeUso), (503, {}, {}, OSError)):
            with self.subTest(codigo), self.assertRaises(erro) as e:
                Servidor.respostas = {"myself": (codigo, cabecalhos, corpo)}
                self.api.eu()
            if codigo == 400:
                self.assertIn("campo X não existe", str(e.exception))

    def test_detalhes_traz_os_comentarios(self):
        def adf(t):
            return {"type": "doc", "content": [{"type": "paragraph", "content": [
                {"type": "text", "text": t}]}]}
        Servidor.respostas = {"7": (200, {}, {"id": "7", "key": "A-7", "fields": {
            "summary": "s", "created": "2026-12-15T10:00:00.000-0300", "description": adf("texto"),
            "comment": {"comments": [{"author": {"displayName": "Bia"}, "body": adf("oi")}]}}})}
        card, comentarios = self.api.detalhes("7")
        self.assertEqual((card.chave, card.texto, comentarios), ("A-7", "texto", [("Bia", "oi")]))
        self.assertIn("comment", Servidor.pedidos[0][2]["fields"])

    def test_token_nao_segue_redirecionamento(self):
        Servidor.respostas = {"myself": (302, {"Location": self.url + "outro"}, {}),
                              "outro": (200, {}, {})}
        with self.assertRaises(OSError):
            self.api.eu()
        self.assertEqual(len(Servidor.pedidos), 1)

    def test_igual(self):
        self.assertTrue(igual(" Á  FAZER", "a fazer"))
        self.assertFalse(igual("A Fazer", "Fazer"))
