@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv (
  echo Первый запуск: устанавливаю библиотеки, это займёт около минуты.
  py -3 -m venv .venv 2>nul || python -m venv .venv
)
.venv\Scripts\python -m pip install -q --disable-pip-version-check -r requirements.txt || goto :fail
echo Система откроется в браузере: http://127.0.0.1:8000
echo Чтобы остановить её, закройте это окно.
start /b cmd /c "ping -n 4 127.0.0.1 >nul & start http://127.0.0.1:8000"
.venv\Scripts\python -m uvicorn app.main:app --port 8000 --log-level warning
exit /b
:fail
echo Нужен Python 3.11 или новее: https://www.python.org/downloads/
pause
