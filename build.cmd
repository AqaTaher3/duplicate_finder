@echo off
cd /d "%~dp0"
python -m pip install -r requirements.txt "pyinstaller>=6.12,<7" || exit /b 1
python -m unittest discover -s tests || exit /b 1
python -m PyInstaller --clean --noconfirm --windowed --name DuplicateFinder --collect-all cv2 duplicate_finder\__main__.py || exit /b 1
"%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" windows.iss || exit /b 1
