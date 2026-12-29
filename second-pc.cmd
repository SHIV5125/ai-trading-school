@echo off
rem Runs the big AI on a second PC with a strong graphics card (16 GB). It only asks an AI questions about past days and uploads its answers.
rem It never trades and needs no password file. Stop it at any time with Ctrl+C: it continues where it stopped the next time you start it.
setlocal
cd /d "%~dp0"
set "MODEL=gpt-oss:20b"
set "WHAT=ask"
if /i "%~1"=="try" set "WHAT=try"
if not "%~2"=="" set "MODEL=%~2"
set "ANSWERS=%~dp0data\past-days"
set "REPO=https://SHIV5125@github.com/SHIV5125/ai-trading-school.git"
set "DB_PASSWORD=none"

if exist "backend\.env" if /i not "%WHAT%"=="try" (
  echo This is the PC that trades. Start this file on the other PC.
  goto end
)

set "MISSING="
where git >nul 2>nul || (set "MISSING=1" & echo Missing: Git.         Install it with:  winget install Git.Git)
py -3.13 --version >nul 2>nul || (set "MISSING=1" & echo Missing: Python 3.13. Install it with:  winget install Python.Python.3.13)
where ollama >nul 2>nul || (set "MISSING=1" & echo Missing: Ollama.      Install it with:  winget install Ollama.Ollama)
if defined MISSING (
  echo.
  echo Install what is missing, close this window and start this file again.
  goto end
)

if not exist "backend\.venv\Scripts\python.exe" (
  echo Getting the program ready. This takes a minute, once.
  py -3.13 -m venv backend\.venv || goto failed
)
backend\.venv\Scripts\python.exe -m pip install -q --disable-pip-version-check -r backend\requirements.txt || goto failed

if not exist "%ANSWERS%\.git" git clone -q --single-branch --branch past-days "%REPO%" "%ANSWERS%" || goto failed
git -C "%ANSWERS%" config user.name SHIV5125
git -C "%ANSWERS%" config user.email SHIV5125@users.noreply.github.com
git -C "%ANSWERS%" pull -q --rebase origin past-days || goto failed
if /i "%WHAT%"=="ask" (
  echo Checking that the answers can be uploaded. GitHub may ask you to sign in, once.
  git -C "%ANSWERS%" push -q --dry-run origin HEAD:past-days || goto failed
)

curl -fsS -o nul http://127.0.0.1:11434/api/version 2>nul || (
  start "Ollama" /min ollama serve
  timeout /t 8 /nobreak >nul
)
ollama show "%MODEL%" >nul 2>nul || (
  echo The AI %MODEL% has to be downloaded once. The big one is 14 GB.
  choice /m "Download it now"
  if errorlevel 2 goto end
  ollama pull "%MODEL%" || goto failed
)

cd backend
.venv\Scripts\python.exe -u -m research.past_days %WHAT% "%MODEL%" "%ANSWERS%"
if errorlevel 1 echo It stopped because of the problem above. Start this file again to continue.
ollama stop "%MODEL%" >nul 2>nul
goto end

:failed
echo.
echo That step did not work. The message above says why.
:end
echo.
pause
