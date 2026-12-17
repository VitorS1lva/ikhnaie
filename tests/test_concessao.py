"""Concessão contra um servidor simulado, com nomes inventados."""
import json
import threading
import unittest
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qsl

from ikhnaie import concessao
from ikhnaie.config import Config
from ikhnaie.rede import ErroServico


class Falso(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def responder(self, codigo, corpo="", **cabecalhos):
        dados = (corpo if isinstance(corpo, str) else json.dumps(corpo)).encode()
        self.send_response(codigo)
        for nome, valor in cabecalhos.items():
            self.send_header(nome.replace("_", "-"), valor)
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def tratar(self):
        s = self.server
        corpo = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        s.pedidos.append((self.command, self.path, corpo))
        if s.barrado:
            return self.responder(403, {"title": "Access denied", "error_code": 1010})
        if self.path == "/":
            return self.responder(200, '<input type="hidden" value="a&amp;b" name="codigo">',
                                  Set_Cookie="sessao=1; Path=/")
        if self.path == "/entrar":
            certo = ("senha", "s&nha") in parse_qsl(corpo)
            return self.responder(200, s.recusa, **({"Set_Cookie": "dentro=1; Path=/"} if certo
                                                else {}))
        if self.path in ("/perfil?n=5", "/area", "/gerar"):
            if "dentro=1" not in self.headers.get("Cookie", ""):
                return self.responder(302, Location="/")
            if self.path == "/perfil?n=5":
                return self.responder(302, Location="/area")
            return self.responder(200, "feito")
        self.responder(404)

    do_GET = do_POST = tratar


def servir():
    """O servidor e o .env que o descreve."""
    http = HTTPServer(("127.0.0.1", 0), Falso)
    http.recusa, http.barrado, http.pedidos = "{}", False, []
    threading.Thread(target=http.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{http.server_port}"
    return http, {
        "CONCESSAO_URL": url, "CONCESSAO_EMAIL": "a@b.c", "CONCESSAO_SENHA": "s&nha",
        "CONCESSAO_CSRF": "codigo", "CONCESSAO_ENTRAR": "/entrar",
        "CONCESSAO_ENTRAR_CAMPOS": "quem={email}&senha={senha}&codigo={csrf}&vazio=",
        "CONCESSAO_PREPARO": "/perfil?n=5, /area", "CONCESSAO_GERAR": "/gerar",
        "CONCESSAO_CAMPOS": "v=2&u={usuario}&c={certificado}&s[]={sistemas}&d={data}&h={hora}"
                            "&g={Grupo:2}"}


class TestConcessao(unittest.TestCase):
    def setUp(self):
        self.http, self.env = servir()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)

    def gerar(self):
        return concessao.gerar(concessao.ler(self.env), "", "cert", ["a", "b/1"],
                               datetime(2026, 12, 18, 9, 5), {"Grupo": "7"})

    def test_gerar(self):
        self.assertEqual(concessao.ler(self.env).extras, {"Grupo": "2"})
        self.assertEqual(self.gerar(), "feito")
        self.assertEqual([p[1] for p in self.http.pedidos],
                         ["/", "/entrar", "/perfil?n=5", "/area", "/gerar"])
        self.assertEqual(parse_qsl(self.http.pedidos[1][2], keep_blank_values=True),
                         [("quem", "a@b.c"), ("senha", "s&nha"), ("codigo", "a&b"),
                          ("vazio", "")])
        self.assertEqual(parse_qsl(self.http.pedidos[4][2]),
                         [("v", "2"), ("u", "a@b.c"), ("c", "cert"), ("s[]", "a"),
                          ("s[]", "b/1"), ("d", "18/12/2026"), ("h", "09:05"), ("g", "7")])

    def test_senha_errada_para_antes_de_gerar(self):
        self.env["CONCESSAO_SENHA"] = "outra"
        with self.assertRaisesRegex(ErroServico, "credenciais"):
            self.gerar()
        self.assertNotIn("/gerar", [p[1] for p in self.http.pedidos])
        self.http.recusa = {"ok": 0, "texto": "<p class='a'>IP bloqueado.</p> Usou outra"
                                              "<script>x('y')</script>"}
        with self.assertRaisesRegex(ErroServico, r"respondeu: IP bloqueado\. Usou \*\*\*$"):
            self.gerar()


    def test_bloqueio_do_site_nao_culpa_a_conta(self):
        self.http.barrado = True
        with self.assertRaisesRegex(ErroServico, "antes de conferir a conta"):
            self.gerar()

    def test_erro_nao_mostra_o_endereco(self):
        self.env["CONCESSAO_URL"] = "http://127.0.0.1:1"
        with self.assertRaises(ErroServico) as e:
            self.gerar()
        self.assertNotIn("127", str(e.exception))

    def test_configuracao(self):
        self.assertIsNone(concessao.ler({}))
        self.assertEqual(concessao.ler(self.env).pendencias, [])
        self.assertEqual(concessao.ler(self.env | {"CONCESSAO_SENHA": ""}).pendencias,
                         ["CONCESSAO_SENHA"])
        for chave, valor in (("CONCESSAO_URL", "http://x.exemplo"),
                             ("CONCESSAO_GERAR", "gerar"),
                             ("CONCESSAO_ENTRAR_CAMPOS", "a={certificado}"),
                             ("CONCESSAO_CAMPOS", "a={senha}")):
            with self.subTest(chave), self.assertRaisesRegex(ValueError, chave):
                concessao.ler(self.env | {chave: valor})

    def test_segredos_fora_dos_textos(self):
        cfg = Config(concessao=concessao.ler(self.env | {"CONCESSAO_SENHA": "segredo"}))
        for texto in (repr(cfg), repr(cfg.concessao)):
            self.assertNotIn("segredo", texto)
