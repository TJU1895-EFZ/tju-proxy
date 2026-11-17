@echo off
setlocal
title tju-proxy gateway (127.0.0.1:4000)
cd /d "%~dp0"

echo ============================================================
echo   tju-proxy - Claude Code local gateway
echo   endpoint : http://127.0.0.1:4000
echo   backends : tju-llm ^| deepseek-v4-pro ^| deepseek-flash
echo ============================================================
echo.

if "%TJU_API_KEY%"=="" goto NO_TJU_KEY
if "%DEEPSEEK_API_KEY%"=="" goto NO_DS_KEY

rem Guard: refuse to start when config.yaml is missing or has no
rem "model_list:" line -- LiteLLM would then come up with an empty model
rem list and every request would fail with "Invalid model name".
rem NOTE: this only checks that such a line exists; it does NOT detect a
rem UTF-8 BOM (a BOM'd config still passes this check).
findstr /b /c:"model_list:" config.yaml >nul 2>&1
if errorlevel 1 goto BAD_CONFIG

rem If something already listens on :4000, stop it (double-click = restart
rem with the current config).
for /f "tokens=5" %%p in ('netstat -ano ^| findstr "LISTENING" ^| findstr ":4000 "') do (
    echo [INFO] stopping old gateway on :4000, PID=%%p
    taskkill /PID %%p /F >nul 2>&1
)
ping -n 2 127.0.0.1 >nul

rem Force UTF-8 default encoding: LiteLLM opens config.yaml with the locale
rem codec, which is GBK on Chinese Windows and would reject non-ASCII bytes.
set PYTHONUTF8=1
set LITELLM_LOCAL_MODEL_COST_MAP=True
set LITELLM_TELEMETRY=False

echo [INFO] starting LiteLLM, first start takes ~15s
echo [INFO] logs are printed in this window; closing it stops the gateway
echo [INFO] self-check once up: http://127.0.0.1:4000/v1/models
echo.

".venv-litellm\Scripts\litellm.exe" --config config.yaml --host 127.0.0.1 --port 4000

echo.
echo [WARN] gateway exited, errorlevel=%ERRORLEVEL%
pause
exit /b 0

:NO_TJU_KEY
echo [ERROR] environment variable TJU_API_KEY is not set.
echo         run once:  setx TJU_API_KEY "tk-your-key"
echo         then reopen this window.
echo.
pause
exit /b 1

:NO_DS_KEY
echo [ERROR] environment variable DEEPSEEK_API_KEY is not set.
echo         run once:  setx DEEPSEEK_API_KEY "sk-your-key"
echo         then reopen this window.
echo.
pause
exit /b 1

:BAD_CONFIG
echo [ERROR] config.yaml is missing or has no "model_list:" line.
echo         LiteLLM would start with an empty model list and every
echo         request would fail with "Invalid model name".
echo         Check that the file exists, is complete, and is not garbled.
echo.
pause
exit /b 1
