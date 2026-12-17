"""Alerta das notificações personalizadas, no meio da tela. Só na thread principal."""
from __future__ import annotations

import tkinter as tk
import winsound
from datetime import datetime
from typing import Callable

from . import caminhos, registro
from .notificacoes import Notificacao
from .popup import ESCALAS, Moldura, area_util
from .tema import CORES

log = registro.obter("alerta")

DIAS = ("Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo")


class Alertas:
    """Mostra um alerta por vez. `responder(id, feito)` é chamado pelos botões."""

    def __init__(self, raiz: tk.Tk, responder: Callable[[str, bool], None],
                 tema: Callable[[], str] = lambda: "claro",
                 som: Callable[[], bool] = lambda: True) -> None:
        self.raiz, self.responder, self.tema, self.som = raiz, responder, tema, som
        self.escala = raiz.winfo_fpixels("1i") / 96
        pct = min(ESCALAS, key=lambda p: abs(p - self.escala * 100))
        self.medalhoes = {t: tk.PhotoImage(master=raiz, file=str(
            caminhos.ASSETS / f"alerta-{t}-{pct}.png")) for t in CORES}
        self.aberto: Alerta | None = None

    def px(self, n: float) -> int:
        return round(n * self.escala)

    def sincronizar(self, vencidas: list[Notificacao]) -> None:
        """Deixa na tela o que ainda espera resposta. Pode ser chamado à vontade."""
        if self.aberto:
            atual = next((n for n in vencidas if n.id == self.aberto.notificacao.id), None)
            if atual and self.aberto.mostra(atual):
                return self.aberto.avisar_fila(len(vencidas) - 1)
            self.fechar()  # respondida, apagada ou alterada na janela
        if vencidas:
            self.aberto = Alerta(self, vencidas[0])
            self.aberto.avisar_fila(len(vencidas) - 1)
            log.debug("Alerta aberto: %s", vencidas[0].titulo)
            if self.som():
                winsound.PlaySound("SystemNotification", winsound.SND_ALIAS | winsound.SND_ASYNC)

    def fechar(self) -> None:
        if self.aberto:
            self.aberto.janela.destroy()
            self.aberto = None


class Alerta(Moldura):
    largura = 480

    def __init__(self, dono: Alertas, n: Notificacao) -> None:
        self.notificacao = n
        corpo = self._criar(dono, n.titulo)
        px, cor = dono.px, self.cores
        interno = px(self.largura) - 2 * px(16) - 2

        tk.Label(corpo, image=dono.medalhoes[dono.tema()], bg=cor["fundo"], bd=0).pack(
            pady=(px(12), px(14)))
        self._centro(corpo, self._quando(n.pendente), 9, cor["suave"]).pack(fill="x")
        self._centro(corpo, n.titulo, 15, cor["texto"], "bold", wraplength=interno).pack(
            fill="x", pady=(px(4), 0))
        if n.texto:
            self._area_de_texto(corpo, interno, self._escrever)

        botoes = tk.Frame(corpo, bg=cor["fundo"])
        botoes.pack(pady=(px(20), px(8)))
        self._botao(botoes, "Já fiz", lambda: dono.responder(n.id, True), principal=True)
        self._botao(botoes, "Me notifique em 30 minutos",
                    lambda: dono.responder(n.id, False)).pack(padx=0)
        self._fila = self._centro(corpo, "", 9, cor["suave"])
        self._quantos = -1

    @staticmethod
    def _quando(momento: datetime) -> str:
        return f"{DIAS[momento.weekday()]}, {momento:%d/%m} às {momento:%H:%M}"

    def _centro(self, *args, **extra) -> tk.Label:
        rotulo = self._rotulo(*args, **extra)
        rotulo.configure(anchor="center", justify="center")
        return rotulo

    def _escrever(self, t: tk.Text) -> None:
        t.tag_configure("centro", justify="center")
        t.insert("end", self.notificacao.texto, "centro")

    def mostra(self, n: Notificacao) -> bool:
        return (n.titulo, n.texto) == (self.notificacao.titulo, self.notificacao.texto)

    def avisar_fila(self, quantos: int) -> None:
        if quantos == self._quantos:
            return
        self._quantos = quantos
        if quantos:
            self._fila.configure(text=f"Mais {quantos} esperando você")
            self._fila.pack(fill="x", pady=(0, self.dono.px(4)))
        else:
            self._fila.pack_forget()
        self._medir()
        area, largura = area_util(), self.dono.px(self.largura)
        self.janela.geometry(f"{largura}x{self.altura}"
                             f"+{(area.left + area.right - largura) // 2}"
                             f"+{(area.top + area.bottom - self.altura) // 2}")
