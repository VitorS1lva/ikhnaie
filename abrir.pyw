"""Aberto pelo Windows, sem console: pelo atalho, no clique em um card da central de notificações (`ikhnaie:ID`) e, se
quem usa ligou em Ajustes, ao entrar no Windows."""
import re
import sys

from ikhnaie import inicializacao, lancador

if len(sys.argv) == 1:  # pelo atalho ou pelo Ikhnaie.bat
    sys.exit(lancador.iniciar())
# Qualquer página pode usar este endereço: só passa um id, e o daemon só mostra o popup
if len(sys.argv) == 2 and (m := re.fullmatch(r"ikhnaie:(\d{1,20})/?", sys.argv[1])):
    sys.exit(lancador.mostrar(m[1]))
if sys.argv[1:] == [inicializacao.SEGUNDO_PLANO]:  # o Windows acabou de iniciar
    sys.exit(lancador.em_segundo_plano())
