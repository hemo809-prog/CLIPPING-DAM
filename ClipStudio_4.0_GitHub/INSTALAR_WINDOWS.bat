@echo off
cd /d "%~dp0"
where ffmpeg >nul 2>nul || (
 echo Instala FFmpeg primero: winget install --id Gyan.FFmpeg -e
 echo Despues cierra esta ventana, abre otra y vuelve a ejecutar este archivo.
 pause
 exit /b 1
)
py -3.11 -m venv .venv
if errorlevel 1 (
 echo Instala Python 3.11 de 64 bits desde python.org.
 pause
 exit /b 1
)
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (pause & exit /b 1)
.venv\Scripts\python.exe app.py
pause
