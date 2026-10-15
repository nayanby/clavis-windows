"""Verify that the native WebView2 configuration permits hardware pinch zoom."""
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from cnl_desktop import webview_patch


class NativePinchTests(unittest.TestCase):
    def test_webview_ready_enables_native_pinch(self):
        webview = types.ModuleType('webview')
        webview.settings = {}
        platform = types.ModuleType('webview.platforms')
        edge = types.ModuleType('webview.platforms.edgechromium')
        class Chrome:
            def on_webview_ready(self, sender, args):
                pass
        edge.EdgeChrome = Chrome
        edge.WinForms = types.SimpleNamespace()
        platform.edgechromium = edge
        webview.platforms = platform
        modules = {'webview': webview, 'webview.platforms': platform,
                   'webview.platforms.edgechromium': edge}
        settings = types.SimpleNamespace(IsPinchZoomEnabled=False)
        sender = types.SimpleNamespace(CoreWebView2=types.SimpleNamespace(Settings=settings), Parent=None)
        with patch.dict(sys.modules, modules), patch.object(webview_patch, '_patched', False):
            webview_patch.apply_patches(Path('build/test-exports'))
            edge.EdgeChrome().on_webview_ready(sender, None)
        self.assertTrue(settings.IsPinchZoomEnabled)
        self.assertFalse(settings.IsZoomControlEnabled)

    def test_window_does_not_install_pywebview_touch_blocker(self):
        source = (Path(__file__).resolve().parents[1] / 'src/cnl_desktop/__main__.py').read_text()
        self.assertIn('zoomable=True,', source)
        self.assertNotIn('zoomable=False,', source)

    def test_reader_css_allows_native_pinch(self):
        css = (Path(__file__).resolve().parents[1] / 'assets/vendor/body-fonts.css').read_text()
        self.assertIn('touch-action:pan-x pan-y pinch-zoom;', css)


if __name__ == '__main__':
    unittest.main()
