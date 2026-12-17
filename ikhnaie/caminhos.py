"""Pastas e arquivos do projeto. Tudo fica dentro da própria pasta do Ikhnaie."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
UI = Path(__file__).resolve().parent / "ui"
ASSETS = RAIZ / "assets"
LOGS = RAIZ / "logs"
DADOS = RAIZ / "data"
CONFIG = RAIZ / ".env"
CONFIG_EXEMPLO = RAIZ / ".env.example"
ESTADO = DADOS / "estado.json"
PREFERENCIAS = DADOS / "preferencias.json"
CONVERSAS = DADOS / "conversas"
HISTORICO = DADOS / "historico.db"
PERFIL = DADOS / "webview"
POSICAO = DADOS / "janela.json"
NOTIFICACOES = DADOS / "notificacoes.json"
CHAVE_IPC = DADOS / "ipc.key"
