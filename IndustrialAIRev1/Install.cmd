@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if defined PLC_ENDPOINT goto conflict
if defined UI_PORT goto conflict
if defined COMPOSE_PROFILES goto conflict
if exist .env goto conflict
if exist secrets goto conflict
if exist exports\*.* (for /f "delims=" %%a in ('dir /b /a exports') do goto conflict)
set "kit=docker compose -p industrialai-kit -f compose.yaml"
docker info --format "{{.OSType}}" || goto fail
docker volume ls -q | findstr /b industrialai-kit_ >nul && goto conflict
%kit% --profile "*" config -q || goto fail
%kit% --profile setup build bootstrap || goto fail
if not exist exports mkdir exports
mkdir secrets || goto fail
docker run --rm --network none --read-only -v "%CD%\secrets:/keys" industrialai-kit:31221da python -B -c "import secrets,pathlib; [pathlib.Path('/keys',r+'.txt').open('x').write(secrets.token_hex(32)) for r in 'postgres_password plc_ai plc_memory plc_collector plc_program_importer plc_graph_writer'.split()]" || goto fail
%kit% up -d --wait database || goto fail
%kit% --profile setup run --rm --no-deps bootstrap || goto fail
%kit% up -d --wait ollama || goto fail
%kit% exec -T ollama ollama pull gpt-oss:20b || goto fail
%kit% up -d --no-build --wait importer graph dashboard agent || goto fail
%kit% ps || goto fail
echo Ready for import at http://127.0.0.1:8765 - collector disabled.
exit /b 0
:conflict
echo Existing files, volumes or overrides found. Use a clean installation or follow the recovery SOP.
exit /b 2
:fail
echo Installation stopped. Preserve this folder and volumes for review. See SOP.
exit /b 1
