@echo off
setlocal
set "SF=%~dp0tools\sf.py"
set "CHECK=import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"

if defined STUDIO_FLOW_PYTHON goto configured

python -c "%CHECK%" >nul 2>nul
if not errorlevel 1 goto python
py -3 -c "%CHECK%" >nul 2>nul
if not errorlevel 1 goto launcher

echo 未找到 Python 3.10+；可用 STUDIO_FLOW_PYTHON 指定解释器。 1>&2
exit /b 1

:configured
"%STUDIO_FLOW_PYTHON%" -c "%CHECK%" >nul 2>nul
if errorlevel 1 (
  echo STUDIO_FLOW_PYTHON 不可用或不是 Python 3.10+: %STUDIO_FLOW_PYTHON% 1>&2
  exit /b 1
)
"%STUDIO_FLOW_PYTHON%" "%SF%" %*
exit /b %errorlevel%

:python
python "%SF%" %*
exit /b %errorlevel%

:launcher
py -3 "%SF%" %*
exit /b %errorlevel%
