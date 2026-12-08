@echo off
setlocal
python -m pip install --upgrade pyinstaller
pyinstaller ^
  --noconfirm ^
  --clean ^
  --windowed ^
  --name CropWater-RS ^
  --icon assets\cropwater_rs.ico ^
  --add-data "assets;assets" ^
  --add-data "software_metadata.json;." ^
  --add-data "kc_ndvi_library.json;." ^
  --hidden-import earthdaily_source ^
  --hidden-import ndvi_compare ^
  cropwater_rs.py
rem The EarthDaily package is deliberately NOT bundled: it is proprietary and
rem cannot be distributed inside a GPL-3.0 executable. See docs/INSTALLATION.md.
echo.
echo Build complete. Check dist\CropWater-RS
pause
