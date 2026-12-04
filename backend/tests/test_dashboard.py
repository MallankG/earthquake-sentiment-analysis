import json
import shutil
import tempfile
import unittest
from pathlib import Path

try:
    from streamlit.testing.v1 import AppTest
except ImportError:  # dashboard packages are optional for the collector CI
    AppTest = None

APP = Path(__file__).resolve().parents[2] / "frontend" / "streamlit_app.py"


@unittest.skipIf(AppTest is None, "streamlit not installed")
class DashboardTests(unittest.TestCase):
    def test_dashboard_renders_with_felt_zip_and_model_sentiment(self):
        data = json.loads((APP.parent / "chart_data.json").read_text())
        data["sentiment_method"] = "Model: test"
        data["felt_zip"] = [{"zip": "90266", "cdi": 6, "responses": 41, "distance_km": 4,
                             "longitude": -118.4, "latitude": 33.88},
                            {"zip": "94501", "cdi": 2, "responses": 1, "distance_km": 0,
                             "longitude": None, "latitude": None}]
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(APP, tmp)
            (Path(tmp) / "chart_data.json").write_text(json.dumps(data))
            app = AppTest.from_file(str(Path(tmp) / APP.name), default_timeout=30).run()
        self.assertFalse(app.exception)
        self.assertIn("Felt reports by ZIP code", [h.value for h in app.subheader])


if __name__ == "__main__":
    unittest.main()
