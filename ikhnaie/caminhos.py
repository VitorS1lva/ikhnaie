"""Pastas e arquivos do projeto. Tudo fica dentro da própria pasta do Ikhnaie."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ASSETS = RAIZ / "assets"
LOGS = RAIZ / "logs"
DADOS = RAIZ / "data"
CONFIG = RAIZ / "config.toml"
CONFIG_EXEMPLO = RAIZ / "config.example.toml"
ESTADO = DADOS / "estado.json"
CHAVE_IPC = DADOS / "ipc.key"
