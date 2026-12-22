.\.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm .\YOBA.spec
if errorlevel 1 exit /b %errorlevel%
if not exist .\dist\locales mkdir .\dist\locales
copy /Y .\locales\ru.json .\dist\locales\ru.json > nul
