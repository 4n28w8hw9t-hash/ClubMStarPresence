@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Сборка ClubMStarPresence.exe ===
echo.

python club_mstar_presence.py --check
if errorlevel 1 goto noid

python -m pip install --upgrade pypresence psutil pystray pillow pyinstaller
if errorlevel 1 goto fail

set ICON=
if exist icon.ico set ICON=--icon icon.ico

python -m PyInstaller --noconfirm --clean --onefile --windowed --hidden-import tkinter --hidden-import tkinter.filedialog --exclude-module PIL._avif --exclude-module PIL.AvifImagePlugin --exclude-module PIL._webp --exclude-module PIL.WebPImagePlugin --exclude-module PIL._imagingcms --exclude-module PIL.ImageCms --exclude-module PIL._imagingmath --exclude-module numpy %ICON% --name ClubMStarPresence club_mstar_presence.py
if errorlevel 1 goto fail

echo.
echo ГОТОВО: dist\ClubMStarPresence.exe
echo Этот один файл можно отправить друзьям: двойной клик - и всё установлено.
pause
exit /b 0

:noid
echo.
echo Откройте club_mstar_presence.py в Блокноте и впишите CLIENT_ID (Application ID из Developer Portal).
pause
exit /b 1

:fail
echo.
echo Ошибка сборки. Пришлите текст из этого окна.
pause
exit /b 1
