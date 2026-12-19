@echo off
setlocal
pushd "%~dp0"
node apps\desktop\start.mjs --scene
if errorlevel 1 pause
popd
