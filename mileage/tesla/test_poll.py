import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import poll

SCRIPT = """
const robotaxiMilesStart = 10159095;
const robotaxiStartEpochTime = new Date('2026-12-02T19:00:00Z').getTime();
const robotaxiMilesPerMillisecond = 0.0026866;
"""
URL = "https://www.tesla.com/assets/js/counter.js?scope=footer&delta=0"
HTML = f'<script src="{URL}"></script>'


class PollTests(unittest.TestCase):
    def test_change_and_unchanged_response(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            folder = Path(tmp)
            with patch.object(poll, "fetch", side_effect=[(HTML, {}), (SCRIPT, {"etag": "a"})]):
                self.assertTrue(poll.collect(folder))
            with patch.object(poll, "fetch", side_effect=[(None, {}), (None, {"etag": "a"})]):
                self.assertTrue(poll.collect(folder))
            changed = SCRIPT.replace("0.0026866", "0.003")
            with patch.object(poll, "fetch", side_effect=[(None, {}), (changed, {"etag": "b"})]):
                self.assertTrue(poll.collect(folder))
            rows = list(csv.DictReader((folder / "observations.csv").read_text().splitlines()))
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[0]["sha256"], rows[1]["sha256"])
            self.assertNotEqual(rows[1]["sha256"], rows[2]["sha256"])
            self.assertEqual(len(list((folder / "scripts").glob("*.js"))), 2)

    def test_failure_does_not_invent_observation_or_replace_state(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            folder = Path(tmp)
            state = {"old": "state"}
            (folder / "state.json").write_text(json.dumps(state))
            with patch.object(poll, "fetch", side_effect=HTTPError(poll.PAGE, 403, "Forbidden", {}, None)):
                self.assertFalse(poll.collect(folder))
            row = next(csv.DictReader((folder / "observations.csv").read_text().splitlines()))
            self.assertIn("403", row["status"])
            self.assertEqual(row["estimated_miles"], "")
            self.assertEqual(json.loads((folder / "state.json").read_text()), state)

    def test_changed_format_fails(self):
        with self.assertRaises(ValueError):
            poll.parse_constants(SCRIPT.replace("robotaxiMilesPerMillisecond", "newName"))

    def test_conditional_headers_and_304(self):
        previous = {"etag": '"abc"', "modified": "Mon, 07 Dec 2026 10:00:00 GMT"}
        with patch.object(poll, "urlopen", side_effect=HTTPError(URL, 304, "Not Modified", {}, None)) as get:
            self.assertEqual(poll.fetch(URL, previous), (None, previous))
        headers = dict(get.call_args.args[0].header_items())
        self.assertEqual(headers["If-none-match"], previous["etag"])
        self.assertEqual(headers["If-modified-since"], previous["modified"])


if __name__ == "__main__":
    unittest.main()
