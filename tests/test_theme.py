from pathlib import Path
import unittest

from streamlit.testing.v1 import AppTest


class ThemeSelectionTests(unittest.TestCase):
    def test_settings_switches_between_light_and_dark(self) -> None:
        app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py").run()
        self.assertFalse(app.exception)

        settings_button = next(
            button for button in app.button if button.key == "nav_settings"
        )
        settings_button.click().run()
        self.assertFalse(app.exception)
        light_option = next(
            button for button in app.button if button.key == "theme_light"
        )
        light_option.click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["theme_mode"], "Light")
        self.assertTrue(
            any("color-scheme: light;" in item.value for item in app.markdown)
        )

        dark_option = next(
            button for button in app.button if button.key == "theme_dark"
        )
        dark_option.click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["theme_mode"], "Dark")


if __name__ == "__main__":
    unittest.main()
