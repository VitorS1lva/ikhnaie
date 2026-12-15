"""Ponto de entrada.

    python -m ikhnaie            sobe o daemon, se preciso, e abre o console
    python -m ikhnaie encerrar   encerra o daemon
    python -m ikhnaie daemon     (interno) processo em segundo plano
    python -m ikhnaie console    (interno) janela de console
    python -m ikhnaie resolver ID [contexto]  (interno) janela que resolve um card
"""
import sys
import traceback


def _console() -> int:
    from . import console, ipc
    try:
        return console.executar()
    except Exception:
        texto = traceback.format_exc()
        print(texto)
        try:  # o console não tem log próprio: o daemon registra por ele
            ipc.conectar().enviar({"cmd": "erro", "texto": texto})
        except OSError:
            pass
        input("O console falhou. Pressione Enter para fechar.")
        return 1


def main() -> int:
    acao = sys.argv[1] if len(sys.argv) > 1 else "iniciar"
    if acao == "daemon":
        from . import daemon
        return daemon.executar()
    if acao == "console":
        return _console()
    if acao == "resolver" and sys.argv[2:] and sys.argv[2].isdecimal():
        from . import resolver
        return resolver.executar(sys.argv[2], sys.argv[3:] == ["contexto"])
    from . import lancador
    if acao == "iniciar":
        return lancador.iniciar()
    if acao == "encerrar":
        return lancador.encerrar()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
