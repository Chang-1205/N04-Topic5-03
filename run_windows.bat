@echo off
REM Launch the single integrated application on port 8502.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  py -3 -m venv .venv || (echo Failed to create virtual environment. Install Python 3.10+ & pause & exit /b 1)
)
if exist .venv\.installed (
  .venv\Scripts\python.exe -c "import importlib.util, sys; sys.exit(0 if all(importlib.util.find_spec(m) for m in ('streamlit', 'langchain_google_genai', 'langchain_community', 'langchain_huggingface', 'langchain_text_splitters', 'faiss', 'sentence_transformers')) else 1)" >nul 2>nul
  if errorlevel 1 (
    call :install_full
    if errorlevel 1 exit /b 1
  )
) else (
  call :install_full
  if errorlevel 1 exit /b 1
)
if not exist .env copy .env.example .env >nul
.venv\Scripts\python.exe -m streamlit run app.py --server.port 8502
exit /b %errorlevel%

:install_full
echo Installing integrated application dependencies...
.venv\Scripts\python.exe -m ensurepip --upgrade
if errorlevel 1 goto install_failed
.venv\Scripts\python.exe -m pip install --upgrade pip
if errorlevel 1 goto install_failed
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto install_failed
echo ok> .venv\.installed
exit /b 0

:install_failed
echo Dependency installation failed. Check your internet connection and try again.
pause
exit /b 1
