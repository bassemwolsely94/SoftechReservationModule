@echo off
rem Runs the server from the main-runtime worktree (merged main); the venv stays in the main checkout.
cd /d "C:\Users\basse\OneDrive\ElRezeiky Depts\IT Software Development\Claude Development\Reservation Module\.claude\worktrees\main-runtime"
call "C:\Users\basse\OneDrive\ElRezeiky Depts\IT Software Development\Claude Development\Reservation Module\venv\Scripts\activate"
set DJANGO_SETTINGS_MODULE=config.settings
python -m daphne -b 0.0.0.0 -p 8000 config.asgi:application