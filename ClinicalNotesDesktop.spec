# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Clinical Notes Library desktop app.

Build with:  pyinstaller ClinicalNotesDesktop.spec --log-level DEBUG

hookspath is deliberately EMPTY. pywebview ships its own PyInstaller hook at
webview/__pyinstaller/hook-webview.py, which collects webview/lib and webview/js.
PyInstaller gives a package's own hook priority 0, so supplying a custom hookspath
would SHADOW it and the bundle would crash at import with
"Cannot find Microsoft.Web.WebView2.Core.dll".
"""

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs

block_cipher = None

# --- bundled read-only assets -------------------------------------------------
# Kept under an "assets/" prefix so paths.resource_root() == _MEIPASS/assets.
datas = [
    ('assets/app.html', 'assets'),
    ('assets/app.ico', 'assets'),
    ('assets/vendor', 'assets/vendor'),
    ('assets/icons', 'assets/icons'),
    ('assets/ini_ss_neurology_quizzes.json', 'assets'),
]

# --- the offline voice --------------------------------------------------------
# sherpa-onnx loads onnxruntime and its own C API through DLLs sitting beside the
# extension, which static analysis does not follow. collect_all takes the whole
# package, DLLs included. The voice model itself is not bundled: it is fetched
# once on first Listen and checked against its published SHA-256 (see speech.py).
sherpa_datas, sherpa_binaries, sherpa_hidden = collect_all('sherpa_onnx')
datas += sherpa_datas
binaries = list(sherpa_binaries)
hiddenimports = list(sherpa_hidden)

# --- native / managed runtime pieces the .NET interop chain needs -------------
# pythonnet resolves Python.Runtime.dll relative to its package dir; clr_loader
# resolves ClrLoader.dll from clr_loader/ffi/dlls/amd64. Neither is found by
# static analysis, so collect them explicitly.
datas += collect_data_files('pythonnet')
datas += collect_data_files('clr_loader')
binaries += collect_dynamic_libs('clr_loader')
binaries += collect_dynamic_libs('pythonnet')

# PyMuPDF draws the PDF pages. Its MuPDF binding is a compiled extension beside the
# package rather than an import anything reaches by name, so collect it explicitly:
# static analysis follows `import pymupdf` to the package and stops there.
binaries += collect_dynamic_libs('pymupdf')

# --- modules imported dynamically or behind try/except ------------------------
hiddenimports += [
    'cnl_desktop',
    'cnl_desktop.paths',
    'cnl_desktop.library',
    'cnl_desktop.server',
    'cnl_desktop.posters',
    'cnl_desktop.ink',
    'cnl_desktop.listen',
    'cnl_desktop.speech',
    'cnl_desktop.paper',
    'cnl_desktop.pdf_engine',
    'cnl_desktop.html_transform',
    'cnl_desktop.view_modes',
    'cnl_desktop.save_js',
    'cnl_desktop.ai_notes',
    'cnl_desktop.render',
    'cnl_desktop.webview_patch',
    'cnl_desktop.orphans',
    'cnl_desktop.study_packs',
    'webview.platforms.edgechromium',
    'webview.platforms.winforms',
    'clr_loader',
    'clr_loader.ffi',
    'clr_loader.ffi.netfx',
    'clr_loader.ffi.hostfxr',
    'clr_loader.ffi.mono',
    'bottle',
    'proxy_tools',
    'pymupdf',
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
    # pywebview's optional SSL path does `from cryptography import x509` inside a
    # function (webview/__init__.py:434), so static analysis drags in a 9.9 MB Rust
    # extension the moment cryptography happens to be importable. This app serves
    # plain HTTP on loopback and never passes ssl= to webview.start, and pywebview
    # already guards that import, so exclude it rather than ship dead weight.
    excludes=['cryptography'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# Windowed build: no console flash on launch. Diagnostics are not lost, because
# every module logs to data/cnl-desktop.log instead of stdout.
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
