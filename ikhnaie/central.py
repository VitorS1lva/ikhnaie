"""Central de notificações do Windows: guarda os cards cujo popup expirou sem resposta.

O Windows só aceita notificações de programas registrados. O registro é feito nas chaves do
próprio usuário (HKCU), sem administrador, e inclui o endereço `ikhnaie:`, que o clique abre.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import winreg
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from . import caminhos, registro
from .card import Card

log = registro.obter("central")

APP, ENDERECO, GRUPO = "Ikhnaie", "ikhnaie", "cards"
TEXTO_MAX = 200
POWERSHELL = Path(os.environ.get("SystemRoot", r"C:\Windows"),
                  r"System32\WindowsPowerShell\v1.0\powershell.exe")
# O conteúdo chega pela entrada padrão: nada do card vira comando
_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$d = [Console]::In.ReadToEnd() | ConvertFrom-Json
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType = WindowsRuntime]
$central = [Windows.UI.Notifications.ToastNotificationManager]
if (-not $d.xml) { $central::History.Remove($d.tag, $d.grupo, $d.app); exit }
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml($d.xml)
$aviso = New-Object Windows.UI.Notifications.ToastNotification $xml
$aviso.Tag = $d.tag
$aviso.Group = $d.grupo
$aviso.SuppressPopup = $true
$envio = $central::CreateToastNotifier($d.app)
$envio.Show($aviso)
"$($envio.Setting)"
"""


def registrar() -> None:
    """Registra o nome, o ícone e o endereço. Refeito a cada início: a pasta pode ter mudado."""
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    classes = r"Software\Classes"
    valores = [
        (rf"{classes}\AppUserModelId\{APP}", "DisplayName", "Ikhnaie"),
        (rf"{classes}\AppUserModelId\{APP}", "IconUri", str(caminhos.ASSETS / "notificacao.png")),
        (rf"{classes}\{ENDERECO}", "", "URL:Ikhnaie"),
        (rf"{classes}\{ENDERECO}", "URL Protocol", ""),
        (rf"{classes}\{ENDERECO}\shell\open\command", "",
         f'"{pythonw}" "{caminhos.RAIZ / "abrir.pyw"}" "%1"'),
    ]
    try:
        for chave, nome, valor in valores:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, chave) as k:
                winreg.SetValueEx(k, nome, 0, winreg.REG_SZ, valor)
    except OSError as e:
        log.warning("Não consegui registrar o Ikhnaie na central de notificações: %s", e)


def montar(card: Card) -> str:
    """XML da notificação. O texto do card vem de terceiros e vai sempre escapado."""
    titulo = f"{card.autor} respondeu: {card.titulo}" if card.resposta else card.titulo
    coluna = " • ".join(p for p in (card.origem, card.coluna, card.responsavel) if p)
    texto = " ".join(card.texto.split())
    if len(texto) > TEXTO_MAX:
        texto = texto[:TEXTO_MAX - 1] + "…"
    abrir = (f' activationType="protocol" launch={quoteattr(f"{ENDERECO}:{card.id}")}'
             if card.id else "")
    linhas = "".join(f"<text>{escape(t)}</text>" for t in (titulo, coluna, texto) if t)
    return (f'<toast{abrir}><visual><binding template="ToastGeneric">{linhas}</binding></visual>'
            '<audio silent="true"/></toast>')


def _powershell(**dados: str) -> str:
    r = subprocess.run([str(POWERSHELL), "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
                       input=json.dumps({"app": APP, "grupo": GRUPO, **dados}),
                       capture_output=True, text=True, errors="replace", timeout=30,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    if r.returncode:
        raise OSError(" ".join(r.stderr.split())[:300])
    return r.stdout.strip()


class Central:
    """Não bloqueia quem chama: cada pedido leva cerca de um segundo em outra thread."""

    def __init__(self) -> None:
        self._trava = threading.Lock()  # mantém a ordem entre guardar e retirar

    def guardar(self, card: Card) -> None:
        self._em_outra_thread(self._guardar, card)

    def retirar(self, card: Card) -> None:
        """Quem usa agiu no card: um aviso antigo dele não faz mais sentido."""
        self._em_outra_thread(self._retirar, card)

    def _em_outra_thread(self, funcao, card: Card) -> None:
        def trabalho():
            with self._trava:
                try:
                    funcao(card)
                except (OSError, subprocess.SubprocessError) as e:
                    log.warning("Central de notificações indisponível: %s", e)
        threading.Thread(target=trabalho, name="central", daemon=True).start()

    def _guardar(self, card: Card) -> None:
        situacao = _powershell(tag=card.id or "exemplo", xml=montar(card))
        if situacao == "Enabled":
            log.info("%s foi para a central de notificações", card.chave or card.titulo,
                     extra=registro.no_historico("Foi para a central de notificações", card))
        else:
            log.warning("As notificações do Ikhnaie estão desligadas no Windows (%s)", situacao)

    def _retirar(self, card: Card) -> None:
        _powershell(tag=card.id or "exemplo")
