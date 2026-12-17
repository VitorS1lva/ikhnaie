"""O daemon: junta bandeja, popups, monitor dos boards, logs, janela e conversas.

Threads: a principal é dona do Tk; as demais pedem algo a ela por `na_principal`.
"""
from __future__ import annotations

import ctypes
import dataclasses
import logging
import os
import platform
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
from datetime import date, datetime
from pathlib import Path
from typing import Callable
from urllib.parse import quote

from . import (VERSAO, atalho, caminhos, central, claude, concessao, ficha, inicializacao,
               ipc, lancador, navegador, notificacoes, registro, resolver, tema)
from .alerta import Alertas
from .bandeja import Bandeja, Itens
from .card import Card, aviso_de_resposta, cor_da_prioridade, cor_do_dono, do_jira, limpar
from .central import Central
from .config import Config, ErroConfig, Vigia, carregar
from .conversa import Conversa, Conversas
from .historico import Historico
from .janela import Janela
from .jira import ErroJira, LimiteDeUso, NaoEncontrado, igual
from .monitor import Monitor
from .popup import Popups
from .rede import ErroServico
from .servidor import Servidor

log = registro.obter("daemon")

USO_VALE = 300  # segundos até consultar o uso do Claude de novo


class PedidoRecusado(Exception):
    """O pedido não pôde ser atendido. A mensagem aparece na janela como erro."""


class Daemon:
    def __init__(self) -> None:
        self.inicio = datetime.now()
        self.codigo = lancador.codigo_atual()
        self.recados = ipc.Servidor(self._receber_recado)  # primeiro: garante instância única
        self.arquivo_log = registro.iniciar(self.inicio)
        self.servidor = Servidor(self._atender, self._mensagens_iniciais)
        self.historico = Historico(self.inicio, self.servidor.publicar)
        logging.getLogger("ikhnaie").addHandler(self.historico)
        log.info("Ikhnaie %s iniciado", VERSAO)
        log.debug("Python %s, %s, PID %s", platform.python_version(), platform.platform(),
                  os.getpid())

        self.situacao = "iniciando"
        self._abertos: dict[str, Card] = {}  # cards que a janela abriu por inteiro
        self._entregues: dict[str, Card] = {}  # cards do relatório, que podem ser abertos
        self._fila: queue.Queue[Callable[[], None]] = queue.Queue()
        self._encerrando = False
        self._ultima_volta = time.monotonic()

        self._vigia = Vigia()
        try:
            self.cfg = carregar()
        except (ErroConfig, OSError) as e:
            log.error("%s. Usando os valores padrão até ser corrigido", e)
            self.cfg = Config()
        self._aplicar_nivel()
        log.debug("%r", self.cfg)

        self.raiz = tk.Tk()
        self.raiz.withdraw()
        self.raiz.report_callback_exception = lambda t, v, tb: log.error(
            "Falha na interface", exc_info=(t, v, tb))
        self.central = Central()
        self.janela = Janela(self.servidor.url, tema.em_uso)
        self.uso: dict = {}
        self._uso_em = -USO_VALE
        self.conversas = Conversas(self._publicar_conversa, registrar=self._registrar_conversa)
        self.popups = Popups(self.raiz, self.cfg, self._atrelar_no_popup, self._resolver,
                             self.central.guardar, self.central.retirar, tema.em_uso)
        self.notificacoes = notificacoes.Notificacoes(self._publicar_notificacoes)
        self.alertas = Alertas(self.raiz, self._responder_notificacao, tema.em_uso,
                               lambda: self.cfg.som)
        self.bandeja = Bandeja(self._menu, self._abrir_janela)
        self.monitor: Monitor | None = None  # o Monitor já chama _publicar ao ser criado
        self.monitor = Monitor(self.cfg, self._avisar, self._mudou, self._publicar, self._falhou)

    def executar(self) -> None:
        central.registrar()
        threading.Thread(target=self._cuidar_dos_atalhos, name="atalho", daemon=True).start()
        inicializacao.corrigir()
        self.servidor.iniciar()
        self.recados.iniciar()
        self.bandeja.start()
        self.monitor.start()
        self._girar_fila()
        self._vigiar_config()
        self._vigiar_notificacoes()
        self.raiz.mainloop()
        # O mainloop só termina por encerrar()
        self.bandeja.encerrar()
        log.info("Sessão encerrada após %s", self._duracao())
        self._despedir()
        logging.shutdown()

    @staticmethod
    def _cuidar_dos_atalhos() -> None:
        atalho.garantir()
        atalho.corrigir_copias()

    # --- thread principal ---

    def na_principal(self, acao: Callable[[], None]) -> None:
        self._fila.put(acao)

    def _girar_fila(self) -> None:
        self._ultima_volta = time.monotonic()
        while not self._fila.empty():
            try:
                self._fila.get()()
            except Exception:
                log.exception("Falha em uma ação da interface")
        if not self._encerrando:
            self.raiz.after(80, self._girar_fila)

    def encerrar(self) -> None:
        def fim():
            self._encerrando = True
            self.raiz.quit()
        self.na_principal(fim)
        guarda = threading.Timer(5, self._forcar_fim)
        guarda.daemon = True
        guarda.start()

    def _forcar_fim(self) -> None:
        """Só roda se a thread principal não terminar sozinha."""
        quadro = sys._current_frames().get(threading.main_thread().ident)
        log.error("A interface travou ao encerrar; forçando. Última atividade há %.1f s, pedido "
                  "%s. Estava em:\n%s", time.monotonic() - self._ultima_volta,
                  "atendido" if self._encerrando else "não atendido",
                  "".join(traceback.format_stack(quadro)))
        self.bandeja.encerrar()
        self._despedir()
        os._exit(1)

    def _despedir(self) -> None:
        self.conversas.abandonar()  # o Claude não pode continuar sem ninguém olhando
        self.servidor.publicar({"tipo": "fim"})
        self.janela.fechar()
        time.sleep(0.3)  # tempo para o Claude parar e a janela fechar

    # --- eventos do monitor (thread do monitor) ---

    def _avisar(self, card: Card) -> None:
        self.na_principal(lambda: self.popups.mostrar(card))

    def _mudou(self, situacao: str) -> None:
        if situacao != self.situacao:
            self.situacao = situacao
            log.info("Situação: %s", situacao)
            self.bandeja.atualizar(f"Ikhnaie: {situacao}")
            self._publicar()
        if situacao == "monitorando":  # depois do aviso dos novos, para não parecerem antigos
            for b in self.monitor.boards:
                self.historico.conhecer(b.cards)

    def _estado(self) -> dict:
        opcoes = {b.nome: b for b in self.cfg.boards}
        return {"tipo": "estado", "situacao": self.situacao, "versao": VERSAO,
                "com_windows": inicializacao.ligada(),
                "concessao": bool(self.cfg.concessao),
                "pausado": self.monitor.pausado, "tema": tema.escolhido(),
                "tema_em_uso": tema.em_uso(), "pendencias": self.cfg.pendencias,
                "resolver": os.path.isdir(self.cfg.resolver_pasta),
                "boards": [{"nome": b.nome, "colunas": b.colunas,
                            "alerta": getattr(opcoes.get(b.nome), "alerta", True),
                            "cor": getattr(opcoes.get(b.nome), "cor", "azul"),
                            "alertas": getattr(opcoes.get(b.nome), "alertas", ()),
                            "status": b.status,
                            "respostas": bool(getattr(opcoes.get(b.nome), "respostas", ())),
                            "cards": [self._resumir(c) for c in b.cards]}
                           for b in self.monitor.boards]}

    def _mensagens_iniciais(self) -> list[dict]:
        self._consultar_uso()
        return [self._estado(), {"tipo": "uso", **self.uso},
                self._estado_das_notificacoes(),
                {"tipo": "conversas", "conversas": self.conversas.resumos()}]

    def _estado_das_notificacoes(self) -> dict:
        return {"tipo": "notificacoes", "notificacoes": self.notificacoes.resumos()}

    def _publicar_notificacoes(self) -> None:
        self.servidor.publicar(self._estado_das_notificacoes())

    def _consultar_uso(self, agora: bool = False) -> None:
        """Pergunta ao Claude Code quanto da assinatura foi usado. Demora alguns segundos."""
        if (not os.path.isdir(self.cfg.resolver_pasta)
                or not agora and time.monotonic() - self._uso_em < USO_VALE):
            return
        self._uso_em = time.monotonic()

        def trabalho():
            try:
                uso = claude.consultar_uso()
            except (claude.ErroClaude, OSError, ValueError, subprocess.SubprocessError) as e:
                log.debug("Uso do Claude não consultado: %s", e)
                return
            self._publicar_conversa({"tipo": "uso", **uso})
        threading.Thread(target=trabalho, name="uso", daemon=True).start()

    def _publicar_conversa(self, msg: dict) -> None:
        if msg["tipo"] == "uso":
            self.uso.update({k: v for k, v in msg.items() if k != "tipo"})
            msg = {"tipo": "uso", **self.uso}
        self.servidor.publicar(msg)
        if msg.get("estado") == "aguardando":
            self.janela.piscar()  # o plano ficou pronto enquanto quem usa fazia outra coisa

    def _registrar_conversa(self, c: Conversa, item: dict) -> None:
        sistema, autor = "", "claude"
        match item["tipo"]:
            case "usuario":
                texto, autor = item["texto"] or "Enviou imagens", "voce"
            case "claude" | "nota":
                texto = item["texto"]
            case "plano":
                p = item["plano"]
                texto = "\n".join(("Plano:", p["diagnostico"], *p["plano"]))
                sistema = ", ".join(r["nome"] for r in p["repositorios"])
            case "diff":
                texto = "Alterou " + ", ".join(
                    a["nome"] for r in item["repos"] for a in r["arquivos"])
                sistema = ", ".join(r["nome"] for r in item["repos"] if r["arquivos"])
                if not sistema:
                    return
            case _:
                return  # cada arquivo lido seria só ruído
        self.historico.registrar(texto, "claude", c.id, c.chave, c.titulo, sistema, autor)

    @staticmethod
    def _resumir(card: Card) -> dict:
        c = card.comentario
        return dataclasses.asdict(card) | {
            "respondido": card.respondido,
            "comentario": c and {"id": c.id, "autor": c.autor, "texto": c.texto, "meu": c.meu,
                                 "quando": f"{c.quando:%d/%m/%Y %H:%M}"},
            "quando": f"{card.quando:%d/%m/%Y %H:%M}", "cor_dono": cor_do_dono(card),
            "cor_prioridade": cor_da_prioridade(dict(card.campos).get("Prioridade", ""))}

    def _publicar(self) -> None:
        if self.monitor:
            self.servidor.publicar(self._estado())

    def _falhou(self, texto: str) -> None:
        card = Card("O monitoramento do Jira parou",
                    f"Motivo: {texto}.\n\nO Ikhnaie continua tentando. Se for algo na "
                    "configuração, corrija o .env e salve.")
        self.na_principal(lambda: self.popups.mostrar(card))

    # --- ações da bandeja e da janela ---

    def _menu(self) -> Itens:
        pausado = self.monitor.pausado
        return [
            ("Abrir o Ikhnaie", self._abrir_janela),
            ("Retomar monitoramento" if pausado else "Pausar monitoramento",
             lambda: self._pausar(not pausado)),
            ("Testar popup", self._testar),
            None,
            ("Abrir configuração", self._abrir_config),
            ("Abrir pasta de logs", self._abrir_logs),
            None,
            ("Encerrar", self.encerrar),
        ]

    def _abrir_janela(self, rota: str = "") -> None:
        if self.janela.aberta:
            if rota:
                self.servidor.publicar({"tipo": "ir", "rota": rota})
            self.janela.focar()
        else:
            self.janela.abrir(rota)

    def _mostrar(self, id_: str) -> None:
        """Reabre o popup de um card clicado na central de notificações."""
        limite = time.monotonic() + 20
        while self.situacao == "iniciando" and time.monotonic() < limite:
            time.sleep(0.2)  # o clique pode ter acabado de iniciar o Ikhnaie
        card = self.monitor.card(id_)
        if card and card.respondido:
            card = aviso_de_resposta(card)
        self._avisar(card or Card("Este card não está mais nas colunas monitoradas",
                                  "Alguém pode ter pegado ou movido o card."))

    def _pausar(self, sim: bool) -> None:
        self.monitor.pausar(sim)
        self._publicar()

    def _testar(self) -> None:
        card = Card("ABC-123  Card de exemplo do Ikhnaie",
                    "Se você está vendo isto, os popups estão funcionando. "
                    "Nenhum botão daqui altera o Jira.",
                    campos=[("Coluna", "A Fazer"), ("Prioridade", "Alta"),
                            ("Responsável", "ninguém")],
                    origem="Exemplo", autor="Ikhnaie", acoes=True)
        self.na_principal(lambda: self.popups.mostrar(card))

    def _atrelar(self, card: Card) -> tuple[bool, str]:
        """Faz rede: rode fora da thread principal."""
        if not card.id:
            return True, "Exemplo: nada foi alterado no Jira."
        try:
            self.monitor.atrelar(card.id)
        except (ErroJira, LimiteDeUso) as e:
            log.warning("%s não foi atrelado: %s", card.chave, e)
            return False, str(e)
        except (OSError, ValueError) as e:
            log.warning("%s não foi atrelado: %s", card.chave, e)
            return False, "sem conexão com o Jira"
        except Exception as e:
            log.exception("Falha ao atrelar %s", card.chave)
            return False, f"erro inesperado ({type(e).__name__})"
        log.info("%s atrelado a você", card.chave,
                 extra=registro.no_historico("Atrelado a você", card))
        self.central.retirar(card)  # pode ter sido atrelado pela janela
        return True, f"{card.chave} atrelado a você."

    def _resolver(self, card: Card, com_contexto: bool = False) -> str:
        """Abre a conversa com o Claude. Devolve o motivo se não for possível."""
        if not card.id:
            return "Este é só um exemplo: não há o que resolver."
        if not os.path.isdir(self.cfg.resolver_pasta):
            return "Preencha RESOLVER_PASTA no .env com a pasta dos repositórios."
        log.info("Resolvendo %s com o Claude", card.chave,
                 extra=registro.no_historico("Resolvendo com o Claude", card, "claude"))
        self.conversas.iniciar(card.id, card.chave, card.resumo,
                               resolver.fluxo(self.cfg, card.id, com_contexto))
        self._abrir_janela(f"conversa/{card.id}")
        self.central.retirar(card)
        return ""

    def _atrelar_no_popup(self, card: Card, ao_terminar: Callable[[bool, str], None]) -> None:
        def trabalho():
            resultado = self._atrelar(card)
            self.na_principal(lambda: ao_terminar(*resultado))
        threading.Thread(target=trabalho, name="atrelar", daemon=True).start()

    def _abrir_config(self) -> None:
        subprocess.Popen(["notepad.exe", str(caminhos.CONFIG)])

    def _abrir_logs(self) -> None:
        os.startfile(caminhos.LOGS)

    def _aplicar_nivel(self) -> None:
        registro.definir_nivel(self.cfg.nivel_log)

    def _vigiar_config(self) -> None:
        if self._vigia.mudou():
            try:
                self._recarregar(automatico=True)
            except PedidoRecusado:
                pass  # o popup já avisou
        self.raiz.after(1000, self._vigiar_config)

    def _vigiar_notificacoes(self) -> None:
        try:
            self.alertas.sincronizar(self.notificacoes.vencidas())
        except Exception:  # uma falha aqui não pode calar as próximas
            log.exception("Falha ao mostrar uma notificação")
        self.raiz.after(1000, self._vigiar_notificacoes)

    def _responder_notificacao(self, id_: str, feito: bool) -> None:
        self.notificacoes.responder(id_, feito)
        self.alertas.sincronizar(self.notificacoes.vencidas())

    def _recarregar(self, automatico: bool = False) -> str:
        self._vigia.marcar()
        try:
            cfg = carregar()
        except (ErroConfig, OSError) as e:
            log.warning("Configuração recusada: %s", e)
            if automatico:  # ninguém pediu, então a janela pode nem estar aberta
                self._avisar(Card("O .env tem um erro", f"{e}.\n\nO Ikhnaie continua com a "
                                  "configuração anterior. Corrija e salve de novo."))
            raise PedidoRecusado(f"Nada mudou. {e}") from None
        if automatico and cfg == self.cfg:
            return ""  # só comentários ou espaços: não há por que reconectar
        self.cfg = self.popups.cfg = cfg
        self._aplicar_nivel()
        self.monitor.configurar(cfg)
        self._publicar()
        log.info("Configuração aplicada")
        return "Configuração aplicada."

    def _duracao(self) -> str:
        return str(datetime.now() - self.inicio).split(".")[0]

    def _mudar_tema(self, novo: str) -> None:
        tema.escolher(novo)
        self._publicar()
        self.janela.vestir()

    # --- recados de outros processos (cada um tem sua thread de leitura) ---

    def _receber_recado(self, canal: ipc.Canal, msg: dict) -> None:
        match msg.get("cmd"):
            case "codigo":
                canal.enviar({"codigo": self.codigo, "ocupado": any(
                    c.estado == "trabalhando" for c in self.conversas.ativas)})
            case "mostrar":
                self._mostrar(str(msg.get("id", "")))
                canal.enviar({})
            case "janela":
                self._abrir_janela()
                canal.enviar({})
            case "encerrar":
                self.encerrar()
            case outro:
                log.warning("Recado desconhecido: %s", outro)
                canal.enviar({"erro": True})

    # --- pedidos da janela (cada um tem sua thread) ---

    def _atender(self, pedido: dict) -> dict:
        cmd, id_ = str(pedido.get("cmd")), str(pedido.get("id", ""))
        log.debug("Pedido da janela: %s %s", cmd, id_)
        try:
            if cmd.startswith("conversa"):
                return self._atender_conversa(cmd, id_, pedido)
            if cmd.startswith("historico"):
                return self._atender_historico(cmd, pedido)
            if cmd.startswith("notificacao"):
                return self._atender_notificacao(cmd, id_, pedido)
            if cmd.startswith("concessao"):
                return self._atender_concessao(cmd, pedido)
            if cmd == "relatorio":
                return self._relatorio(pedido)
            if cmd.startswith("card"):
                return self._atender_card(cmd, id_, pedido)
            return {"texto": self._executar_pedido(cmd, id_, pedido)}
        except PedidoRecusado as e:
            return {"texto": str(e), "erro": True}

    def _atender_notificacao(self, cmd: str, id_: str, pedido: dict) -> dict:
        try:
            match cmd:
                case "notificacao_salvar":
                    n = self.notificacoes.salvar(pedido, id_)
                    feito = "alterada" if id_ else "criada"
                case "notificacao_ligar":
                    self.notificacoes.ligar(id_, pedido.get("ligar") is True)
                    return {}
                case "notificacao_apagar":
                    n, feito = self.notificacoes.apagar(id_), "apagada"
                case _:
                    raise PedidoRecusado(f"Pedido desconhecido: {cmd}")
        except notificacoes.Invalida as e:
            raise PedidoRecusado(str(e)) from None
        except OSError as e:
            log.warning("Notificações não gravadas: %s", e)
            raise PedidoRecusado("Não consegui gravar a notificação. Nada mudou.") from None
        log.info("Notificação %s: %s", feito, n.titulo,
                 extra=registro.no_historico(f"Notificação “{n.titulo}” {feito}"))
        return {"texto": f"Notificação {feito}."}

    def _atender_concessao(self, cmd: str, pedido: dict) -> dict:
        """O serviço em que a concessão é gerada, só o .env conhece."""
        servico = self.cfg.concessao
        if not servico:
            raise PedidoRecusado("A concessão não está configurada no .env.")
        if servico.pendencias:
            return {"pendencias": servico.pendencias}
        if cmd == "concessao":
            return {"usuario": servico.email, "extras": servico.extras}
        if cmd != "concessao_gerar":
            raise PedidoRecusado(f"Pedido desconhecido: {cmd}")
        certificado = str(pedido.get("certificado") or "").strip()
        if not certificado:
            raise PedidoRecusado("Informe o identificador do certificado.")
        try:
            prazo = datetime.strptime(str(pedido.get("prazo")), "%Y-%m-%dT%H:%M")
        except ValueError:
            raise PedidoRecusado("Escolha a data e a hora do prazo.") from None
        if prazo <= datetime.now():
            raise PedidoRecusado("O prazo já passou. Escolha outro.")
        nomes = pedido.get("sistemas")
        nomes = [str(n).strip() for n in nomes] if isinstance(nomes, list) else []
        if not nomes or not all(nomes):
            raise PedidoRecusado("Informe ao menos um sistema.")
        extras = pedido.get("extras")
        extras = extras if isinstance(extras, dict) else {}
        try:
            resposta = concessao.gerar(
                servico, str(pedido.get("usuario") or "").strip(), certificado, nomes, prazo,
                {n: str(extras.get(n) or "").strip() or padrao
                 for n, padrao in servico.extras.items()})
        except ErroServico as e:
            log.warning("Concessão não gerada: %s", e)
            raise PedidoRecusado(str(e)) from None
        log.info("Concessão pedida para %d sistema(s), até %s", len(nomes),
                 f"{prazo:%d/%m/%Y %H:%M}")
        return {"resposta": limpar(resposta)[:20_000]}

    def _atender_conversa(self, cmd: str, id_: str, pedido: dict) -> dict:
        c = self.conversas.obter(id_)
        if not c:
            raise PedidoRecusado("Esta conversa não existe mais.")
        match cmd:
            case "conversa":
                return c.completa()
            case "conversa_responder":
                if not c.responder(pedido.get("pergunta"), {
                        k: pedido[k] for k in ("botao", "texto", "campos", "imagens")
                        if k in pedido}):
                    raise PedidoRecusado("A mensagem não foi aceita: a conversa já avançou ou "
                                         "uma imagem passa de 5 MB.")
            case "conversa_pasta":
                self._juntar_pasta(c)
            case "conversa_tirar_pasta":
                c.tirar_pasta(str(pedido.get("pasta")))
            case "conversa_parar":
                c.parar()
            case "conversa_continuar":
                # O card pode ter saído das colunas, mas a conversa dele continua valendo
                if motivo := self._resolver(Card(c.titulo, id=c.id, chave=c.chave,
                                                 resumo=c.titulo)):
                    raise PedidoRecusado(motivo)
            case "conversa_apagar":
                if not self.conversas.apagar(id_):
                    raise PedidoRecusado("Encerre a conversa antes de apagar.")
                self.historico.esquecer_conversa(id_)
                return {"texto": "Conversa apagada."}
            case "conversa_link":
                try:
                    link = c.itens[int(pedido["item"])]["links"][int(pedido["link"])][1]
                except (KeyError, IndexError, TypeError, ValueError):
                    raise PedidoRecusado("Este link não existe mais.") from None
                navegador.abrir(link, self.cfg.navegador)
            case _:
                raise PedidoRecusado(f"Pedido desconhecido: {cmd}")
        return {}

    def _card(self, id_: str) -> Card:
        """A janela só manda o id: endereços e dados vêm do card que o daemon conhece."""
        card = self.monitor.card(id_) or self._abertos.get(id_) or self._entregues.get(id_)
        if not card:
            raise PedidoRecusado("Este card não está mais nas colunas monitoradas.")
        return card

    def _atender_card(self, cmd: str, id_: str, pedido: dict) -> dict:
        card = self._card(id_)
        altera = cmd in ("card_editar", "card_comentar", "card_mover")
        try:
            api, eu = self.monitor.api()
            match cmd:
                case "card":
                    pass
                case "card_pessoas":
                    return {"pessoas": [p | {"eu": p["id"] == eu} for p in api.pessoas(
                        id_, str(pedido.get("busca") or "")[:100])]}
                case "card_editar":
                    self.monitor.vou_alterar(id_)
                    valor = eu if pedido.get("valor") == "eu" else pedido.get("valor")
                    nome = api.editar(id_, str(pedido.get("campo")), valor, pedido.get("visto"))
                    self._registrar_mudanca(card, f"{nome} alterado")
                case "card_comentar":
                    texto = api.comentar(id_, pedido.get("texto"))
                    self._registrar_mudanca(card, f"Você comentou: {texto}")
                case "card_mover":
                    self.monitor.vou_alterar(id_)
                    campos = pedido.get("campos")
                    para = api.mover(id_, str(pedido.get("movimento")),
                                     campos if isinstance(campos, dict) else {})
                    self._registrar_mudanca(card, f"Movido para {para}")
                case _:
                    raise PedidoRecusado(f"Pedido desconhecido: {cmd}")
            bruto = api.completo(id_)
            # Continua aberto na janela mesmo que saia dos boards
            self._abertos[id_] = atual = do_jira(bruto, self.cfg.site, eu=eu)
            return {"card": self._resumir(atual) | ficha.ler(bruto, self.cfg.campos, eu, igual)}
        except (ErroJira, LimiteDeUso, ficha.ValorInvalido) as e:
            log.warning("%s: %s recusado: %s", card.chave, cmd, e)
            raise PedidoRecusado(f"{str(e)[:1].upper()}{str(e)[1:]}.") from None
        except (OSError, ValueError, NaoEncontrado) as e:
            log.warning("%s: %s falhou: %s", card.chave, cmd, e)
            raise PedidoRecusado("O Jira não respondeu. " + (
                "Confira no card se a mudança foi feita antes de repetir." if altera
                else "Tente de novo.")) from None

    def _relatorio(self, pedido: dict) -> dict:
        try:
            inicio = date.fromisoformat(pedido["inicio"]) if pedido.get("inicio") else None
            fim = date.fromisoformat(str(pedido.get("fim")))
            if not 2000 <= (inicio or fim).year <= fim.year <= 2100 or (inicio or fim) > fim:
                raise ValueError
        except (TypeError, ValueError):
            raise PedidoRecusado("Escolha um período válido.") from None
        try:
            api, eu = self.monitor.api()
            achados = [(dia, do_jira(bruto, self.cfg.site, eu=eu))
                       for dia, bruto in api.entregues(inicio, fim)]
        except (ErroJira, LimiteDeUso) as e:
            log.warning("Relatório recusado: %s", e)
            raise PedidoRecusado(f"{str(e)[:1].upper()}{str(e)[1:]}.") from None
        except (OSError, KeyError, ValueError, NaoEncontrado) as e:
            log.warning("Relatório falhou: %s", e)
            raise PedidoRecusado("O Jira não respondeu. Tente de novo.") from None
        self._entregues.update((c.id, c) for _, c in achados)
        return {"cards": [
            {"id": c.id, "chave": c.chave, "resumo": c.resumo, "projeto": c.origem,
             "tipo": dict(c.campos).get("Tipo", ""), "dia": dia.isoformat()}
            for dia, c in achados]}

    def _registrar_mudanca(self, card: Card, texto: str) -> None:
        log.info("%s: %s", card.chave, texto, extra=registro.no_historico(texto, card))
        self.central.retirar(card)
        self.monitor.consultar_ja()

    def _atender_historico(self, cmd: str, pedido: dict) -> dict:
        numero = pedido.get("evento", pedido.get("antes"))
        numero = numero if isinstance(numero, int) else 0
        match cmd:
            case "historico":
                return self.historico.consultar(
                    str(pedido.get("busca") or "")[:200], str(pedido.get("filtro") or ""),
                    numero, pedido.get("todas") is True)
            case "historico_resumo":
                return self.historico.resumo()
            case "historico_abrir":
                chave = self.historico.chave_do_card(numero)
                if not chave or not self.cfg.site:
                    raise PedidoRecusado("Este card não está mais no histórico.")
                navegador.abrir(f"https://{self.cfg.site}/browse/{quote(chave, safe='')}",
                                self.cfg.navegador)
            case "historico_apagar":
                try:
                    limite = datetime.strptime(str(pedido.get("dia")), "%Y-%m-%d")
                except ValueError:
                    raise PedidoRecusado("Escolha uma data.") from None
                n = self.historico.apagar_antes(limite)
                return {"texto": f"{n} evento(s) apagado(s)." if n
                        else "Não há nada antes dessa data."}
            case _:
                raise PedidoRecusado(f"Pedido desconhecido: {cmd}")
        return {}

    def _juntar_pasta(self, c: Conversa) -> None:
        # O caminho vem do seletor do Windows, e não da janela
        pasta = self.janela.escolher_pasta("Pasta que o Claude pode consultar",
                                           self.cfg.resolver_pasta)
        if not pasta:
            return
        caminho = Path(pasta)
        if not caminho.drive.endswith(":"):
            raise PedidoRecusado("Escolha uma pasta deste PC, e não da rede.")
        if caminho in (Path(caminho.anchor), Path.home(), Path.home().parent):
            raise PedidoRecusado("Esta pasta é ampla demais. Escolha uma mais específica.")
        if set("()[]{}*?!,") & set(pasta):  # mudariam o sentido da regra de só leitura
            raise PedidoRecusado("O caminho da pasta tem ( ) [ ] { } ! ou vírgula, e por isso "
                                 "não consigo garantir que ela fique só para leitura.")
        c.juntar_pasta(pasta)
        log.info("%s: pasta de contexto %s", c.chave, caminho.name)

    def _executar_pedido(self, cmd: str, id_: str, pedido: dict) -> str:
        """Devolve o texto a mostrar. Vazio = o efeito já aparece na tela."""
        match cmd:
            case "atrelar" | "abrir" | "link" | "resolver" | "resolver_contexto":
                card = self._card(id_)
                if cmd == "atrelar":
                    ok, texto = self._atrelar(card)
                    if not ok:
                        raise PedidoRecusado(f"Não foi possível atrelar: {texto}")
                    return texto
                if cmd.startswith("resolver"):
                    if motivo := self._resolver(card, cmd == "resolver_contexto"):
                        raise PedidoRecusado(motivo)
                    return ""
                n = pedido.get("link")
                if cmd == "link" and not (isinstance(n, int) and 0 <= n < len(card.links)):
                    raise PedidoRecusado("Este link não existe mais.")
                navegador.abrir(card.links[n][1] if cmd == "link" else card.permalink,
                                self.cfg.navegador)
            case "visto":
                card, sim = self._card(id_), pedido.get("sim") is True
                if not self.monitor.marcar_visto(id_, str(pedido.get("comentario")), sim):
                    raise PedidoRecusado("Os comentários deste card mudaram. Confira de novo.")
                texto = "Retorno visto" if sim else "Retorno marcado como não visto"
                log.info("%s: %s", card.chave, texto.lower(),
                         extra=registro.no_historico(texto, card))
                if sim:
                    self.central.retirar(card)
                    self.na_principal(lambda: self.popups.retirar(id_))
            case "atualizar":
                if self.monitor.pausado:
                    raise PedidoRecusado("O monitoramento está pausado. Retome para atualizar.")
                if not self.monitor.atualizar():
                    raise PedidoRecusado("Não consegui atualizar os boards. Veja a situação no "
                                         "fim do menu.")
                return "Boards atualizados."
            case "pausar" | "retomar":
                self._pausar(cmd == "pausar")
            case "tema":
                if pedido.get("tema") not in tema.OPCOES:
                    raise PedidoRecusado("Tema desconhecido.")
                self._mudar_tema(pedido["tema"])
            case "com_windows":
                ligar = pedido.get("ligar") is True
                try:
                    inicializacao.definir(ligar)
                except OSError as e:
                    log.warning("Inicialização com o Windows não alterada: %s", e)
                    raise PedidoRecusado("O Windows não deixou mudar a inicialização.") from None
                log.info("Iniciar com o Windows: %s", "ligado" if ligar else "desligado")
            case "testar":
                self._testar()
                return "Popup de exemplo enviado."
            case "config":
                self._abrir_config()
                return "As mudanças são aplicadas quando você salvar o arquivo."
            case "uso":
                self._consultar_uso(agora=True)
            case "recarregar":
                return self._recarregar()
            case "logs":
                self._abrir_logs()
            case "encerrar":
                self.encerrar()
            case _:
                raise PedidoRecusado(f"Pedido desconhecido: {cmd}")
        return ""


def executar() -> int:
    # Antes de qualquer janela: nitidez em telas com escala acima de 100%
    ctypes.WinDLL("shcore").SetProcessDpiAwareness(1)
    try:
        daemon = Daemon()
    except ipc.JaEmExecucao:
        return 0
    daemon.executar()
    return 0
