"""Ponto de entrada.

    python -m ikhnaie            sobe o daemon, se preciso, e abre a janela
    python -m ikhnaie encerrar   encerra o daemon
    python -m ikhnaie daemon     (interno) processo em segundo plano
    python -m ikhnaie terminal   (interno) Claude Code na cópia de trabalho de um card
"""
import sys
from pathlib import Path


def main() -> int:
    acao = sys.argv[1] if len(sys.argv) > 1 else "iniciar"
    if acao == "daemon":
        from . import daemon
        return daemon.executar()
    if acao == "terminal" and sys.argv[3:]:
        from . import claude
        sessao = "" if sys.argv[3] == "-" else sys.argv[3]
        claude.conversar(Path(sys.argv[2]), [Path(p) for p in sys.argv[4:]], sessao)
        return 0
    from . import lancador
    if acao == "iniciar":
        return lancador.iniciar()
    if acao == "encerrar":
        return lancador.encerrar()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
