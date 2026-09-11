# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Clinical Notes Library desktop app.

Build with:  pyinstaller ClinicalNotesDesktop.spec --log-level DEBUG

hookspath is deliberately EMPTY. pywebview ships its own PyInstaller hook at
webview/__pyinstaller/hook-webview.py, which collects webview/lib and webview/js.
PyInstaller gives a package's own hook priority 0, so supplying a custom hookspath
would SHADOW it and the bundle would crash at import with
"Cannot find Microsoft.Web.WebView2.Core.dll".
"""

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

block_cipher = None

# --- bundled read-only assets -------------------------------------------------
# Kept under an "assets/" prefix so paths.resource_root() == _MEIPASS/assets.
datas = [
    ('assets/app.html', 'assets'),
    ('assets/app.ico', 'assets'),
    ('assets/vendor', 'assets/vendor'),
]

# --- native / managed runtime pieces the .NET interop chain needs -------------
# pythonnet resolves Python.Runtime.dll relative to its package dir; clr_loader
# resolves ClrLoader.dll from clr_loader/ffi/dlls/amd64. Neither is found by
# static analysis, so collect them explicitly.
datas += collect_data_files('pythonnet')
datas += collect_data_files('clr_loader')
binaries = collect_dynamic_libs('clr_loader')
binaries += collect_dynamic_libs('pythonnet')

# --- modules imported dynamically or behind try/except ------------------------
hiddenimports = [
    'cnl_desktop',
    'cnl_desktop.paths',
    'cnl_desktop.library',
    'cnl_desktop.server',
    'cnl_desktop.posters',
    'cnl_desktop.html_transform',
    'cnl_desktop.view_modes',
    'cnl_desktop.save_js',
    'cnl_desktop.ai_notes',
    'cnl_desktop.render',
    'cnl_desktop.webview_patch',
    'cnl_desktop.orphans',
    'webview.platforms.edgechromium',
    'webview.platforms.winforms',
    'clr_loader',
    'clr_loader.ffi',
    'clr_loader.ffi.netfx',
    'clr_loader.ffi.hostfxr',
    'clr_loader.ffi.mono',
    'bottle',
    'proxy_tools',
]

a = Analysis(
    ['src/launcher.py'],
    pathex=['src'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],          # see module docstring - do not add hooks here
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# Windowed build: no console flash on launch. Diagnostics are not lost, because
# every module logs to data/app-profile/cnl-desktop.log instead of stdout.
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Clinical Notes Library',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/app.ico',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='Clinical Notes Library',
)
