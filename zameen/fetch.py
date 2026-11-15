"""HTTP client: fast, parallel, and self-throttling.

Why parallel at all? Each search page takes ~2-4 s for Zameen's server to
build. One request at a time, Faisalabad alone would take ~6 minutes and
Lahore well over an hour. A handful of requests in flight cuts that by 4-8x
while each individual connection still behaves like a patient visitor.

How it avoids getting blocked:
  1. Honest User-Agent. Zameen serves a JavaScript "Security check" page to
     clients that pretend to be a browser, and normal pages to clients that
     say what they are (see config.yaml).
  2. AIMD concurrency (AdaptiveLimiter): +1 parallel request after N clean
     responses, halve on any 429 / 5xx / timeout, plus a short global pause.
  3. A minimum gap between request starts, so even at max concurrency the
     request rate has a hard ceiling.
  4. Hard stop (BlockedError) after a few block responses in a row.
  5. Immediate stop (ChallengeError) on a bot-check challenge: since
     2026-11-15 zameen answers scripted clients with HTTP 401 and
     `www-authenticate: hb-interstitialCheckbox, hb-interstitialCaptcha`, a
     checkbox/CAPTCHA page meant for a human. Only a person can answer it, so
     retrying is pointless and rude, and getting around it is off limits.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from dataclasses import dataclass

import requests

from zameen.config import HttpSettings

log = logging.getLogger("zameen.fetch")

SECURITY_CHECK_MARKER = "<title>Security check"


class BlockedError(RuntimeError):
    """The site is refusing us. Stop instead of hammering it."""


class ChallengeError(BlockedError):
    """The site wants a human to pass a checkbox/CAPTCHA. Stop at once."""


def is_challenge(status: int, headers) -> bool:
    """True for a bot-check challenge: HTTP 401 asking for a checkbox, CAPTCHA
    or login (zameen's `www-authenticate: hb-interstitial...`). A plain 401
    with no such header is treated the same, since zameen has no login wall on
    public search pages."""
    if status != 401:
        return False
    auth = (headers.get("www-authenticate") or "").lower()
    return not auth or any(k in auth for k in ("captcha", "interstitial", "checkbox", "login"))


@dataclass
class Response:
    url: str
    status: int
    text: str
    elapsed: float


class AdaptiveLimiter:
    """Additive-increase / multiplicative-decrease cap on requests in flight."""

    def __init__(self, start: int, maximum: int, ramp_up_after: int, min_interval: float):
        self.limit = float(start)
        self.maximum = maximum
        self.ramp_up_after = ramp_up_after
        self.min_interval = min_interval
        self.in_flight = 0
        self._clean_streak = 0
        self._next_start = 0.0          # monotonic time the next request may start
        self._cooldown_until = 0.0
        self._cond = threading.Condition()

    def acquire(self) -> None:
        with self._cond:
            while self.in_flight >= int(self.limit):
                self._cond.wait()
            self.in_flight += 1
            now = time.monotonic()
            start_at = max(now, self._next_start, self._cooldown_until)
            self._next_start = start_at + self.min_interval
        delay = start_at - time.monotonic()
        if delay > 0:
            time.sleep(delay)

    def release(self, ok: bool, cooldown: float = 0.0) -> None:
        with self._cond:
            self.in_flight -= 1
            if ok:
                self._clean_streak += 1
                if self._clean_streak >= self.ramp_up_after and self.limit < self.maximum:
                    self.limit += 1
                    self._clean_streak = 0
                    log.debug("concurrency up -> %d", int(self.limit))
            else:
                self._clean_streak = 0
                new = max(1.0, self.limit / 2)
                if int(new) != int(self.limit):
                    log.info("site under strain: concurrency %d -> %d", int(self.limit), int(new))
                self.limit = new
                if cooldown:
                    self._cooldown_until = max(self._cooldown_until, time.monotonic() + cooldown)
            self._cond.notify_all()


class Client:
    """Thread-safe GET with retries, back-off and block detection."""

    def __init__(self, settings: HttpSettings):
        self.s = settings
        self.limiter = AdaptiveLimiter(settings.start_concurrency, settings.max_concurrency,
                                       settings.ramp_up_after, settings.min_interval_seconds)
        self._local = threading.local()
        self._lock = threading.Lock()
        self._consecutive_blocks = 0
        self.stats = {"requests": 0, "retries": 0, "blocks": 0, "bytes": 0}

    def _session(self) -> requests.Session:
        # requests.Session is not guaranteed thread-safe, so one per thread.
        sess = getattr(self._local, "session", None)
        if sess is None:
            sess = requests.Session()
            sess.headers.update({
                "User-Agent": self.s.user_agent,
                "Accept-Encoding": "gzip, deflate",   # pages are ~1.3 MB raw, ~10x smaller gzipped
                "Accept-Language": "en",
            })
            self._local.session = sess
        return sess

    def _record_block(self, url: str, why: str) -> None:
        with self._lock:
            self._consecutive_blocks += 1
            self.stats["blocks"] += 1
            n = self._consecutive_blocks
        log.warning("blocked (%s) on %s [%d in a row]", why, url, n)
        if n >= self.s.max_consecutive_blocks:
            raise BlockedError(f"{n} block responses in a row (last: {why}); stopping the run")

    def get(self, url: str) -> Response:
        """Return the response for a 200 or 404. Raise on persistent failure or block."""
        last_err = "unknown"
        for attempt in range(self.s.max_retries + 1):
            self.limiter.acquire()
            ok = False
            cooldown = 0.0
            t0 = time.monotonic()
            try:
                r = self._session().get(url, timeout=self.s.timeout_seconds, allow_redirects=True)
                elapsed = time.monotonic() - t0
                with self._lock:
                    self.stats["requests"] += 1
                    self.stats["bytes"] += len(r.content)   # decompressed size; on the wire it is ~6x less (gzip)
                text = r.text
                if is_challenge(r.status_code, r.headers):
                    with self._lock:
                        self.stats["blocks"] += 1
                    raise ChallengeError(
                        f"HTTP 401 bot-check challenge ({r.headers.get('www-authenticate', 'no details')}) on {url}")
                if r.status_code == 403 or SECURITY_CHECK_MARKER in text[:3000]:
                    cooldown = 30.0
                    self._record_block(url, f"HTTP {r.status_code} / security check")
                    last_err = "blocked"
                elif r.status_code in (200, 404):
                    ok = True
                    with self._lock:
                        self._consecutive_blocks = 0
                    return Response(url=r.url, status=r.status_code, text=text, elapsed=elapsed)
                elif r.status_code == 429:
                    retry_after = r.headers.get("Retry-After", "")
                    cooldown = float(retry_after) if retry_after.isdigit() else 20.0
                    last_err = "HTTP 429"
                else:
                    cooldown = 5.0
                    last_err = f"HTTP {r.status_code}"
            except requests.RequestException as e:
                cooldown = 5.0
                last_err = type(e).__name__
            finally:
                self.limiter.release(ok, cooldown)
            if attempt == self.s.max_retries:
                break
            with self._lock:
                self.stats["retries"] += 1
            wait = min(60.0, (2 ** attempt) * 2) + random.uniform(0, 1.5)
            log.info("retry %d/%d for %s after %s (sleep %.1fs)", attempt + 1, self.s.max_retries,
                     url, last_err, wait)
            time.sleep(wait)
        raise RuntimeError(f"giving up on {url}: {last_err}")
