"""Aberto pelo Windows ao clicar em um card na central de notificações (`ikhnaie:ID`)."""
import re
import sys

from ikhnaie import lancador

# Qualquer página pode usar este endereço: só passa um id, e o daemon só mostra o popup
if len(sys.argv) == 2 and (m := re.fullmatch(r"ikhnaie:(\d{1,20})/?", sys.argv[1])):
    sys.exit(lancador.mostrar(m[1]))
