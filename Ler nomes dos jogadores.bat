@echo off
chcp 65001 >nul
title Ler nomes e dados do jogo - App Carreira 5
cd /d "%~dp0"
echo.
echo  Abra o PES e carregue a carreira antes (pode ficar no menu da Liga Master).
echo  Este programa so LE a memoria do jogo: nao muda nada no jogo nem no save.
echo  Le os nomes dos jogadores e guarda dados da carreira em data\memoria para o Claude estudar.
echo  Pode levar de 2 a 6 minutos. Nao feche o jogo enquanto ele trabalha.
echo.
py "recursos\ler_nomes.py"
