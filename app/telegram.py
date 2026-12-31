"""Messages a phone through a Telegram bot when the house goes on battery, when the battery
runs low in an outage, and when the grid is back."""

from __future__ import annotations

from typing import Any

import httpx

from .database import Database
from .ifttt import BadKey, Notifier, SendError, _span

# shortcut: fixed levels of charge, make them a setting if someone wants others.
LOW = (30, 15)


class Telegram(Notifier):
    NAME, STORE = "Telegram", "telegram"

    def __init__(self, db: Database, live: Any, enabled: bool, token: str, chat: str, transport: Any = None):
        super().__init__(db, live, enabled, token, transport)
        self.chat = chat

    def set(self, enabled: bool, token: str, chat: str) -> None:
        self.chat = chat
        super().set(enabled, token)

    def _level(self) -> int | None:
        """The lowest warning level the battery has reached."""
        charge = (self.live() or {}).get("soc")
        return None if charge is None else min((level for level in LOW if charge <= level), default=None)

    def due(self, now: int) -> str | None:
        event = super().due(now)
        if event or self.db.grid_state(now) != "down":
            return event
        level, warned = self._level(), self.state.get("low")
        return "low" if level is not None and (warned is None or level < warned) else None

    def _told(self, event: str) -> None:
        if event == "low":
            self._save(low=self._level())
        else:
            self._save(told=event, low=None)

    async def _post(self, event: str, test: bool) -> SendError | None:
        try:
            response = await self._client.post(
                f"https://api.telegram.org/bot{self.key}/sendMessage",
                json={"chat_id": self.chat, "text": self.text(event, test)},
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

    def text(self, event: str, test: bool = False) -> str:
        live = self.live() or {}
        charge = None if live.get("soc") is None else f"{live['soc']:.0f}%"
        left = "" if live.get("backup_h") is None else f" About {_span(live['backup_h'])} left at this rate."
        words = {
            "battery": "The house is on battery power." + (f" Charge {charge}." if charge else "") + left,
            "low": f"Battery is low: {charge}.{left}",
            "grid": "The house is back on grid power.",
        }[event]
        return f"Test: {words}" if test else words
