@echo off
setlocal
pushd "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PY_HOME=%USERPROFILE%\AppData\Local\Temp\concorde-p32-runtime\py312"
set "NODE_HOME=C:\Program Files\WindowsApps\OpenAI.CodexPrimaryRuntime.v26-1218-836-0_26.1218.836.0_x64__3k8sg7r9htsxt\dependencies\node\bin"
if exist "%PY_HOME%\python.exe" set "PATH=%PY_HOME%;%PATH%"
if exist "%NODE_HOME%\node.exe" set "PATH=%NODE_HOME%;%PATH%"
node apps\desktop\start.mjs --scene
if errorlevel 1 pause
popd
