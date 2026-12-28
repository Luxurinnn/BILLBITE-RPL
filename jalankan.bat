@echo off
REM ===== FJ BILLIARD - jalankan dengan klik dua kali file ini (Windows) =====
cd /d "%~dp0"
if not exist .venv (
  echo Membuat virtual environment...
  python -m venv .venv
)
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt
if not exist fj_billiard.db (
  echo Menyiapkan database demo...
  python setup_demo.py
)
echo.
echo Buka browser: http://127.0.0.1:5000
python main.py
pause
