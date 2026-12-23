"""Shared paths and a polite downloader (retries, waits when a site says it is busy)."""
import os, time, threading, urllib.error, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = Path(os.environ.get("TRACKER_CACHE", ROOT / "cache"))    # can be deleted, will be downloaded again
STATE = Path(os.environ.get("TRACKER_STATE", ROOT / "state"))    # grows over time, worth keeping
OUT = Path(os.environ.get("TRACKER_OUT", ROOT / "site" / "data"))
STATIC = ROOT / "static_data"
HF = "https://huggingface.co/datasets/"
BROWSER = "Mozilla/5.0"
for p in (CACHE, STATE, OUT):
    p.mkdir(parents=True, exist_ok=True)


class Pace:
    """At most `rate` calls per second across all threads."""
    def __init__(self, rate):
        self.gap, self.next, self.lock = 1 / rate, 0.0, threading.Lock()

    def wait(self):
        with self.lock:
            now = time.monotonic()
            at = max(now, self.next)
            self.next = at + self.gap
        time.sleep(max(0, at - now))


def get(url, headers=None, data=None, tries=6, pace=None, timeout=60):
    """Return the body, or None if the page does not exist."""
    for a in range(tries):
        if pace:
            pace.wait()
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": BROWSER, **(headers or {})})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code not in (429, 500, 502, 503, 504) or a == tries - 1:
                raise
            time.sleep(min(60, float(e.headers.get("Retry-After") or 3 * 2 ** a)))
        except OSError as e:
            if "Tunnel connection failed" in str(e) or a == tries - 1:
                raise
            time.sleep(2 * 2 ** a)


def fetch(url, path, fresh=True, **kw):
    """Download to a file. With fresh=False an existing copy is kept."""
    path = Path(path)
    if path.exists() and not fresh:
        return path
    body = get(url, **kw)
    if body is None:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(body)
    tmp.replace(path)
    return path
