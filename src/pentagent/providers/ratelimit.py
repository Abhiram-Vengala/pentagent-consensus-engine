"""Sliding-window limiter for requests/minute and tokens/minute (free tiers are tight)."""
from __future__ import annotations

import asyncio
import time
from collections import deque


class RateLimiter:
    def __init__(self, rpm: int | None, tpm: int | None, window_s: float = 60.0):
        self.rpm, self.tpm, self.window = rpm, tpm, window_s
        self._events: deque[tuple[float, int]] = deque()
        self._lock = asyncio.Lock()

    def _prune(self, now: float) -> None:
        while self._events and now - self._events[0][0] >= self.window:
            self._events.popleft()

    async def acquire(self, tokens: int) -> None:
        if self.tpm is not None and tokens > self.tpm:
            raise ValueError(
                f"request needs ~{tokens} tokens but provider limit is {self.tpm}/min; "
                "use a shorter package or a profile with higher limits"
            )
        async with self._lock:
            while True:
                now = time.monotonic()
                self._prune(now)
                wait = 0.0
                if self.rpm is not None and len(self._events) >= self.rpm:
                    wait = max(wait, self.window - (now - self._events[0][0]))
                if self.tpm is not None:
                    used = sum(t for _, t in self._events)
                    if used + tokens > self.tpm and self._events:
                        # wait until enough tokens age out
                        run, need = used, used + tokens - self.tpm
                        for ts, t in self._events:
                            run -= t
                            need -= t
                            if need <= 0:
                                wait = max(wait, self.window - (now - ts))
                                break
                if wait <= 0:
                    self._events.append((now, tokens))
                    return
                await asyncio.sleep(wait + 0.01)
