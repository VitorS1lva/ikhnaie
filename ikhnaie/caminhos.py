"""Pastas e arquivos do projeto. Tudo fica dentro da própria pasta do Ikhnaie."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ASSETS = RAIZ / "assets"
LOGS = RAIZ / "logs"
DADOS = RAIZ / "data"
CONFIG = RAIZ / ".env"
CONFIG_EXEMPLO = RAIZ / ".env.example"
ESTADO = DADOS / "estado.json"
CHAVE_IPC = DADOS / "ipc.key"
