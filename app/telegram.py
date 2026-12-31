"""Messages a phone through a Telegram bot when the house goes on battery, when the battery
runs low in an outage, when the grid is back, and when it can no longer tell."""

from __future__ import annotations

import time
from typing import Any, Callable

import httpx

from .database import Database
from .ifttt import BadKey, Notifier, SendError, _span

# shortcut: fixed levels of charge, make them a setting if someone wants others.
LOW = (30, 15)
# Without a clear reading for this long, an outage would go unnoticed.
BLIND_AFTER = 1800


class Telegram(Notifier):
    NAME, STORE, HEARS_FAILURES = "Telegram", "telegram", True

    def __init__(self, db: Database, live: Any, enabled: bool, token: str, chat: str, transport: Any = None,
                 sources: Callable[[], dict[str, Any]] = dict):
        super().__init__(db, live, enabled, token, transport)
        self.chat = chat
        self.sources = sources  # a function giving how each poll went
        self.started = int(time.time())

    def set(self, enabled: bool, token: str, chat: str) -> None:
        self.chat = chat
        if enabled and not self.enabled:
            self._save(blind=False)
        super().set(enabled, token)

    def _level(self) -> int | None:
        """The lowest warning level the battery has reached."""
        charge = (self.live() or {}).get("soc")
        return None if charge is None else min((level for level in LOW if charge <= level), default=None)

    def due(self, now: int) -> str | None:
        event = super().due(now)
        if event:
            return event
        if self.db.grid_state(now) == "down":
            level, warned = self._level(), self.state.get("low")
            if level is not None and (warned is None or level < warned):
                return "low"
        blind, told = self._blind(now), self.state.get("blind")
        if blind:
            return None if told else "blind"
        # A restart also ends "blind" for a while. Only a clear reading proves it is over.
        return "seeing" if told and self.db.grid_state(now) != "unknown" else None

    def _blind(self, now: int) -> str | None:
        """Why an outage would go unnoticed now, in words, if it would."""
        sources = self.sources()
        if any(s["signed_out"] for s in sources.values()):
            return "The Base sign-in has ended, so an outage would go unnoticed. Open the dashboard to sign in again."
        clear = self.db.one("SELECT MAX(ts) ts FROM readings WHERE state='onGrid' OR state LIKE 'offGrid%'")["ts"]
        # After being off, it first gets as long to catch up.
        gone = now - max(clear or 0, self.started)
        if gone < BLIND_AFTER:
            return None
        why = sources.get("live", {}).get("error") or "The battery is not reporting to Base"
        return f"No news from the battery for {_span(gone / 3600)}, so an outage would go unnoticed. {why}."

    def _told(self, event: str) -> None:
        if event == "low":
            self._save(low=self._level())
        elif event in ("blind", "seeing"):
            self._save(blind=event == "blind")
        else:
            self._save(told=event, low=None)

    async def _post(self, event: str, now: int, test: bool) -> SendError | None:
        try:
            response = await self._client.post(
                f"https://api.telegram.org/bot{self.key}/sendMessage",
                json={"chat_id": self.chat, "text": self.text(event, now, test)},
            )
        # The text of these can contain the address, and so the token. Do not pass it on.
        except httpx.TimeoutException:
            return SendError("Telegram did not answer in time")
        except httpx.HTTPError:
            return SendError("Could not reach Telegram over the internet")
        if response.status_code in (401, 404):
            return BadKey("Telegram did not accept the bot token")
        if response.status_code in (400, 403):
            return SendError("Telegram could not write to that chat. Check the chat ID, and send your bot a message first")
        if response.status_code == 429:
            return SendError("Telegram says too many messages were sent. Try again later")
        if not response.is_success:
            return SendError(f"Telegram answered with HTTP {response.status_code}")
        return None

    def text(self, event: str, now: int, test: bool = False) -> str:
        live = self.live() or {}
        charge = None if live.get("soc") is None else f"{live['soc']:.0f}%"
        left = "" if live.get("backup_h") is None else f" About {_span(live['backup_h'])} left at this rate."
        words = {
            "battery": "The house is on battery power." + (f" Charge {charge}." if charge else "") + left,
            "low": f"Battery is low: {charge}.{left}",
            "grid": "The house is back on grid power.",
            "blind": self._blind(now) or "",
            "seeing": "The dashboard can see the battery again.",
        }[event]
        return f"Test: {words}" if test else words
