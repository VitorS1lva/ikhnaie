"""Popups dos cards, empilhados no canto inferior direito. Só na thread principal."""
from __future__ import annotations

import ctypes
import tkinter as tk
import winsound
from collections import deque
from ctypes import wintypes
from typing import Callable

from . import caminhos, navegador, registro
from .card import Card
from .config import Config

log = registro.obter("popup")

FUNDO, BORDA, TEXTO, SUAVE = "#161514", "#3A3733", "#F2EEE4", "#A8A297"
BOTAO, BOTAO_ATIVO = "#2A2825", "#3A3733"
DOURADO = "#BEA678"
LARGURA, MARGEM, LINHAS_MAX, LINKS_MAX = 460, 12, 10, 3

# (deu certo?, mensagem)
AoTerminar = Callable[[bool, str], None]
ESCALAS = (100, 125, 150, 175, 200, 250, 300)  # assets/popup-*.png

user32 = ctypes.WinDLL("user32")
user32.GetAncestor.restype = wintypes.HWND
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t)


def _area_util() -> wintypes.RECT:
    """Tela principal sem a barra de tarefas."""
    r = wintypes.RECT()
    user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
    return r


class Popups:
    """Janelas dos cards.

    `atrelar(card, ao_terminar)` não pode bloquear e deve responder na thread principal.
    `resolver(card, com_contexto)` abre a janela do Claude e devolve o motivo se não conseguir.
    `ao_expirar(card)` é chamado quando o tempo acaba sem nenhuma ação, e `ao_agir(card)`
    na primeira ação que não passa por `atrelar` ou `resolver`. Nenhum dos dois pode bloquear.
    """

    def __init__(self, raiz: tk.Tk, cfg: Config,
                 atrelar: Callable[[Card, AoTerminar], None],
                 resolver: Callable[[Card, bool], str], ao_expirar: Callable[[Card], None],
                 ao_agir: Callable[[Card], None]) -> None:
        self.raiz, self.cfg = raiz, cfg
        self.ao_expirar, self.ao_agir = ao_expirar, ao_agir
        self.atrelar, self.resolver = atrelar, resolver
        self.escala = raiz.winfo_fpixels("1i") / 96
        self._abertos: list[Popup] = []
        self._fila: deque[Card] = deque()
        pct = min(ESCALAS, key=lambda p: abs(p - self.escala * 100))
        self.simbolo = tk.PhotoImage(master=raiz, file=str(caminhos.ASSETS / f"popup-{pct}.png"))

    def px(self, n: float) -> int:
        return round(n * self.escala)

    def mostrar(self, card: Card) -> None:
        if card.id and any(c.id == card.id for c in
                           [*self._fila, *(p.card for p in self._abertos)]):
            return  # o aviso deste card ainda está na tela ou na fila
        self._fila.append(card)
        self._avancar(som=True)

    def fechou(self, popup: Popup) -> None:
        self._abertos.remove(popup)
        self._avancar()

    def fechar_todos(self) -> None:
        self._fila.clear()
        for p in list(self._abertos):
            p.dispensar()

    def _avancar(self, som: bool = False) -> None:
        """Abre o que couber da fila e reposiciona a pilha."""
        abriu = False
        while self._fila and len(self._abertos) < self.cfg.popup_maximo:
            card = self._fila.popleft()
            try:
                novo = Popup(self, card)
            except Exception:
                log.exception("Falha ao abrir o popup de %r", card.titulo)
                continue
            area = _area_util()
            ocupado = sum(p.altura + self.px(MARGEM) for p in self._abertos)
            if self._abertos and ocupado + novo.altura + self.px(MARGEM) > area.bottom - area.top:
                novo.janela.destroy()  # não cabe na tela: espera alguém fechar
                self._fila.appendleft(card)
                break
            self._abertos.append(novo)
            novo.comecar()
            abriu = True
            log.debug("Popup aberto: %s", card.titulo)
        for p in self._abertos:
            p.avisar_fila(len(self._fila) if p is self._abertos[0] else 0)
        self._posicionar()
        if abriu and som and self.cfg.som:
            winsound.PlaySound("SystemNotification", winsound.SND_ALIAS | winsound.SND_ASYNC)

    def _posicionar(self) -> None:
        area, m = _area_util(), self.px(MARGEM)
        y = area.bottom
        for p in self._abertos:
            y -= p.altura + m
            p.janela.geometry(f"{self.px(LARGURA)}x{p.altura}"
                              f"+{area.right - self.px(LARGURA) - m}+{y}")


class Popup:
    def __init__(self, dono: Popups, card: Card) -> None:
        self.dono, self.card = dono, card
        px = dono.px
        j = self.janela = tk.Toplevel(dono.raiz, bg=BORDA)
        j.withdraw()
        j.overrideredirect(True)
        j.attributes("-topmost", True)
        j.title("Ikhnaie: " + card.titulo)
        self._preparar_janela()
        corpo = tk.Frame(j, bg=FUNDO, padx=px(16), pady=px(14))
        corpo.pack(fill="both", expand=True, padx=1, pady=1)

        topo = tk.Frame(corpo, bg=FUNDO)
        topo.pack(fill="x")
        tk.Label(topo, image=dono.simbolo, bg=FUNDO, bd=0).pack(side="left", padx=(0, px(10)))
        fechar = tk.Label(topo, text="✕", bg=FUNDO, fg=SUAVE, font=("Segoe UI", 11),
                          cursor="hand2", padx=px(6))
        fechar.pack(side="right")
        fechar.bind("<Button-1>", lambda _: self.dispensar())
        origem = "  ·  ".join(p for p in (card.origem or "Ikhnaie",
                                          card.autor, f"{card.quando:%d/%m %H:%M}") if p)
        self._rotulo(topo, origem, 9, SUAVE).pack(side="left", fill="x", expand=True)

        interno = px(LARGURA) - 2 * px(16) - 2
        if card.lembrete:
            dono_atual = f"com {card.responsavel}" if card.responsavel else "sem responsável"
            self._rotulo(corpo, f"Lembrete: este card continua {dono_atual}", 9, DOURADO).pack(
                fill="x", pady=(px(10), 0))
        self._rotulo(corpo, card.titulo, 12, TEXTO, "bold", wraplength=interno).pack(
            fill="x", pady=(px(10), 0))
        if card.campos or card.texto:
            self._conteudo(corpo, interno)

        self._contador: tk.Label | None = None
        self._aviso: tk.Label | None = None
        self._agiu = False
        self._relogio: str | None = None
        if card.acoes:
            self._acoes = tk.Frame(corpo, bg=FUNDO)
            self._acoes.pack(fill="x", pady=(px(14), 0))
            self._montar_acoes()

        rodape = tk.Frame(corpo, bg=FUNDO)
        rodape.pack(fill="x", pady=(px(8 if card.acoes else 12), 0))
        if card.permalink:
            self._botao(rodape, "Abrir no Jira", lambda: self._abrir(card.permalink))
        for rotulo, url in card.links[:LINKS_MAX - bool(card.permalink)]:
            curto = rotulo if len(rotulo) <= 18 else rotulo[:17] + "…"
            self._botao(rodape, curto, lambda u=url: self._abrir(u))
        self._botao(rodape, "Copiar", self._copiar)

        self._fila = self._rotulo(corpo, "", 9, SUAVE)
        self._fila.configure(cursor="hand2")
        self._fila.bind("<Button-1>", lambda _: dono.fechar_todos())
        self._medir()

    def _preparar_janela(self) -> None:
        """Abre fora da tela: o Tk só calcula quebras de linha em janelas já exibidas."""
        j, px = self.janela, self.dono.px
        j.geometry(f"{px(LARGURA)}x{px(1500)}+-20000+0")
        j.update_idletasks()
        hwnd = wintypes.HWND(user32.GetAncestor(wintypes.HWND(j.winfo_id()), 2))
        # NOACTIVATE: o popup não rouba o foco de quem está digitando em outra janela
        estilo = user32.GetWindowLongPtrW(hwnd, -20) | 0x08000000 | 0x00000080
        user32.SetWindowLongPtrW(hwnd, -20, estilo)
        redondo = ctypes.c_int(2)  # cantos arredondados do Windows 11
        ctypes.WinDLL("dwmapi").DwmSetWindowAttribute(hwnd, 33, ctypes.byref(redondo), 4)
        j.deiconify()

    def _medir(self) -> None:
        self.janela.update_idletasks()
        self.altura = self.janela.winfo_reqheight()

    @staticmethod
    def _rotulo(pai, texto, tamanho, cor, peso="normal", **extra) -> tk.Label:
        return tk.Label(pai, text=texto, bg=FUNDO, fg=cor, font=("Segoe UI", tamanho, peso),
                        anchor="w", justify="left", bd=0, padx=0, **extra)

    def _conteudo(self, pai: tk.Frame, largura: int) -> None:
        px = self.dono.px
        quadro = tk.Frame(pai, bg=FUNDO, width=largura, height=px(400))
        quadro.pack(fill="x", pady=(px(8), 0))
        quadro.pack_propagate(False)
        t = tk.Text(quadro, bg=FUNDO, fg=TEXTO, bd=0, highlightthickness=0, wrap="word",
                    font=("Segoe UI", 10), padx=0, pady=0, cursor="arrow", spacing3=px(2),
                    selectbackground="#4A4640", selectforeground=TEXTO)
        t.pack(fill="both", expand=True)
        t.tag_configure("rotulo", foreground=SUAVE)
        for i, (rotulo, valor) in enumerate(self.card.campos):
            t.insert("end", ("\n" if i else "") + rotulo + "  ", "rotulo", valor, "")
        if self.card.texto:
            t.insert("end", ("\n\n" if self.card.campos else "") + self.card.texto)
        t.configure(state="disabled")

        # A altura acompanha o texto até LINHAS_MAX; depois disso, rola com o mouse
        quadro.update_idletasks()
        total = int(t.tk.call(t, "count", "-update", "-ypixels", "1.0", "end"))
        linha = int(t.tk.call("font", "metrics", t.cget("font"), "-linespace")) + px(2)
        quadro.configure(height=min(total, linha * LINHAS_MAX))
        if total > linha * LINHAS_MAX:
            self._rotulo(pai, "Role para ver o restante", 9, SUAVE).pack(fill="x",
                                                                        pady=(px(4), 0))

    def _botao(self, pai: tk.Frame, texto: str, acao, cor: str = TEXTO) -> tk.Label:
        px = self.dono.px
        b = tk.Label(pai, text=texto, bg=BOTAO, fg=cor, font=("Segoe UI", 9), padx=px(10),
                     pady=px(5), cursor="hand2")
        b.pack(side="left", padx=(0, px(6)))
        b.bind("<Enter>", lambda _: b.configure(bg=BOTAO_ATIVO))
        b.bind("<Leave>", lambda _: b.configure(bg=BOTAO))
        b.bind("<Button-1>", lambda _: acao())
        return b

    # --- ações sobre o card ---

    def _montar_acoes(self, erro: str = "") -> None:
        for w in self._acoes.winfo_children():
            w.destroy()
        interno = self.dono.px(LARGURA) - 2 * self.dono.px(16) - 2
        if erro:
            self._rotulo(self._acoes, erro, 9, DOURADO, wraplength=interno).pack(
                fill="x", pady=(0, self.dono.px(6)))
        linha, outra = tk.Frame(self._acoes, bg=FUNDO), tk.Frame(self._acoes, bg=FUNDO)
        linha.pack(fill="x")
        outra.pack(fill="x", pady=(self.dono.px(8), 0))
        if not self.card.meu:
            self._botao(linha, "Atrelar a mim", self._atrelar)
            self._botao(linha, "Resolver sem atrelar a mim", self._resolver)
        else:
            self._botao(linha, "Resolver", self._resolver)
        self._botao(outra, "Resolver dando contexto ao Claude", lambda: self._resolver(True))
        self._contador = self._botao(linha, "", lambda: self._nada("escolha do usuário"))
        self._pintar_contador(self.dono.cfg.popup_segundos)

    def _pintar_contador(self, restam: int) -> None:
        self._contador.configure(text=f"{restam} s   Não fazer nada")

    def comecar(self) -> None:
        """Inicia a contagem. Só quando o popup aparece: na fila o tempo não corre."""
        if self.card.acoes:
            self._contar(self.dono.cfg.popup_segundos)

    def _contar(self, restam: int) -> None:
        if restam <= 0:
            if not self._agiu:
                self.dono.ao_expirar(self.card)
            log.info("%s: nada a fazer (tempo esgotado)", self.card.chave or self.card.titulo)
            self.fechar()
            return
        self._pintar_contador(restam)
        self._relogio = self.janela.after(1000, self._contar, restam - 1)

    def _parar_relogio(self) -> None:
        if self._relogio:
            self.janela.after_cancel(self._relogio)
            self._relogio = None

    def dispensar(self) -> None:
        """Fechado por quem usa, sem escolher uma ação."""
        if self.card.acoes:
            self._nada("fechado pelo usuário")
        else:
            self.fechar()

    def _agir(self) -> None:
        if self.card.acoes and not self._agiu:
            self._agiu = True
            self.dono.ao_agir(self.card)

    def _nada(self, motivo: str) -> None:
        self._agir()
        log.info("%s: nada a fazer (%s)", self.card.chave or self.card.titulo, motivo)
        self.fechar()

    def _resolver(self, com_contexto: bool = False) -> None:
        if motivo := self.dono.resolver(self.card, com_contexto):
            self._mensagem(motivo)
        else:
            self.fechar()

    def _atrelar(self) -> None:
        self._parar_relogio()
        self._mensagem("Atrelando a você…", limpar=True)
        self.dono.atrelar(self.card, self._atrelado)

    def _atrelado(self, ok: bool, texto: str) -> None:
        if not self.janela.winfo_exists():
            return
        if ok:
            self._mensagem(texto, limpar=True)
            self._relogio = self.janela.after(3000, self.fechar)
        else:
            self._montar_acoes(f"Não foi possível atrelar: {texto}")
            self._ajustar()
            self.comecar()

    def _mensagem(self, texto: str, limpar: bool = False) -> None:
        """Mostra um texto acima dos botões ou, com `limpar`, no lugar deles."""
        if self._aviso and self._aviso.winfo_exists():
            self._aviso.destroy()
        botoes = self._acoes.winfo_children()
        if limpar:
            for w in botoes:
                w.destroy()
        self._aviso = self._rotulo(self._acoes, texto, 9, DOURADO)
        if limpar or not botoes:
            self._aviso.pack(fill="x")
        else:
            self._aviso.pack(fill="x", pady=(0, self.dono.px(6)), before=botoes[0])
        self._ajustar()

    def _ajustar(self) -> None:
        self._medir()
        self.dono._posicionar()

    def avisar_fila(self, quantos: int) -> None:
        if quantos:
            self._fila.configure(text=f"Mais {quantos} na fila. Clique para fechar todos")
            self._fila.pack(fill="x", pady=(self.dono.px(10), 0))
        else:
            self._fila.pack_forget()
        self._medir()

    def fechar(self) -> None:
        if self.janela.winfo_exists():
            self._parar_relogio()
            self.janela.destroy()
            self.dono.fechou(self)

    def _abrir(self, url: str) -> None:
        self._agir()
        navegador.abrir(url, self.dono.cfg.navegador)

    def _copiar(self) -> None:
        self._agir()
        c = self.card
        partes = [c.titulo, *(f"{r}: {v}" for r, v in c.campos), c.texto,
                  *(u for _, u in c.links), c.permalink]
        self.dono.raiz.clipboard_clear()
        self.dono.raiz.clipboard_append("\n".join(p for p in partes if p))
