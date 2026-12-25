@echo off
cd /d "%~dp0"
py -3.11 -c "import sys; assert sys.maxsize > 2**32" >nul 2>&1
if errorlevel 1 (
  echo Install Python 3.11 64-bit from python.org first.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "import mediapipe as m; import cv2; from PIL import ImageTk; assert hasattr(m, 'solutions')" >nul 2>&1
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install "numpy<2" "mediapipe==0.10.21" "opencv-contrib-python==4.11.0.86" "Pillow>=10"
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" airmouse_desktop.py
if errorlevel 1 goto failed
exit /b
:failed
echo Setup or startup failed. Read the error above.
pause
exit /b 1
