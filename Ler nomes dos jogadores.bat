@echo off
chcp 65001 >nul
title Ler nomes dos jogadores - App Carreira 5
cd /d "%~dp0"
echo.
echo  Abra o PES e carregue a carreira antes (pode ficar no menu da Liga Master).
echo  Este programa so LE a memoria do jogo: nao muda nada no jogo nem no save.
echo.
py "recursos\ler_nomes.py"
