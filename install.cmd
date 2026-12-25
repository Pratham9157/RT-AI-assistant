@rem Double-click this file to install RT. It starts install.ps1, which Windows does not run on a double-click.
@rem The full path matters: otherwise Windows would first look for a powershell.exe beside this file.
@"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
