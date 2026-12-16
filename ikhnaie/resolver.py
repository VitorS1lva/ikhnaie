"""Resolve um card com o Claude, em uma conversa: plano, aprovação, execução e envio.

Nada é alterado antes da aprovação do plano, e nada sai do PC sem uma confirmação.
"""
from __future__ import annotations

import difflib
from pathlib import Path
from typing import Callable

from . import claude, config, lancador, navegador, registro
from .card import Card
from .claude import ErroClaude, Interrompido
from .conversa import Cancelado, Conversa, botao
from .jira import Api, ErroJira, LimiteDeUso, NaoEncontrado
from .pedidos import (CONTEXTO, ESQUEMA, PASTAS_DE_CONTEXTO, PEDIDO_AJUSTE, PEDIDO_EXECUCAO,
                      PEDIDO_PLANO, PEDIDO_RETOMADA, descrever)
from .repositorios import ErroGit, Repositorio, Trabalho, atualizar_todos, listar

log = registro.obter("resolver")

ATUALIZANDO, LENDO = "Atualizando os repositórios", "Lendo o código"
SO_IMAGENS = "Veja as imagens em anexo."
ALTERANDO, ENVIANDO = "Alterando o código", "Enviando para o GitHub"


class Resolucao:
    def __init__(self, cfg: config.Config, card: Card, comentarios: list[tuple[str, str]],
                 conversa: Conversa, pedir_contexto: bool = False) -> None:
        self.pedir_contexto = pedir_contexto
        self.cfg, self.card, self.c = cfg, card, conversa
        self.texto_card = descrever(card, comentarios)
        self.imagens: list[Path] = []  # mandadas até o plano: a execução é outra conversa
        self.contexto_avisado: list[Path] = []
        self.base = Path(cfg.resolver_pasta)
        self.repos = {r.nome: r for r in listar(self.base)}

    def _no_historico(self, texto: str, sistema: str) -> dict:
        return registro.no_historico(texto, self.card, "claude", sistema)

    def executar(self) -> None:
        if not self.repos:
            raise ErroGit(f"não há repositórios em {self.base}")
        guardados = [t for r in self.repos.values() if (t := Trabalho.guardado(r, self.card.chave))]
        if guardados:
            self.c.nota("Este card já tem um trabalho guardado. Continuando dele.")
            self._revisar(guardados, self.card.resumo)
            return
        claude.conferir_login()
        self.c.sessao = ""
        if self.pedir_contexto:
            r = self.c.perguntar([botao("pular", "Seguir só com o card")],
                                 "Conte o que você sabe ou acha que é",
                                 titulo="O que você acha que está acontecendo? Começo a "
                                        "investigação por aí.")
            if "texto" in r:
                # Fora das marcas do card: diferente dele, este texto é de quem usa
                self.texto_card = (CONTEXTO.format(texto=r["texto"] or SO_IMAGENS)
                                   + "\n\n" + self.texto_card)
                self.imagens += r["imagens"]
        plano = self._planejar()
        trabalhos = self._preparar(plano)
        self._implementar(trabalhos, plano)
        self._revisar(trabalhos, " ".join(plano["mensagem_commit"].split()) or self.card.resumo)

    def _rodar(self, pedido: str, pastas: list[Path], ferramentas: tuple[str, ...],
               esquema: dict | None = None, imagens: list[Path] = ()) -> dict:
        """Um pedido ao Claude, com o andamento na conversa. Devolve os dados do esquema."""
        def ao_usar(ferramenta: str, alvo: str) -> None:
            verbo = {"Read": "Leu", "Edit": "Editou", "Write": "Criou"}.get(ferramenta, "Buscou")
            nome = alvo if verbo == "Buscou" else "/".join(Path(alvo).parts[-3:])
            self.c.passo(f"{verbo} {nome}",
                         ALTERANDO if ferramenta in ("Edit", "Write") else LENDO)

        freio = self.c.freio
        contexto = [p for texto in self.c.pastas if (p := Path(texto)).is_dir()]
        if not self.c.sessao:
            self.contexto_avisado = []
        if contexto and contexto != self.contexto_avisado:
            pedido += PASTAS_DE_CONTEXTO.format(pastas="\n".join(f"- {p}" for p in contexto))
            self.contexto_avisado = contexto
        try:
            _, dados, self.c.sessao = claude.rodar(
                pedido, pastas, ferramentas, ao_usar, self.c.falar, freio, esquema,
                self.c.sessao, imagens, contexto, self.c.medir)
            return dados
        except (Interrompido, ErroClaude):
            self.c.sessao = freio.sessao or self.c.sessao
            raise

    def _planejar(self) -> dict:
        repos = list(self.repos.values())
        self.c.passo(f"{len(repos)} em {self.base.name}", ATUALIZANDO)
        estados = [f"{r.nome}: {e}" for r, e in zip(repos, atualizar_todos(repos))]
        for e in estados:
            self.c.passo(e, ATUALIZANDO)
        inicial = PEDIDO_PLANO.format(repos="\n".join(estados), card=self.texto_card)
        pedido, imagens = inicial, list(self.imagens)
        while True:
            opcoes, dica = [botao("cancelar", "Encerrar")], "Diga ao Claude como continuar"
            try:
                plano = self._rodar(pedido, [self.base], claude.LEITURA, ESQUEMA, imagens)
            except Interrompido:
                self.c.nota("Interrompido.")
            except ErroClaude as e:
                self.c.nota(f"O Claude parou: {e}", "erro")
            else:
                plano["repositorios"] = [r for r in plano["repositorios"]
                                         if r["nome"] in self.repos]
                self.c.acrescentar({"tipo": "plano", "plano": plano})
                log.info("%s: plano pronto", self.card.chave, extra=self._no_historico(
                    "Plano pronto", ", ".join(r["nome"] for r in plano["repositorios"])))
                dica = "Peça um ajuste ou responda às dúvidas"
                if plano["repositorios"]:
                    opcoes.insert(0, botao("aprovar", "Aprovar o plano", "principal"))
            r = self.c.perguntar(opcoes, dica)
            if r.get("botao") == "aprovar":
                return plano
            if r.get("botao") == "cancelar":
                raise Cancelado
            pedido, imagens = PEDIDO_AJUSTE.format(texto=r["texto"] or SO_IMAGENS), r["imagens"]
            self.imagens += imagens
            if not self.c.sessao:  # parou antes de a conversa do Claude existir
                pedido, imagens = inicial + "\n\n" + pedido, list(self.imagens)

    def _preparar(self, plano: dict) -> list[Trabalho]:
        # Pergunta tudo antes de criar: cancelar no meio não deixa nada para trás
        nomes = {r["nome"]: r["branch_base"] for r in plano["repositorios"]}
        valores, erros = {}, {}
        for nome, sugerida in nomes.items():
            repo, sugerida = self.repos[nome], sugerida.removeprefix("origin/")
            valores[f"base:{nome}"] = sugerida if repo.existe(sugerida) else repo.padrao()
            valores[f"destino:{nome}"] = self._sugerir_destino(repo)
        while True:
            campos = []
            for nome in nomes:
                for tipo, rotulo in (("base", "Partir da branch"), ("destino", "Branch nova")):
                    id_ = f"{tipo}:{nome}"
                    campos.append({"id": id_, "grupo": nome, "rotulo": rotulo,
                                   "valor": valores[id_], "erro": erros.get(id_, ""),
                                   "opcoes": self.repos[nome].branches()[:50]
                                   if tipo == "base" else []})
            r = self.c.perguntar([botao("comecar", "Começar", "principal"),
                                  botao("cancelar", "Encerrar")], campos=campos,
                                 titulo="Corrija o que está marcado." if any(erros.values())
                                 else "Em quais branches vou trabalhar?")
            if r["botao"] == "cancelar":
                raise Cancelado
            valores = {k: v.removeprefix("origin/") for k, v in r["campos"].items()}
            for nome in nomes:
                base, destino = f"base:{nome}", f"destino:{nome}"
                erros[base] = self._erro_da_base(self.repos[nome], valores[base])
                erros[destino] = self._erro_do_destino(self.repos[nome], valores[destino])
            if not any(erros.values()):
                break
        trabalhos: list[Trabalho] = []
        try:
            for nome in nomes:
                trabalhos.append(Trabalho.criar(self.repos[nome], self.card.chave,
                                                valores[f"base:{nome}"],
                                                valores[f"destino:{nome}"]))
        except BaseException:
            for t in trabalhos:
                t.remover(com_branch=True)
            raise
        return trabalhos

    @staticmethod
    def _erro_da_base(repo: Repositorio, base: str) -> str:
        if base and repo.existe(base):
            return ""
        parecidas = difflib.get_close_matches(base, repo.branches(), 3)
        return f"{base or 'Esta branch'} não existe no GitHub." + (
            f" Seria {' ou '.join(parecidas)}?" if parecidas else "")

    def _sugerir_destino(self, repo: Repositorio) -> str:
        branch, n = f"fix/{self.card.chave}", 2
        while repo.existe(branch) or repo.existe_aqui(branch):
            branch, n = f"fix/{self.card.chave}-{n}", n + 1
        return branch

    @staticmethod
    def _erro_do_destino(repo: Repositorio, branch: str) -> str:
        if not branch or not repo.nome_valido(branch):
            return "Este nome de branch não é válido."
        if repo.protegida(branch):
            return f"{branch} só recebe mudanças por PR. Use uma branch nova."
        if repo.existe(branch) or repo.existe_aqui(branch):
            return f"{branch} já existe. Use uma branch nova."
        return ""

    def _implementar(self, trabalhos: list[Trabalho], plano: dict) -> None:
        log.info("%s: plano aprovado; trabalhando em %s", self.card.chave,
                 ", ".join(f"{t.repo.nome} ({t.branch})" for t in trabalhos),
                 extra=self._no_historico(
                     "Plano aprovado: trabalhando em " + ", ".join(t.branch for t in trabalhos),
                     ", ".join(t.repo.nome for t in trabalhos)))
        # O Claude guarda as conversas por pasta: a do plano não pode continuar aqui
        self.c.sessao = ""
        self._editar(PEDIDO_EXECUCAO.format(
            pastas=self._listar_pastas(trabalhos), diagnostico=plano["diagnostico"],
            card=self.texto_card,
            plano="\n".join(f"{i}. {p}" for i, p in enumerate(plano["plano"], 1))), trabalhos,
            self.imagens)

    @staticmethod
    def _listar_pastas(trabalhos: list[Trabalho]) -> str:
        return "\n".join(f"- {t.repo.nome}: {t.pasta} (base {t.base})" for t in trabalhos)

    def _editar(self, pedido: str, trabalhos: list[Trabalho], imagens: list[Path]) -> None:
        try:
            self._rodar(pedido, [t.pasta for t in trabalhos], claude.ESCRITA, imagens=imagens)
        except Interrompido:
            self.c.nota("Interrompido. O que já foi alterado aparece na revisão.")
        except ErroClaude as e:
            self.c.nota(f"O Claude parou: {e}", "erro")

    # --- revisão e envio ---

    def _revisar(self, trabalhos: list[Trabalho], mensagem: str) -> None:
        mostrado = None
        while True:
            diffs = {t: t.diff() for t in trabalhos}
            if diffs != mostrado:
                mostrado = diffs
                self.c.acrescentar({"tipo": "diff", "repos": [
                    {"nome": t.repo.nome, "branch": t.branch, "base": t.base, "arquivos": d}
                    for t, d in diffs.items()]})
            alterados = [t for t in trabalhos if diffs[t]]
            opcoes = [botao("guardar", "Guardar para depois"),
                      botao("terminal", "Testar no terminal"),
                      botao("descartar", "Descartar", "perigo")]
            if alterados:
                opcoes.insert(0, botao("enviar", "Enviar para o GitHub", "principal"))
            r = self.c.perguntar(opcoes, "Peça uma mudança ou tire uma dúvida")
            try:
                match r.get("botao"):
                    case None:
                        texto = r["texto"] or SO_IMAGENS
                        self._editar(texto if self.c.sessao else PEDIDO_RETOMADA.format(
                            pastas=self._listar_pastas(trabalhos), pedido=texto,
                            card=self.texto_card), trabalhos, r["imagens"])
                    case "guardar":
                        self.c.nota("Guardado. Para retomar, continue esta conversa.", "ok")
                        return
                    case "terminal":
                        self._terminal(trabalhos)
                    case "descartar":
                        if self._descartar(trabalhos):
                            return
                    case "enviar":
                        if self._enviar(alterados, mensagem):
                            for t in trabalhos:
                                t.remover(com_branch=t not in alterados)
                            return
            except ErroGit as e:
                self.c.nota(f"{e}. As alterações continuam guardadas na cópia.", "erro")

    def _terminal(self, trabalhos: list[Trabalho]) -> None:
        lancador.abrir_terminal(trabalhos[0].pasta, [t.pasta for t in trabalhos[1:]],
                                self.c.sessao)
        self.c.perguntar([botao("voltei", "Já terminei no terminal", "principal")],
                         titulo="Abri o Claude em um terminal, na cópia deste card. Lá ele pede "
                                "permissão antes de rodar cada comando.")

    def _descartar(self, trabalhos: list[Trabalho]) -> bool:
        r = self.c.perguntar([botao("sim", "Apagar tudo", "perigo"), botao("nao", "Voltar")],
                             titulo="Apagar as cópias e as alterações? Não dá para desfazer.")
        if r["botao"] != "sim":
            return False
        for t in trabalhos:
            t.remover(com_branch=True)
        self.c.nota("Descartado.", "ok")
        log.info("%s: trabalho descartado", self.card.chave, extra=self._no_historico(
            "Trabalho descartado", ", ".join(t.repo.nome for t in trabalhos)))
        return True

    def _enviar(self, trabalhos: list[Trabalho], mensagem: str) -> bool:
        escolhas = self._perguntar_envio(trabalhos, mensagem)
        if not escolhas:
            return False
        mensagem, destinos = escolhas
        linhas = ["Vou enviar para o GitHub:"]
        for t in trabalhos:
            linhas.append(f"- {t.repo.nome}: push em {t.branch}")
            if destino := destinos[t]:
                if t.repo.protegida(destino):
                    linhas.append(f"- {t.repo.nome}: {destino} só recebe mudanças por PR, então "
                                  "abro a página do PR")
                else:
                    como = "já existe" if t.repo.existe(destino) else f"nova, criada de {t.base}"
                    linhas.append(f"- {t.repo.nome}: merge em {destino} ({como})")
        r = self.c.perguntar([botao("sim", "Confirmar envio", "principal"),
                              botao("nao", "Voltar")], titulo="\n".join(linhas))
        if r["botao"] != "sim":
            return False

        for t in trabalhos:
            self.c.passo(f"{t.repo.nome}: push em {t.branch}", ENVIANDO)
            t.enviar(mensagem)
            log.info("%s: push em %s, branch %s", self.card.chave, t.repo.nome, t.branch,
                     extra=self._no_historico(f"Push em {t.branch}", t.repo.nome))
            feito, destino = f"push feito em {t.branch}", destinos[t]
            protegida = bool(destino) and t.repo.protegida(destino)
            if destino and not protegida:
                self.c.passo(f"{t.repo.nome}: merge em {destino}", ENVIANDO)
                t.mesclar(destino)
                log.info("%s: merge em %s, branch %s", self.card.chave, t.repo.nome, destino,
                         extra=self._no_historico(f"Merge em {destino}", t.repo.nome))
                feito += f" e merge em {destino}"
            alvo = destino if protegida else t.base
            pagina = t.repo.pagina_do_pr(alvo, t.branch)
            self.c.nota(f"{t.repo.nome}: {feito}.", "ok",
                        [(f"Abrir PR para {alvo}", pagina)] if pagina else [])
            if pagina and protegida:
                navegador.abrir(pagina, self.cfg.navegador)
            elif protegida:
                self.c.nota(f"{t.repo.nome}: abra o PR para {destino} no site do repositório. "
                            "Só sei montar a página no GitHub.", "erro")
        self.c.nota("O card no Jira não foi alterado.")
        return True

    def _perguntar_envio(self, trabalhos: list[Trabalho],
                         mensagem: str) -> tuple[str, dict[Trabalho, str]] | None:
        if not mensagem.startswith(self.card.chave):
            mensagem = f"{self.card.chave}: {mensagem}"
        valores, erros = {"mensagem": mensagem}, {}
        while True:
            campos = [{"id": "mensagem", "grupo": "", "rotulo": "Mensagem do commit",
                       "valor": valores["mensagem"], "erro": erros.get("mensagem", ""),
                       "opcoes": []}]
            for t in trabalhos:
                id_ = f"merge:{t.repo.nome}"
                campos.append({"id": id_, "grupo": t.repo.nome,
                               "rotulo": "Fazer merge também em (opcional)",
                               "valor": valores.get(id_, ""), "erro": erros.get(id_, ""),
                               "opcoes": t.repo.branches()[:50]})
            r = self.c.perguntar([botao("continuar", "Continuar", "principal"),
                                  botao("voltar", "Voltar")], campos=campos,
                                 titulo="Corrija o que está marcado." if erros else "Como enviar?")
            if r["botao"] == "voltar":
                return None
            valores, erros = r["campos"], {}
            if not valores["mensagem"]:
                erros["mensagem"] = "Escreva a mensagem do commit."
            for t in trabalhos:
                destino = valores[f"merge:{t.repo.nome}"]
                if destino and (destino == t.branch or not t.repo.nome_valido(destino)):
                    erros[f"merge:{t.repo.nome}"] = "Use uma branch válida, diferente da do push."
            if not erros:
                return valores["mensagem"], {t: valores[f"merge:{t.repo.nome}"]
                                             for t in trabalhos}


def fluxo(cfg: config.Config, id_: str, pedir_contexto: bool) -> Callable[[Conversa], None]:
    def executar(c: Conversa) -> None:
        try:
            c.passo("Descrição e comentários no Jira", "Lendo o card")
            card, comentarios = Api(cfg).detalhes(id_)
            Resolucao(cfg, card, comentarios, c, pedir_contexto).executar()
        except (ErroClaude, ErroGit, ErroJira, LimiteDeUso, NaoEncontrado, OSError) as e:
            c.nota(f"Não foi possível continuar: {e}", "erro")
            log.warning("%s: resolver parou: %s", c.chave, e, extra=registro.no_historico(
                f"Não foi possível continuar: {e}", Card(c.titulo, id=c.id, chave=c.chave,
                                                         resumo=c.titulo), "erro"))
    return executar
