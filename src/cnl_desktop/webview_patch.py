"""Native-window fixes that the stock pywebview behaviour gets wrong for this app.

Two things need patching, and both must happen BEFORE the window is created:
pywebview binds its WebView2 event handlers in EdgeChrome.__init__, so a delegate
created against the original method will not see a later class-level patch.

1. Downloads. The app has four export buttons (library backup ZIP, standalone
   HTML, formatted-folder ZIP, single formatted DOCX) that all trigger
   WebView2's DownloadStarting event. Stock pywebview opens a Save dialog rooted
   at the Windows Downloads folder; for a portable app those files belong in
   data/exports so they travel with the notes.

2. Accelerator keys. edgechromium ties AreBrowserAcceleratorKeysEnabled and
   AreDefaultContextMenusEnabled to debug mode. Shipping debug=False therefore
   silently disables Ctrl+F in a dense reading app and Ctrl+P, which the app uses
   to print AI posters. Re-enable both while leaving DevTools off.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger("cnl_desktop.webview")

_patched = False


def apply_patches(exports_dir: Path) -> None:
    global _patched
    if _patched:
        return

    import webview
    from webview.platforms import edgechromium

    # Without this the handler sets args.Cancel and every export silently fails.
    webview.settings["ALLOW_DOWNLOADS"] = True

    WinForms = edgechromium.WinForms
    exports = str(Path(exports_dir))

    def on_download_starting(self, sender, args):
        if not webview.settings["ALLOW_DOWNLOADS"]:
            args.Cancel = True
            return

        try:
            os.makedirs(exports, exist_ok=True)
        except OSError:
            log.exception("could not create exports dir %s", exports)

        suggested = os.path.basename(str(args.ResultFilePath or "")) or "export"

        dialog = WinForms.SaveFileDialog()
        dialog.InitialDirectory = exports
        dialog.RestoreDirectory = True
        dialog.FileName = suggested
        try:
            all_files = self.pywebview_window.localization["windows.fileFilter.allFiles"]
        except Exception:
            all_files = "All files"
        dialog.Filter = f"{all_files} (*.*)|*.*"

        result = dialog.ShowDialog(self.form)
        if result == WinForms.DialogResult.OK:
            args.ResultFilePath = dialog.FileName
            log.info("export saved to %s", dialog.FileName)
        else:
            args.Cancel = True

    original_ready = edgechromium.EdgeChrome.on_webview_ready

    def on_webview_ready(self, sender, args):
        original_ready(self, sender, args)
        core = getattr(sender, "CoreWebView2", None)
        if core is None:
            log.warning("WebView2 core unavailable; accelerator keys left at defaults")
            return
        try:
            settings = core.Settings
            settings.AreBrowserAcceleratorKeysEnabled = True
            settings.AreDefaultContextMenusEnabled = True
            # Ctrl+wheel / Ctrl+/- must not scale the chrome. Page zoom is
            # handled in the app so only the note or PDF grows.
            settings.IsZoomControlEnabled = False
            try:
                # Native touchpad gestures can bypass DOM wheel/touch handlers.
                # Keep native page-scale pinch available as a hardware fallback.
                settings.IsPinchZoomEnabled = True
                log.info("native WebView2 pinch zoom enabled")
            except Exception:
                log.warning("native pinch setting unavailable; using page gesture handlers", exc_info=True)
        except Exception:
            log.exception("could not re-enable accelerator keys")

        try:
            # First run on a fresh profile can finish WebView2 init with the
            # control docked at stale off-screen bounds: a blank window whose
            # page is actually loaded. Re-docking forces a correct layout.
            form = sender.Parent
            if form is not None:
                dock = WinForms.DockStyle
                sender.Dock = getattr(dock, "None")
                sender.Bounds = form.ClientRectangle
                sender.Dock = getattr(dock, "Fill")
                form.PerformLayout()
        except Exception:
            log.exception("could not re-dock the webview control")

    edgechromium.EdgeChrome.on_download_starting = on_download_starting
    edgechromium.EdgeChrome.on_webview_ready = on_webview_ready
    _patched = True
    log.info("webview patches applied; exports -> %s", exports)
