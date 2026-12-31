from __future__ import annotations

import asyncio
import logging
import random
import time
from typing import Any

import httpx

from .auth import AuthenticationError, SignInEnded
from .chargers.base import ChargerError
from .config import Config
from .database import Database, IncidentTracker
from .ev import EVLog
from .ev_guard import Guard
from .ifttt import Notifier
from .models import OUTAGE_STATES
from .pace import Pace, retry_after

USAGE_EVERY = 900
DETAILS_EVERY = 6 * 3600
RETRY_FIRST = 60


class Collector:
    """Polls each source on its own clock, so a slow or failing one holds up nothing."""

    def __init__(self, provider: Any, db: Database, config: Config, charger: Any = None,
                 ev: EVLog | None = None, guard: Guard | None = None,
                 notifiers: tuple[Notifier, ...] = ()):
        self.provider = provider
        self.db = db
        self.config = config
        self.charger = charger
        self.ev = ev
        self.guard = guard
        self.notifiers = notifiers
        self.tracker = IncidentTracker(db, config.voltage_low, config.voltage_high)
        self.pace = Pace(config.poll_interval_seconds, config.background_poll_seconds)
        every = {
            "live": self.pace.background,
            "usage": USAGE_EVERY,
            "details": DETAILS_EVERY,
        }
        self.sources = {name: _source(seconds) for name, seconds in every.items()}
        if charger:
            self.sources["charger"] = _source(charger.every)
        self._tasks: list[asyncio.Task] = []
        self._car_tasks: list[asyncio.Task] = []

    def start(self) -> None:
        self.tracker.resume(int(time.time()))
        if hasattr(self.provider, "backlog") and not self.db.latest():
            with self.db.together():
                for reading in (backlog := self.provider.backlog()):
                    self.tracker.observe(reading)
                self.db.save_readings(backlog)
        self._tasks = [
            asyncio.create_task(self._run(name), name=name) for name in self.sources if name != "charger"
        ]
        for notifier in self.notifiers:
            self._tasks.append(asyncio.create_task(self._announce(notifier), name=notifier.STORE))
        self._start_car()

    def _start_car(self) -> None:
        if self.ev and hasattr(self.charger, "backlog") and not self.ev.latest():
            with self.db.together():
                for began, ended, kwh in self.charger.past():
                    self.ev.add_past(began, ended, kwh, estimated=False)
                for reading in self.charger.backlog():
                    self.ev.observe(reading)
        if self.charger:
            self._car_tasks.append(asyncio.create_task(self._run("charger"), name="charger"))
        if self.guard:
            self._car_tasks.append(asyncio.create_task(self._watch(), name="guard"))

    async def set_car(self, charger: Any, ev: EVLog | None, guard: Guard | None) -> None:
        """Change, add or remove the charger while running. The caller closes the old one."""
        await _cancel(self._car_tasks)
        if charger is not self.charger:
            self.sources.pop("charger", None)
            # Trouble with the old one is over, whatever it was.
            self.tracker.charger(int(time.time()), None)
        self.charger, self.ev, self.guard = charger, ev, guard
        if charger:
            self.sources.setdefault("charger", _source(charger.every))
        self._start_car()

    async def stop(self) -> None:
        await _cancel(self._car_tasks)
        await _cancel(self._tasks)

    async def _announce(self, notifier: Notifier) -> None:
        """Each on its own, so that a slow answer from one holds up nothing else."""
        while True:
            await notifier.wake.wait()
            notifier.wake.clear()
            try:
                await notifier.step()
            except Exception as exc:
                logging.error("Unexpected error telling %s: %s", notifier.NAME, type(exc).__name__)

    async def _watch(self) -> None:
        """Let the guard look at every new reading of the house or the car."""
        while True:
            await self.guard.wake.wait()
            self.guard.wake.clear()
            try:
                if await self.guard.step():
                    await asyncio.sleep(self.charger.settles)
                    await self.poll("charger")
            except Exception:
                logging.exception("Unexpected error in the battery guard")

    async def _run(self, name: str) -> None:
        while True:
            began = time.monotonic()
            wait = await self.poll(name)
            if name == "live" and not self.sources[name]["failures"]:
                await self._until_due(began)
            else:
                await asyncio.sleep(wait)

    async def _until_due(self, began: float) -> None:
        """Wait for the next reading, sooner if someone starts watching meanwhile."""
        # Slightly uneven, so that many dashboards do not fall into step.
        uneven = random.uniform(0.97, 1.03)
        while True:
            self.pace.changed.clear()
            left = began + self.pace.rate() * uneven - time.monotonic()
            if left <= 0:
                return
            try:
                await asyncio.wait_for(self.pace.changed.wait(), left)
            except TimeoutError:
                pass

    def every(self, name: str) -> int:
        return self.pace.rate() if name == "live" else self.sources[name]["every"]

    async def poll(self, name: str) -> float:
        """Read one source now. Returns how long to wait before the next time."""
        source = self.sources[name]
        async with source["lock"]:
            try:
                await getattr(self, f"_{name}")()
                if self.guard and name in ("live", "charger"):
                    self.guard.wake.set()
                if name == "live":
                    for notifier in self.notifiers:
                        notifier.wake.set()
                source["ok_at"], source["error"], source["failures"] = int(time.time()), None, 0
                source["signed_out"] = False
                return self.every(name)
            except Exception as exc:
                source["failures"] += 1
                source["signed_out"] = isinstance(exc, SignInEnded)
                source["error"] = describe(exc, (self.charger.cloud or "The charger") if name == "charger" else "Base")
                logging.warning("%s poll failed: %s", name, source["error"])
                if not isinstance(exc, (httpx.HTTPError, AuthenticationError, ChargerError)):
                    logging.exception("Unexpected error in %s poll", name)
                if name == "live":
                    self.tracker.poll_failed(int(time.time()))
                    for notifier in self.notifiers:
                        if notifier.HEARS_FAILURES:
                            notifier.wake.set()
                elif name == "charger":
                    self.tracker.charger_failed(int(time.time()))
                    if not self.charger.cloud:
                        return source["every"]
                return retry_after(exc, source["failures"], RETRY_FIRST)

    async def _charger(self) -> None:
        reading = await self.charger.fetch()
        if reading.starting:
            return
        self.ev.observe(reading)
        self.tracker.charger(reading.ts, reading.state if reading.fault else None)
        self.db.put("ev_now", {
            "ts": reading.ts,
            "fault": reading.fault,
            "max_amps": reading.max_amps,
            "paused": reading.paused,
            "override_amps": reading.override_amps,
            "limit_kwh": reading.limit_kwh,
            "info": reading.info,
        })

    async def _live(self) -> None:
        reading = await self.provider.fetch_live()
        self.db.save_readings([reading])
        self.tracker.observe(reading)
        if reading.state in OUTAGE_STATES:
            self.pace.outage()
        self.db.put("device", {"wifi": reading.wifi, "generator": reading.generator})

    async def _usage(self) -> None:
        self.db.save_usage(await self.provider.fetch_usage())
        self.db.prune(self.config.history_retention_days)
        if self.ev:
            self.ev.prune(int(time.time()) - self.config.history_retention_days * 86400)

    async def _details(self) -> None:
        details = await self.provider.fetch_details()
        self.db.save_days(details.days)
        # Merge, so a failed billing or Wi-Fi call keeps the last known values.
        self.db.put("info", {**self.db.get("info", {}), **details.info})


def _source(seconds: int) -> dict[str, Any]:
    return {"every": seconds, "ok_at": None, "error": None, "failures": 0, "signed_out": False,
            "lock": asyncio.Lock()}


async def _cancel(tasks: list[asyncio.Task]) -> None:
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    tasks.clear()


def describe(exc: Exception, who: str = "Base") -> str:
    """A message fit for the wall: says what is wrong, never leaks a URL or token."""
    if isinstance(exc, (AuthenticationError, ChargerError)):
        return str(exc)
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if who == "The charger" and code in (401, 403):
            return "The charger did not accept the password, or wants one. Set it on the System page, under Settings"
        return f"{who} answered with HTTP {code}"
    if isinstance(exc, httpx.TimeoutException):
        return f"{who} did not answer in time"
    if isinstance(exc, httpx.HTTPError):
        return "Could not reach the charger. Check its address, and that it has power" if who == "The charger" else (
            f"Could not reach {who} over the internet")
    return f"Unexpected problem ({type(exc).__name__}); see the log"
