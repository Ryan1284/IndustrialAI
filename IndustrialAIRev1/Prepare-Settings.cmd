@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist .env exit /b 2
if defined PLC_ENDPOINT exit /b 2
docker compose -p industrialai-kit -f compose.yaml run --rm --no-deps dashboard python -B -c "import collector as c, site_config as s; c.Manager(s.defaults(c))"
exit /b %ERRORLEVEL%
