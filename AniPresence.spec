# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks.qt import pyside6_library_info

# WebView2 uses the system Edge runtime. Collecting the whole webview plugin
# directory would also pull in the Chromium-based Qt WebEngine backend.
webview_plugin = Path(pyside6_library_info.location["PluginsPath"]) / "webview/qtwebview_webview2.dll"

# Do not let development bridge credentials enter even intermediate build output.
extension_data = [(str(path), "extension") for path in Path("browser-extension").iterdir()
                  if path.is_file() and path.name != "settings.json"]
a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[(str(webview_plugin), "PySide6/plugins/webview")],
    datas=extension_data + [('assets/logo_256.png', 'assets'),
           ('assets/wordmark.png', 'assets'), ('assets/theme-atlas.webp', 'assets'),
             ('assets/themes', 'assets/themes'),
             ('assets/integrations', 'assets/integrations'),
             ('docs/sdk/1.0.0/README.md', 'docs/sdk/1.0.0'),
             ('anipresence_sdk/schemas', 'anipresence_sdk/schemas'),
           ('assets/chevron-dark.svg', 'assets'), ('assets/chevron-light.svg', 'assets')],
    hiddenimports=['PySide6.QtCharts'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Optional Qt array and urllib3 HTTP/2 integrations are unused. Keep
    # unrelated developer packages out of the installer across build hosts.
    excludes=['numpy', 'h2'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='AniPresence',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets\\logo.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='AniPresence',
)
