@echo off
rem Builds dist\KeycardSim.exe: one file, no console window. Run from the KeycardSim folder.
cd /d "%~dp0"
if not exist assets mkdir assets
.venv\Scripts\python -m keycardsim.ui.icon assets\keycardsim.ico || exit /b 1
.venv\Scripts\pyinstaller --noconfirm --clean --onefile --windowed --name KeycardSim ^
  --icon assets\keycardsim.ico --paths . keycardsim\__main__.py || exit /b 1
echo Built dist\KeycardSim.exe
