@echo off
rem Debug launcher: visible console + log (for diagnosing tray icon issues)
"D:\MYPROJECTS\Eyedim-build\venv\Scripts\python.exe" "%~dp0eyedim.pyw" > "%TEMP%\eyedim_explorer.log" 2>&1
