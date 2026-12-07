@echo off
rem Publish the workshop server on the internet through a Cloudflare Tunnel (Windows).
rem Run install.cmd first. See README.md, "Deploying".
rem
rem   tunnel.cmd --token TOKEN --url https://8806.example.org
rem                                 your own address, as a service that starts at boot (run the
rem                                 Command Prompt as administrator)
rem   tunnel.cmd                    check that tunnel; with none yet, ask for the token and address
rem                                 and set it up. With FC_ALLOW_QUICK_TUNNEL=true in .env (for a
rem                                 demonstration): a temporary https://<words>.trycloudflare.com
rem                                 address instead, until this window closes
rem   tunnel.cmd --check https://8806.example.org
rem                                 check that API GET and POST reach the server through it
rem   tunnel.cmd --help             everything else
rem
rem Installs cloudflared when it is missing (winget, else Cloudflare's build into .tools\).
rem Wrangler is not needed: it deploys Cloudflare Workers and Pages, not tunnels.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo There is no .venv here yet: run install.cmd first.
  pause
  exit /b 1
)
set PYTHONUTF8=1
".venv\Scripts\python.exe" scripts\tunnel.py %*
set "status=%errorlevel%"
rem If it stopped with an error, keep a double-clicked window open so the reason can be read.
if not "%status%"=="0" if not "%status%"=="130" pause
exit /b %status%
