@echo off
rem FCguestsys installer for Windows. Double-click this file, or run it from a command prompt with
rem the same options as install.ps1, e.g.  install.cmd -Https -Demo
rem
rem It runs install.ps1 with "-ExecutionPolicy Bypass", so it works whatever this computer's
rem PowerShell execution policy is (by default Windows runs no .ps1 files at all, signed or not).
rem A policy set by a school or company (Group Policy) wins over Bypass; then install.ps1's
rem signature is what counts: trust install-signing.cer once, see "Windows" in the README.
setlocal
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
set "status=%errorlevel%"
rem If Windows refused to start the script, keep the window open so the reason can be read.
if not "%status%"=="0" pause
exit /b %status%
