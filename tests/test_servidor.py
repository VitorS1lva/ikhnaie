import http.client
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

from ikhnaie import caminhos
from ikhnaie.servidor import ARQUIVOS, Servidor


class TestServidor(unittest.TestCase):
    def setUp(self):
        self.pedidos = []
        self.s = Servidor(lambda p: self.pedidos.append(p) or {"texto": "ok"},
                          lambda: [{"tipo": "estado"}])
        self.s.iniciar()
        self.addCleanup(self.s._http.server_close)
        self.addCleanup(self.s._http.shutdown)
        self.cookie = {"Cookie": f"{self.s.cookie}={self.s._sessao}"}

    def http(self, metodo, caminho, corpo=None, ler=True, **cabecalhos):
        c = http.client.HTTPConnection(self.s.endereco, timeout=5)
        self.addCleanup(c.close)
        c.request(metodo, caminho, corpo, {k.replace("_", "-"): v for k, v in cabecalhos.items()})
        r = c.getresponse()
        return r, r.read() if ler else b""

    def test_codigo_de_entrada_vale_uma_vez(self):
        u = urlsplit(self.s.url("conversa/12"))
        r, _ = self.http("GET", f"{u.path}?{u.query}")
        self.assertEqual((r.status, r.headers["Location"]), (303, "/#conversa/12"))
        self.assertIn("HttpOnly; SameSite=Strict", r.headers["Set-Cookie"])
        self.assertEqual(self.http("GET", f"{u.path}?{u.query}")[0].status, 403)

    def test_rota_desconhecida_e_ignorada(self):
        u = urlsplit(self.s.url("//exemplo.invalid"))
        self.assertEqual(self.http("GET", f"{u.path}?{u.query}")[0].headers["Location"], "/")

    def test_outras_paginas_nao_entram(self):
        for caminho in ("/", "/eventos", "/app.js"):
            self.assertEqual(self.http("GET", caminho)[0].status, 403)
        self.assertEqual(self.http("GET", "/", **self.cookie, Host="exemplo.invalid")[0].status,
                         403)
        json_ = {"Content_Type": "application/json"}
        for cabecalhos in (json_, self.cookie, self.cookie | {"Content_Type": "text/plain"},
                           self.cookie | json_ | {"Origin": "https://exemplo.invalid"},
                           self.cookie | json_ | {"Origin": "null"}):
            self.assertEqual(self.http("POST", "/pedir", "{}", **cabecalhos)[0].status, 403)
        self.assertEqual(self.pedidos, [])

    def test_pedido_e_eventos(self):
        r, corpo = self.http("POST", "/pedir", '{"cmd": "x"}', **self.cookie,
                             Content_Type="application/json", Origin=f"http://{self.s.endereco}")
        self.assertEqual((json.loads(corpo), self.pedidos), ({"texto": "ok"}, [{"cmd": "x"}]))
        r, _ = self.http("GET", "/eventos", ler=False, **self.cookie)
        self.assertEqual(r.readline(), b'data: {"tipo": "estado"}\n')
        r.readline()
        self.s.publicar({"tipo": "fim"})
        self.assertEqual(r.readline(), b'data: {"tipo": "fim"}\n')

    def test_imagem_so_pelo_nome(self):
        with tempfile.TemporaryDirectory() as p, \
                mock.patch.object(caminhos, "CONVERSAS", Path(p) / "conversas"):
            caminhos.CONVERSAS.mkdir()
            nome = "1-0123456789abcdef.png"
            (caminhos.CONVERSAS / nome).write_bytes(b"abc")
            (Path(p) / "1.json").touch()
            r, corpo = self.http("GET", f"/imagem/{nome}", **self.cookie)
            self.assertEqual((r.status, r.headers["Content-Type"], corpo),
                             (200, "image/png", b"abc"))
            self.assertEqual(self.http("GET", f"/imagem/{nome}")[0].status, 403)
            for ruim in ("2-0123456789abcdef.png", "../1.json", "..%2f1.json", "1.json"):
                self.assertEqual(self.http("GET", f"/imagem/{ruim}", **self.cookie)[0].status, 404)

    def test_pagina_ja_sai_no_tema_certo(self):
        for nome in ("claro", "escuro"):
            with mock.patch("ikhnaie.tema.em_uso", return_value=nome):
                corpo = self.http("GET", "/", **self.cookie)[1].decode()
            self.assertIn(f'data-tema="{nome}"', corpo)

    def test_medalhao_serve_para_a_abertura(self):
        # abertura.js espera o anel, em traços, e depois o busto, preenchido
        anel, busto = re.findall(r"<path [^>]+>", (caminhos.ASSETS / "medalhao.svg").read_text())
        self.assertRegex(anel, r'stroke-width="[\d.]+" stroke-linecap="\w+" d="M')
        self.assertRegex(busto, r'transform="[^"]+" d="M')

    def test_interface_cabe_na_politica(self):
        for caminho in ARQUIVOS:
            r, corpo = self.http("GET", caminho, **self.cookie)
            self.assertEqual(r.status, 200)
            self.assertTrue(corpo)
        pagina = (caminhos.UI / "index.html").read_text(encoding="utf-8")
        self.assertIn("<title>Ikhnaie</title>", pagina)
        self.assertNotRegex(pagina, r"style=|onclick=|https?://")
        # O texto dos cards é de terceiros: nunca pode virar HTML
        codigo = "".join(a.read_text(encoding="utf-8") for a in caminhos.UI.glob("*.js"))
        self.assertIsNone(re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write",
                                    codigo))
