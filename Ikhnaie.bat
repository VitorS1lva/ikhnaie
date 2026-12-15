@echo off
rem Inicia o Ikhnaie. Se ele ja estiver rodando, traz o console para a frente.
cd /d "%~dp0"
py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>nul
if errorlevel 1 (
    echo O Ikhnaie precisa do Python 3.11 ou mais novo: https://www.python.org/downloads/
    pause
    exit /b 1
)
py -3 -m ikhnaie %*
if errorlevel 1 pause
