@echo off
rem Dev-run of the current working tree (venv has all dependencies).
rem IMPORTANT: exit the installed Eyedim from the tray first, otherwise
rem the second instance cannot create its tray icon.
start "" "D:\MYPROJECTS\Eyedim-build\venv\Scripts\pythonw.exe" "%~dp0eyedim.pyw"
