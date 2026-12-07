# Tesla Robotaxi mileage counter

`poll.py` records the baseline mileage, baseline UTC timestamp and fixed growth rate published in the JavaScript on <https://www.tesla.com/robotaxi>. The calculated mileage is an estimate, not measured mileage received from the fleet.

Run with the system Python, with no additional dependencies:

```sh
python mileage/tesla/poll.py
```

Persistent output defaults to `/srv/mobility/data/internal/robotaxi_stats/tesla_mileage/`, outside the clean job checkout. `observations.csv` records every attempt, including failures; `state.json` caches script discovery and HTTP validators; `scripts/<sha256>.js` preserves each distinct counter bundle. Failed attempts have no mileage value and exit nonzero so the homelab job can notify the owner. Successful polls retain the three constants even when unchanged, establishing the time window of changes. Data are public Tesla source and derived aggregate estimates; no vehicle or rider data are collected.

Normally a poll makes two requests: the page and its counter bundle. Conditional requests use ETag and Last-Modified when available. Bundle URLs are rediscovered from the page; at most eight candidates are checked if necessary. Requests have a ten-second timeout and a four-megabyte response limit, with no retries, browser, AI calls or Wayback fallback. A 403 is recorded as a failure, never as a fresh observation of archived constants.

Schedule: `*-*-* 00,06,12,18:17:00 Europe/Amsterdam` (four polls per local calendar day). The homelab platform is documented in `/etc/homelab/platform.md`; it fetches `main` for each run. A temporary user timer can test the schedule; the permanent job is configured by the owner through the homelab repository.

The temporary timer `robotaxi-tesla-mileage-test.timer` was started on 7 December 2026 and its service was tested. It uses this project checkout, has a 110-second runtime limit, and disappears on reboot. Permanent registration is requested in [homelab issue 28](https://github.com/EwoutH/homelab/issues/28). Stop the temporary timer and service when enabling the permanent job to avoid duplicate polls.

```nix
homelab.jobs.tesla-mileage = {
  description = "Poll Tesla Robotaxi mileage counter constants";
  domain = "mobility";
  repo = "https://github.com/EwoutH/robotaxi_stats";
  command = "python mileage/tesla/poll.py";
  startAt = "*-*-* 00,06,12,18:17:00 Europe/Amsterdam";
  timeout = "2min";
};
```

Verification: `python -m unittest discover -s mileage/tesla -p 'test_*.py'`. On 7 December 2026 direct page and script requests from the homelab returned HTTP 403; live data collection requires Tesla to permit requests from this server. Do not treat timer installation as proof of successful collection.
