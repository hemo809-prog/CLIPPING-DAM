@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    echo No se encuentra el entorno .venv. Coloca este archivo en la carpeta original de ClipStudio.
    pause
    exit /b 1
)
echo Instalando detector de caras local para ClipStudio 3.3...
.venv\Scripts\python.exe -m pip install --disable-pip-version-check "opencv-python-headless>=4.8,<5"
if errorlevel 1 (
    echo No se pudo instalar OpenCV. Puedes seguir usando el encuadre manual.
    pause
    exit /b 1
)
.venv\Scripts\python.exe -c "import cv2; print('OpenCV disponible:', cv2.__version__)"
if errorlevel 1 (
    echo No se pudo cargar OpenCV. Usa el encuadre manual o revisa el error.
    pause
    exit /b 1
)
echo Instalacion terminada. Abre ABRIR_WINDOWS.bat.
pause
