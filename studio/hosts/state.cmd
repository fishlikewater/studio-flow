@echo off
rem studio-flow 状态注入脚本：供 SessionStart / UserPromptSubmit hook 调用
cd /d "%~dp0..\.."
if exist "studio\run.cmd" (
  call "studio\run.cmd" status
)
