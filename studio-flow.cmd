@echo off
rem 统一委托 studio\run.cmd，复用同一套 Python 3.10+ 发现逻辑
call "%~dp0studio\run.cmd" %*
