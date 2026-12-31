"""Tells IFTTT when the house goes on battery and when the grid is back."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Any

import httpx

from .database import Database

EVENTS = {"battery": "base_on_battery", "grid": "base_on_grid"}
# Power often comes back and drops again. Say so once, when it has settled.
SETTLE = 120
RETRY_FIRST, RETRY_MOST = 60, 900


class SendError(Exception):
    """Why a message did not go out, in words fit for the page. Never holds the key."""


class BadKey(SendError):
    pass


def clean_key(text: str) -> str:
    """The key, from the key itself or from the address IFTTT shows it in."""
    key = text.strip().rstrip("/").rsplit("/", 1)[-1]
    # Newer keys have a dot in them, "v2." and then the rest. So does IFTTT's own address.
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]{7,255}", key) or key.lower().endswith("ifttt.com"):
        raise ValueError("That does not look like a Webhooks key. Copy it from IFTTT's Webhooks page.")
    return key


def _span(hours: float) -> str:
    minutes = round(hours * 60)
    if minutes >= 2880:
        return f"{round(minutes / 1440)} days"
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


class Notifier:
    """Compares what IFTTT was last told with how things are, so a restart in the
    middle of an outage neither repeats a message nor loses one."""

    NAME, STORE = "IFTTT", "ifttt"
    HEARS_FAILURES = False  # whether a failed reading is worth a look too

    def __init__(self, db: Database, live: Any, enabled: bool, key: str, transport: Any = None):
        self.db = db
        self.live = live  # a function giving the newest reading
        self.enabled = enabled
        self.key = key
        self.wake = asyncio.Event()
        self._client = httpx.AsyncClient(timeout=15, transport=transport)
        self._retry_at = 0.0
        self._failures = 0
        self.state = {"told": None, "up_since": None, "last": None, **db.get(self.STORE, {})}

    async def close(self) -> None:
        await self._client.aclose()

    def set(self, enabled: bool, key: str) -> None:
        if enabled and not self.enabled:
            # What happened while it was off is not news.
            self._save(told=None, up_since=None)
        if key != self.key:
            self._save(last=None)
        self.enabled, self.key = enabled, key
        self._retry_at, self._failures = 0.0, 0
        self.wake.set()

    def _save(self, **changes: Any) -> None:
        if any(self.state.get(k) != v for k, v in changes.items()):
            self.state.update(changes)
            self.db.put(self.STORE, self.state)

    def due(self, now: int) -> str | None:
        """What IFTTT should hear now, if anything."""
        grid = self.db.grid_state(now)
        if grid == "down":
            self._save(up_since=None)
            return None if self.state["told"] == "battery" else "battery"
        if grid != "up":
            return None
        if self.state["told"] != "battery":
            self._save(told="grid")
            return None
        if self.state["up_since"] is None:
            self._save(up_since=now)
        return "grid" if now - self.state["up_since"] >= SETTLE else None

    async def step(self, now: int | None = None) -> None:
        now = now or int(time.time())
        if not (self.enabled and self.key):
            return
        event = self.due(now)
        if not event:
            self._retry_at, self._failures = 0.0, 0
            return
        if now < self._retry_at:
            return
        try:
            await self.send(event, now)
        except SendError as exc:
            self._failures += 1
            wait = RETRY_MOST if isinstance(exc, BadKey) else RETRY_FIRST * 2 ** min(self._failures - 1, 8)
            self._retry_at = now + min(RETRY_MOST, wait)
            logging.warning("%s was not told %s: %s", self.NAME, event, exc)
            return
        self._retry_at, self._failures = 0.0, 0
        self._told(event)

    def _told(self, event: str) -> None:
        self._save(told=event)

    async def send(self, event: str, now: int, test: bool = False) -> None:
        """Send one message. The outcome is kept for the page to show."""
        error = await self._post(event, now, test)
        self._save(last={"ts": now, "event": event, "test": test, "error": error and str(error)})
        if error:
            raise error

    async def _post(self, event: str, now: int, test: bool) -> SendError | None:
        try:
            response = await self._client.post(
                f"https://maker.ifttt.com/trigger/{EVENTS[event]}/with/key/{self.key}",
                json=self.values(event, test),
            )
        # The text of these can contain the address, and so the key. Do not pass it on.
        except httpx.TimeoutException:
            return SendError("IFTTT did not answer in time")
        except httpx.HTTPError:
            return SendError("Could not reach IFTTT over the internet")
        if response.status_code == 401:
            return BadKey("IFTTT did not accept the key")
        if response.status_code == 429:
            return SendError("IFTTT says too many messages were sent. Try again later")
        if not response.is_success:
            return SendError(f"IFTTT answered with HTTP {response.status_code}")
        return None

    def values(self, event: str, test: bool = False) -> dict[str, str]:
        live = self.live() or {}
        charge = "" if live.get("soc") is None else f"{live['soc']:.0f}"
        left = "" if live.get("backup_h") is None else _span(live["backup_h"])
        words = "The house is back on grid power."
        if event == "battery":
            words = "The house is on battery power."
            if left:
                words += f" About {left} left at this rate."
        return {"value1": charge, "value2": left, "value3": f"Test: {words}" if test else words}
