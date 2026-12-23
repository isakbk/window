@echo off
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller
python -m pip install pywebview
python -m PyInstaller --noconfirm --onefile --windowed --name "My Form" --collect-submodules apks_pytoon --paths src --add-data "src\app.py;." --add-data "src\components;components" --add-data "src\pages;pages" src\main.py
if errorlevel 1 (echo Build FAILED & exit /b 1)
echo Done. Your program is dist\My Form.exe
