"""Poll Tesla's Robotaxi counter constants using two HTTP requests normally."""

import argparse
import csv
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError

PAGE = "https://www.tesla.com/robotaxi"
DEFAULT_DATA = Path("/srv/mobility/data/internal/robotaxi_stats/tesla_mileage")
FIELDS = ["observed_at", "status", "base_miles", "base_at", "miles_per_ms",
          "estimated_miles", "script_url", "sha256"]


class Scripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        src = dict(attrs).get("src", "")
        if tag == "script" and src:
            url = urljoin(PAGE, src)
            if urlsplit(url).netloc == "www.tesla.com" and "/assets/js/" in url:
                self.urls.append(url)


def parse_constants(script):
    def value(name, pattern):
        match = re.search(r"\bconst\s+" + name + r"\s*=\s*" + pattern, script)
        if not match:
            raise ValueError(f"Missing or changed counter constant: {name}")
        return match.group(1)

    base = int(value("robotaxiMilesStart", r"(\d+)\s*;"))
    stamp = value("robotaxiStartEpochTime", r"new Date\(['\"]([^'\"]+)['\"]\)\.getTime\(\)\s*;")
    rate = float(value("robotaxiMilesPerMillisecond", r"([0-9.eE+-]+)\s*;"))
    epoch = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if epoch.utcoffset() is None or not math.isfinite(rate) or rate <= 0:
        raise ValueError("Invalid counter timestamp or rate")
    return {"base_miles": base, "base_at": stamp, "miles_per_ms": rate}


def fetch(url, previous=None):
    headers = {"User-Agent": "robotaxi_stats/1.0 (public mileage research)"}
    if previous:
        for key, header in [("etag", "If-None-Match"), ("modified", "If-Modified-Since")]:
            if previous.get(key):
                headers[header] = previous[key]
    try:
        with urlopen(Request(url, headers=headers), timeout=10) as response:
            body = response.read(4_000_001)
            if len(body) > 4_000_000:
                raise ValueError("Response exceeds 4 MB limit")
            return body.decode("utf-8"), {
                "etag": response.headers.get("ETag"),
                "modified": response.headers.get("Last-Modified"),
            }
    except HTTPError as exc:
        if exc.code == 304 and previous:
            return None, previous
        raise


def collect(folder):
    folder.mkdir(parents=True, exist_ok=True)
    state_file = folder / "state.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    now = datetime.now(timezone.utc)
    row = dict.fromkeys(FIELDS, "")
    row["observed_at"] = now.isoformat(timespec="seconds")
    try:
        page, page_meta = fetch(PAGE, state.get("page"))
        urls = state.get("urls", [])
        if page is not None:
            parser = Scripts()
            parser.feed(page)
            urls = list(dict.fromkeys(parser.urls))
        if not urls:
            raise ValueError("No Tesla JavaScript URLs found")
        # Try the previous bundle first if still present, then footer delta=0.
        urls.sort(key=lambda u: (u != state.get("script_url"),
                                not ("scope=footer" in u and "delta=0" in u)))
        for url in urls[:8]:
            previous = state.get("script") if url == state.get("script_url") else None
            script, meta = fetch(url, previous)
            if script is None:
                constants, digest = state["constants"], state["sha256"]
            else:
                if "robotaxiMilesStart" not in script:
                    continue
                constants = parse_constants(script)
                digest = hashlib.sha256(script.encode()).hexdigest()
                archive = folder / "scripts" / f"{digest}.js"
                archive.parent.mkdir(exist_ok=True)
                if not archive.exists():
                    archive.write_text(script)
            epoch = datetime.fromisoformat(constants["base_at"].replace("Z", "+00:00"))
            estimated = math.floor(constants["base_miles"] +
                                   (now - epoch).total_seconds() * 1000 * constants["miles_per_ms"])
            row.update(status="ok", **constants, estimated_miles=estimated,
                       script_url=url, sha256=digest)
            new_state = {"page": page_meta, "urls": urls, "script_url": url,
                         "script": meta, "constants": constants, "sha256": digest}
            temporary = folder / "state.json.new"
            temporary.write_text(json.dumps(new_state, indent=2) + "\n")
            temporary.replace(state_file)
            break
        else:
            raise ValueError("Counter not found in the first eight bundles")
    except (OSError, ValueError, KeyError) as exc:
        row["status"] = f"error: {type(exc).__name__}: {exc}"
    observations = folder / "observations.csv"
    new = not observations.exists()
    with observations.open("a", newline="") as handle:
        writer = csv.DictWriter(handle, FIELDS, lineterminator="\n")
        if new:
            writer.writeheader()
        writer.writerow(row)
    print(row["observed_at"], row["status"], row["estimated_miles"])
    return row["status"] == "ok"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    args = parser.parse_args()
    raise SystemExit(0 if collect(args.data_dir) else 1)
