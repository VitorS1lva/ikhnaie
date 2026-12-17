"""Notificações criadas por quem usa: quando cada uma aparece e o que já foi respondido.

Sem interface: quem mostra é `alerta.py`. Pode ser usado de várias threads.
"""
from __future__ import annotations

import calendar
import json
import os
import secrets
import threading
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Callable

from . import caminhos, registro
from .card import limpar

log = registro.obter("notificar")

ADIAR = timedelta(minutes=30)
REPETICOES = ("nao", "semana", "mes")
TITULO_MAX, TEXTO_MAX, HORAS_MAX = 120, 1000, 24


class Invalida(ValueError):
    """Os dados não formam uma notificação. A mensagem é para quem usa."""


@dataclass(frozen=True)
class Notificacao:
    id: str
    titulo: str
    texto: str
    repete: str  # um de REPETICOES, que diz qual dos três campos abaixo vale
    data: str  # AAAA-MM-DD
    dias: tuple[int, ...]  # 0 = segunda
    dia: int  # do mês; nos meses mais curtos, o último dia
    horas: tuple[str, ...]  # HH:MM
    ativa: bool = True
    proxima: datetime | None = None  # próximo horário da agenda
    # Horário que espera resposta. No futuro, foi adiada. Só sai com uma resposta, para a
    # notificação voltar se o Ikhnaie for encerrado com ela na tela
    pendente: datetime | None = None

    @property
    def agenda(self) -> tuple:
        return self.repete, self.data, self.dias, self.dia, self.horas

    def depois_de(self, momento: datetime) -> datetime | None:
        """O primeiro horário da agenda depois de `momento`."""
        if self.repete == "nao":
            dias = [date.fromisoformat(self.data)]
        else:  # 62 dias sempre incluem o mesmo dia do mês seguinte
            dias = [momento.date() + timedelta(days=n) for n in range(63)]
        for d in dias:
            if (self.repete == "semana" and d.weekday() not in self.dias or self.repete == "mes"
                    and d.day != min(self.dia, calendar.monthrange(d.year, d.month)[1])):
                continue
            for hora in self.horas:
                if (quando := datetime.combine(d, time.fromisoformat(hora))) > momento:
                    return quando
        return None


def ler(dados: dict, id_: str = "") -> Notificacao:
    """Confere o que veio da janela ou do arquivo. Campos que a repetição não usa ficam vazios."""
    titulo = " ".join(limpar(dados.get("titulo")).split())
    texto = limpar(dados.get("texto")).strip()
    if not titulo:
        raise Invalida("Escreva o título da notificação.")
    if len(titulo) > TITULO_MAX or len(texto) > TEXTO_MAX:
        raise Invalida(f"O título vai até {TITULO_MAX} letras, e a mensagem, até {TEXTO_MAX}.")
    repete = dados.get("repete")
    if repete not in REPETICOES:
        raise Invalida("Escolha quando a notificação aparece.")
    dia_, dias, dia = "", (), 0
    if repete == "nao":
        try:
            dia_ = date.fromisoformat(str(dados.get("data"))).isoformat()
        except ValueError:
            raise Invalida("Escolha a data.") from None
    elif repete == "semana":
        lidos = dados.get("dias")
        dias = tuple(sorted({d for d in lidos if type(d) is int and 0 <= d <= 6}
                            if isinstance(lidos, (list, tuple)) else ()))
        if not dias:
            raise Invalida("Escolha pelo menos um dia da semana.")
    else:
        dia = dados.get("dia")
        if type(dia) is not int or not 1 <= dia <= 31:
            raise Invalida("Escolha um dia do mês, de 1 a 31.")
    lidas = dados.get("horas")
    try:
        horas = tuple(sorted({datetime.strptime(h, "%H:%M").strftime("%H:%M") for h in lidas}))
    except (TypeError, ValueError):
        raise Invalida("Preencha todos os horários.") from None
    if not 1 <= len(horas) <= HORAS_MAX:
        raise Invalida(f"Escolha de 1 a {HORAS_MAX} horários.")
    return Notificacao(id_, titulo, texto, repete, dia_, dias, dia, horas)


def _momento(valor: object) -> datetime | None:
    return datetime.fromisoformat(valor) if valor else None


class Notificacoes:
    """`ao_mudar()` é chamado a cada mudança, na thread de quem mudou."""

    def __init__(self, ao_mudar: Callable[[], None] = lambda: None,
                 arquivo: Path | None = None) -> None:
        self._arquivo = arquivo or caminhos.NOTIFICACOES
        self._ao_mudar = ao_mudar
        self._trava = threading.RLock()
        self._todas: dict[str, Notificacao] = {}
        try:
            for d in json.loads(self._arquivo.read_text(encoding="utf-8")):
                n = ler(d, str(d["id"]))
                self._todas[n.id] = replace(n, ativa=d["ativa"] is True,
                                            proxima=_momento(d["proxima"]),
                                            pendente=_momento(d["pendente"]))
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            log.error("Não consegui ler as notificações: %s", e)
            self._todas = {}
            try:  # guardado, e não sobrescrito: pode ser recuperável
                os.replace(self._arquivo, self._arquivo.with_name(
                    f"notificacoes-ilegivel-{datetime.now():%Y%m%d%H%M%S}.json"))
            except OSError:
                pass

    def resumos(self) -> list[dict]:
        with self._trava:
            return [self._em_texto(n) for n in self._todas.values()]

    @staticmethod
    def _em_texto(n: Notificacao) -> dict:
        return asdict(n) | {c: v and v.isoformat(timespec="seconds") for c, v in
                            (("proxima", n.proxima), ("pendente", n.pendente))}

    def _trocar(self, n: Notificacao) -> None:
        self._gravar(self._todas | {n.id: n})

    def _gravar(self, todas: dict[str, Notificacao]) -> None:
        """A memória só muda se o arquivo tiver sido gravado."""
        self._arquivo.parent.mkdir(parents=True, exist_ok=True)
        temp = self._arquivo.with_suffix(".tmp")
        temp.write_text(json.dumps([self._em_texto(n) for n in todas.values()],
                                   ensure_ascii=False), encoding="utf-8")
        os.replace(temp, self._arquivo)
        self._todas = todas

    def _obter(self, id_: str) -> Notificacao:
        if id_ not in self._todas:
            raise Invalida("Esta notificação não existe mais.")
        return self._todas[id_]

    def salvar(self, dados: dict, id_: str = "", agora: datetime | None = None) -> Notificacao:
        """Cria ou, com `id_`, altera."""
        agora = agora or datetime.now()
        with self._trava:
            antes = self._obter(id_) if id_ else None
            n = ler(dados, id_ or secrets.token_hex(6))
            if antes and antes.agenda == n.agenda and (
                    antes.proxima or antes.pendente or not antes.ativa):
                # Corrigir só o texto não mexe no que já estava marcado ou adiado
                n = replace(n, ativa=antes.ativa, proxima=antes.proxima, pendente=antes.pendente)
            else:
                n = self._marcar(n, agora)
            self._trocar(n)
        self._ao_mudar()
        return n

    @staticmethod
    def _marcar(n: Notificacao, agora: datetime) -> Notificacao:
        proxima = n.depois_de(agora)
        if not proxima:
            raise Invalida("Esta data e hora já passaram. Escolha outra.")
        return replace(n, ativa=True, proxima=proxima, pendente=None)

    def ligar(self, id_: str, sim: bool, agora: datetime | None = None) -> None:
        with self._trava:
            n = self._obter(id_)
            self._trocar(self._marcar(n, agora or datetime.now()) if sim
                         else replace(n, ativa=False, proxima=None, pendente=None))
        self._ao_mudar()

    def apagar(self, id_: str) -> Notificacao:
        with self._trava:
            n = self._obter(id_)
            self._gravar({i: v for i, v in self._todas.items() if i != id_})
        self._ao_mudar()
        return n

    def vencidas(self, agora: datetime | None = None) -> list[Notificacao]:
        """As que devem estar na tela, da mais antiga para a mais nova.

        Vários horários perdidos com o PC desligado viram um aviso só.
        """
        agora = agora or datetime.now()
        mudou = False
        with self._trava:
            for n in list(self._todas.values()):
                if n.proxima and n.proxima <= agora:
                    # Nunca a perder: sem conseguir gravar, vale ao menos na memória
                    nova = replace(n, pendente=n.proxima, proxima=n.depois_de(agora))
                    self._todas = self._todas | {n.id: nova}
                    mudou = True
            if mudou:
                try:
                    self._gravar(self._todas)
                except OSError as e:
                    log.error("Não consegui gravar as notificações: %s", e)
            prontas = sorted((n for n in self._todas.values()
                              if n.pendente and n.pendente <= agora), key=lambda n: n.pendente)
        if mudou:
            self._ao_mudar()
        return prontas

    def responder(self, id_: str, feito: bool, agora: datetime | None = None) -> None:
        """`feito` encerra este aviso; senão, ele volta daqui a 30 minutos."""
        with self._trava:
            n = self._todas.get(id_)
            if not n or not n.pendente:
                return  # foi apagada ou desligada enquanto estava na tela
            n = replace(n, pendente=None if feito else (agora or datetime.now()) + ADIAR)
            self._todas = self._todas | {id_: n}
            try:
                self._gravar(self._todas)
            except OSError as e:
                log.error("Não consegui gravar as notificações: %s", e)
        texto = "já fiz" if feito else "adiada por 30 minutos"
        log.info("%s: %s", n.titulo, texto,
                 extra=registro.no_historico(f"Notificação “{n.titulo}”: {texto}"))
        self._ao_mudar()
