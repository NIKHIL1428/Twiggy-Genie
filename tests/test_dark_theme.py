"""Check semantic dark-theme colours and accessibility contrast regressions."""
import re
import unittest
from pathlib import Path


def luminance(hex_color):
    rgb = [int(hex_color[i:i+2], 16) / 255 for i in (1, 3, 5)]
    rgb = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return sum(c * w for c, w in zip(rgb, (0.2126, 0.7152, 0.0722)))


class DarkThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        frontend = Path(__file__).resolve().parents[1] / "frontend"
        cls.css = (frontend / "design.css").read_text(encoding="utf-8")
        cls.js = (frontend / "app.js").read_text(encoding="utf-8")
        palette = re.search(r":root\[data-theme=dark\]\s*\{([^}]+)\}", cls.css).group(1)
        cls.colors = dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})(?![0-9a-fA-F])", palette))

    def contrast(self, foreground, background, minimum=4.5):
        a, b = sorted((luminance(self.colors[foreground]), luminance(self.colors[background])))
        ratio = (b + 0.05) / (a + 0.05)
        self.assertGreaterEqual(ratio, minimum, f"{foreground}/{background}: {ratio:.2f}")

    def test_readable_text_across_surfaces(self):
        for surface in ("cream", "rail", "paper", "soft"):
            for foreground in ("ink", "muted", "green"):
                with self.subTest(foreground=foreground, surface=surface):
                    self.contrast(foreground, surface)
        self.contrast("button-ink", "primary")
        self.contrast("button-ink", "green-dark")
        self.contrast("control-line", "paper", 3)

    def test_semantic_diet_and_status_colours(self):
        for kind in ("veg", "nonveg", "egg", "danger", "warning"):
            with self.subTest(kind=kind):
                self.contrast(kind + "-ink", kind + "-bg")
                self.contrast(kind + "-ink", "paper", 3)
        self.assertEqual(len({self.colors[k + "-ink"] for k in ("veg", "nonveg", "egg")}), 3)
        for selector in (".food-dot", ".food-dot.nonveg", ".food-dot.egg"):
            self.assertIn("[data-theme=dark] " + selector + "{", self.css)

    def test_diet_indicator_accessibility_shared_in_bag_and_suggestions(self):
        self.assertIn('indicator.setAttribute("aria-label",label)', self.js)
        self.assertIn('indicator.setAttribute("role","img")', self.js)
        self.assertIn("foodIndicator(line.dish.veg_type)", self.js)
        self.assertIn("foodIndicator(dish.veg_type)", self.js)
