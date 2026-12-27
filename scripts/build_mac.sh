#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p build/Album.iconset
QT_QPA_PLATFORM=offscreen .venv/bin/python - <<'PY'
from PySide6.QtWidgets import QApplication
from studio.widgets import LOGO, svg
app = QApplication([])
for size in (16,32,128,256,512):
    for mult, tag in [(1,""), (2,"@2x")]:
        n = size*mult//2
        assert svg(LOGO,n,n,"0 0 40 40").save(f"build/Album.iconset/icon_{size}x{size}{tag}.png")
PY
iconutil -c icns build/Album.iconset -o build/Album.icns
.venv/bin/pyinstaller --noconfirm --windowed --paths "$PWD" --name "素材整理助手" --icon build/Album.icns \
  --osx-bundle-identifier local.materials.organize --add-data 'assets:assets' \
  --add-data 'LICENSE:docs' --add-data 'docs/THIRD_PARTY_NOTICES.md:docs' \
  --add-data 'docs/licenses:docs/licenses' --add-data 'docs/sources.json:docs' \
  --additional-hooks-dir scripts/pyinstaller \
  --collect-all pi_heif --exclude-module av --exclude-module pillow_heif --exclude-module numpy main.py

app="dist/素材整理助手.app"
.venv/bin/python -m scripts.bundle_adb "$app"
codesign --verify --strict "$app/Contents/Helpers/adb"
version=$(.venv/bin/python -c 'from studio.updates import VERSION; print(VERSION)')
plutil -replace CFBundleShortVersionString -string "$version" "$app/Contents/Info.plist"
codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"
"$app/Contents/MacOS/素材整理助手" --self-test
ditto -c -k --norsrc --keepParent "$app" dist/MaterialsOrganize-macOS-arm64.zip
