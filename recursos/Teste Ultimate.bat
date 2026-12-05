@echo off
chcp 65001 >nul
title Teste do Ultimate - App Carreira
cd /d "%~dp0"
py -c "import numpy" 2>nul || py -m pip install numpy --quiet --disable-pip-version-check
py teste_ultimate.py
