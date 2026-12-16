"""Tema claro (branco e azul) e escuro (preto e branco). Vale para a janela, popups e ícones."""
from __future__ import annotations

import json
import winreg

from . import caminhos, registro

log = registro.obter("tema")

OPCOES = ("claro", "escuro", "sistema")
# Cores dos popups. As da janela ficam em ui/estilo.css, com os mesmos valores.
CORES = {
    "claro": {"fundo": "#FFFFFF", "borda": "#B9C0E0", "texto": "#0B1440", "suave": "#59628F",
              "botao": "#EEF0FA", "botao_ativo": "#DDE1F4", "destaque": "#011586",
              "destaque_ativo": "#0A23B0", "sobre_destaque": "#FFFFFF", "selecao": "#C9D0F0"},
    "escuro": {"fundo": "#0A0A0A", "borda": "#3A3A3A", "texto": "#FFFFFF", "suave": "#A3A3A3",
               "botao": "#1F1F1F", "botao_ativo": "#2E2E2E", "destaque": "#FFFFFF",
               "destaque_ativo": "#D9D9D9", "sobre_destaque": "#000000", "selecao": "#4A4A4A"},
}

# Donos dos cards: só o texto muda de cor
SINAIS = {
    "claro": {"verde": "#0B6B3A", "vermelho": "#B3261E", "amarelo": "#8A6100", "azul": "#011586"},
    "escuro": {"verde": "#86D8A5", "vermelho": "#FF9A92", "amarelo": "#F2C94C", "azul": "#FFFFFF"},
}
# Prioridades: etiquetas (fundo, texto), iguais nos dois temas
ETIQUETAS = {"vermelho": ("#B3261E", "#FFFFFF"), "amarelo": ("#F2C037", "#1A1400"),
             "azul": ("#011586", "#FFFFFF")}


def escolhido() -> str:
    try:
        tema = json.loads(caminhos.PREFERENCIAS.read_text(encoding="utf-8"))["tema"]
        return tema if tema in OPCOES else "claro"
    except (OSError, ValueError, KeyError, TypeError):
        return "claro"


def escolher(tema: str) -> None:
    if tema not in OPCOES:
        raise ValueError(tema)
    caminhos.PREFERENCIAS.parent.mkdir(parents=True, exist_ok=True)
    caminhos.PREFERENCIAS.write_text(json.dumps({"tema": tema}), encoding="utf-8")
    log.debug("Tema: %s", tema)


def em_uso() -> str:
    """"claro" ou "escuro", já resolvendo a opção "sistema"."""
    tema = escolhido()
    if tema != "sistema":
        return tema
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows"
                            r"\CurrentVersion\Themes\Personalize") as k:
            return "claro" if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else "escuro"
    except OSError:
        return "claro"
