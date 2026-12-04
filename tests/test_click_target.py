"""
Testy click_target() z atrapami: model MAI-UI, zrzut ekranu i mysz są
podmienione, więc nic nie jest naprawdę klikane.
"""
import base64
import io
import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock

from PIL import Image

from tests.haly_test_support import load_haly

SCREEN = (1920, 1080)


def load_click_target(stage1_bbox, stage2_bbox, debug_dir):
    responses = iter([
        {"message": {"content": json.dumps({"bbox_2d": stage1_bbox, "label": "t"})}},
        {"message": {"content": json.dumps({"bbox_2d": stage2_bbox, "label": "t"})}},
    ])
    fake_ollama = MagicMock()
    fake_ollama.chat.side_effect = lambda **kwargs: next(responses)
    fake_grab = MagicMock()
    fake_grab.grab.side_effect = lambda: Image.new("RGB", SCREEN)
    fake_gui = MagicMock()
    ns = load_haly({"click_target"}, constant_names=set(), extra_namespace={
        "ollama": fake_ollama, "ImageGrab": fake_grab, "pyautogui": fake_gui,
        "io": io, "base64": base64, "os": os, "DEBUG_DIR": debug_dir,
        "hide_own_console": lambda screenshot: screenshot,
    })
    return ns["click_target"], fake_gui


MASK = load_haly({"mask_screen_region"}, constant_names=set())["mask_screen_region"]


class MaskScreenRegionTests(unittest.TestCase):
    def setUp(self):
        self.image = Image.new("RGB", (100, 80), "white")

    def test_region_is_blacked_out(self):
        masked = MASK(self.image, (10, 10, 30, 30), [])
        self.assertEqual(masked.getpixel((10, 10)), (0, 0, 0))
        self.assertEqual(masked.getpixel((29, 29)), (0, 0, 0))
        self.assertEqual(masked.getpixel((30, 30)), (255, 255, 255))
        self.assertEqual(masked.getpixel((9, 9)), (255, 255, 255))

    def test_windows_above_console_stay_visible(self):
        # Notatnik przykrywa prawą część konsoli - jego piksele zostają.
        masked = MASK(self.image, (0, 0, 60, 60), [(40, 0, 100, 80)])
        self.assertEqual(masked.getpixel((20, 20)), (0, 0, 0))
        self.assertEqual(masked.getpixel((50, 20)), (255, 255, 255))

    def test_original_is_not_modified(self):
        MASK(self.image, (0, 0, 50, 50), [])
        self.assertEqual(self.image.getpixel((10, 10)), (255, 255, 255))

    def test_region_outside_screen_is_clipped_or_ignored(self):
        masked = MASK(self.image, (-50, -50, 5, 5), [])
        self.assertEqual(masked.getpixel((0, 0)), (0, 0, 0))
        self.assertEqual(masked.getpixel((5, 5)), (255, 255, 255))
        untouched = MASK(self.image, (200, 200, 300, 300), [])
        self.assertEqual(list(untouched.getdata()), list(self.image.getdata()))

    def test_click_target_uses_masked_screenshot(self):
        # Atrapa maskowania zostaje wywołana i jej wynik trafia do modelu.
        seen = []
        responses = iter([
            {"message": {"content": json.dumps({"bbox_2d": [495, 495, 505, 505]})}},
            {"message": {"content": json.dumps({"bbox_2d": [400, 400, 600, 600]})}},
        ])
        fake_ollama = MagicMock()
        fake_ollama.chat.side_effect = lambda **kwargs: next(responses)
        fake_grab = MagicMock()
        fake_grab.grab.side_effect = lambda: Image.new("RGB", SCREEN)

        def fake_hide(screenshot):
            seen.append(screenshot)
            return screenshot

        with tempfile.TemporaryDirectory() as tmp:
            ns = load_haly({"click_target"}, constant_names=set(), extra_namespace={
                "ollama": fake_ollama, "ImageGrab": fake_grab, "pyautogui": MagicMock(),
                "io": io, "base64": base64, "os": os, "DEBUG_DIR": tmp,
                "hide_own_console": fake_hide,
            })
            ns["click_target"]("przycisk")
        self.assertEqual(len(seen), 1)


class ClickTargetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_stage1_uses_0_999_scale(self):
        # Etap 1: element na środku ekranu w skali 0..999.
        # Etap 2: środek wycinka. Kliknięcie musi trafić w środek ekranu.
        click_target, gui = load_click_target([495, 495, 505, 505], [400, 400, 600, 600],
                                              self.tmp.name)
        result = click_target("przycisk")
        self.assertTrue(result.startswith("Kliknąłem cel"), result)
        x, y = gui.click.call_args.args
        self.assertTrue(940 <= x <= 980, x)
        self.assertTrue(525 <= y <= 555, y)

    def test_regression_notepad_menu_far_from_top_left(self):
        # Prawdziwy wynik etapu 1 dla "menu Edytuj" z testu 4.12.2026.
        # Jako piksele dawał ROI w złym oknie; w skali 0..999 to ok. (480, 214).
        click_target, gui = load_click_target([230, 190, 268, 207], [300, 400, 700, 600],
                                              self.tmp.name)
        click_target("menu Edytuj")
        x, y = gui.click.call_args.args
        self.assertTrue(440 <= x <= 520, x)
        self.assertTrue(200 <= y <= 230, y)

    def test_stage1_outside_0_999_is_rejected_without_click(self):
        click_target, gui = load_click_target([10, 10, 1200, 50], [0, 0, 10, 10],
                                              self.tmp.name)
        result = click_target("przycisk")
        self.assertTrue(result.startswith("Nie klikam"), result)
        gui.click.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
