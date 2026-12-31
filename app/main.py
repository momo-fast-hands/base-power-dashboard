from __future__ import annotations

import asyncio
import csv
import io
import time
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Literal

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .auth import AuthenticationError
from .chargers import MockCharger, can_control, make_charger
from .chargers.base import ChargerError, ControlError
from .collector import Collector, describe
from .config import Config
from .config_writer import write_values
from .database import Database
from .ev import EVLog
from .ev_guard import Guard, may_have_worked
from .ifttt import Notifier, SendError
from .pace import FASTEST, SLOWEST
from .providers import BasePowerProvider, MockProvider
from .reports import FIELDS, RANGES, Reports
from .settings import (
    CAR, IFTTT, TELEGRAM, CarSettings, IftttSettings, SettingsError, TelegramSettings, car_changes,
    ifttt_changes, public, telegram_changes,
)
from .sign_in import SignIn, SignInError
from .telegram import Telegram

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"

EXPORTS = {
    "daily": ("day", "total_kwh", "solar_kwh", "export_kwh", "total_cost", "ev_kwh", "ev_cost"),
    "hourly": ("time", "total_kwh", "solar_kwh", "export_kwh", "total_cost", "ev_kwh", "ev_cost"),
    "ev": ("plugged_in", "unplugged", "kwh", "cost", "charging_minutes", "peak_kw", "source"),
    "readings": ("time", "state", "home_kw", "grid_kw", "battery_kw", "solar_kw", "voltage_v",
                 "v_min", "v_max", "soc", "backup_h", "essential_h"),
    "switches": ("time", "switched_to", "minutes_on_battery", "battery_kwh_used", "charge_percent"),
    "incidents": ("type", "started", "ended", "minutes", "worst_value"),
}

# Seconds before a public demo undoes what a visitor did to the pretend car.
FORGET_AFTER = 300


class Order(BaseModel):
    action: Literal["pause", "resume", "current", "limit", "clear_limit"]
    value: float | None = None


class Switch(BaseModel):
    on: bool


class Test(BaseModel):
    event: Literal["battery", "grid"]


class Email(BaseModel):
    email: str = Field(max_length=300)


class Code(BaseModel):
    id: str = Field(max_length=100)
    code: str = Field(max_length=100)
    home: int | None = None


class Rates(BaseModel):
    active: int = Field(ge=FASTEST, le=SLOWEST)
    background: int = Field(ge=FASTEST, le=SLOWEST)


def make_app(config: Config, start_over: Callable[[], None] = lambda: None) -> FastAPI:
    if config.provider == "base" and not (config.base_client_token and config.base_session_id):
        print("Not signed in to Base, so this is demo data. Open the dashboard to sign in", flush=True)
        config = replace(config, provider="mock")
    charger: Any = None
    started = round(time.time(), 3)
    signed_in = False
    sign_in, sign_in_lock = SignIn(lambda: config), asyncio.Lock()
    db_path = ROOT / config.database_path
    if config.provider == "mock":
        # Demo data never shares a file with real history.
        db_path = db_path.with_name("demo.db")
        if config.public_demo:
            # The made-up day ends now, so start with a new one each time.
            for name in (db_path, db_path.with_name("demo.db-journal")):
                name.unlink(missing_ok=True)
        charger = MockCharger(FORGET_AFTER if config.public_demo else None) if config.ev_enabled else None
        provider: Any = MockProvider(charger)
    elif config.provider == "base":
        def keep_token(token: str) -> None:
            # Once someone has signed in anew, the old login must not be written over that one.
            if not signed_in:
                write_values(config.path, {("base", "client_token"): token})

        provider = BasePowerProvider(
            config.base_api_url,
            config.base_address_id,
            config.base_client_token,
            config.base_session_id,
            keep_token,
        )
    else:
        raise ValueError(f"Unknown collector provider: {config.provider}")

    db = Database(db_path)
    if config.ev_enabled and charger is None:
        charger = make_charger(config)
    # These five are replaced, never changed in place, when the settings change. A
    # request that is under way keeps the ones it started with.
    ev = EVLog(db) if charger else None
    reports = Reports(db, config, ev)
    guard = Guard(db, ev, charger, config.ev_pause_on_battery) if ev and can_control(config) else None
    notifier = Notifier(db, lambda: reports.live(), config.ifttt_enabled, config.ifttt_key)
    telegram = Telegram(db, lambda: reports.live(), config.telegram_enabled, config.telegram_token,
                        config.telegram_chat_id, sources=lambda: collector.sources)
    collector = Collector(provider, db, config, charger, ev, guard, (notifier, telegram))
    car_lock = asyncio.Lock()
    rates_fixed = bool({"POLL_INTERVAL_SECONDS", "BACKGROUND_POLL_SECONDS"} & set(config.from_environment))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        collector.start()
        try:
            yield
        finally:
            await collector.stop()
            await provider.close()
            await notifier.close()
            await telegram.close()
            if charger:
                await charger.close()
            db.close()

    app = FastAPI(title="Base Power dashboard", version=__version__, docs_url=None,
                  redoc_url=None, openapi_url=None, lifespan=lifespan)

    def health_info() -> dict[str, Any]:
        live = collector.sources["live"]
        return {
            "ok": live["error"] is None and live["ok_at"] is not None,
            "provider": config.provider,
            "version": __version__,
            "started": started,
            "sources": {
                name: {"ok_at": s["ok_at"], "error": s["error"], "every": collector.every(name)}
                for name, s in collector.sources.items()
            },
        }

    @app.middleware("http")
    async def always_revalidate(request, call_next):
        # Otherwise a wall tablet can keep running last month's page.
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-cache")
        return response

    if config.public_demo:
        @app.middleware("http")
        async def nothing_is_saved(request, call_next):
            # Strangers share this copy. All they may change is the pretend car.
            if request.method not in ("GET", "HEAD") and request.url.path != "/api/ev/control":
                return JSONResponse({"detail": "This is a public demo, so nothing is saved"}, 403)
            return await call_next(request)

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return health_info()

    async def watching(request: Request) -> None:
        collector.pace.saw(
            request.headers.get("X-Viewer", "")[:40],
            slow=request.cookies.get("base_power_slow_mode") == "1",
        )

    @app.get("/api/summary", dependencies=[Depends(watching)])
    def summary() -> dict[str, Any]:
        data = reports.summary(health_info())
        pace = collector.pace
        data["sign_in"] = sign_in_wanted()
        data["polling"] = {
            "rate": pace.rate(), "reason": pace.reason(),
            "active": pace.active, "background": pace.background,
            "fastest": FASTEST, "slowest": SLOWEST, "fixed": rates_fixed,
        }
        if data["ev"]:
            data["ev"]["pause_on_battery"] = bool(guard and guard.enabled)
            data["ev"]["paused_for_battery"] = bool(guard and guard.held and data["ev"]["paused"])
        return data

    @app.get("/api/series/{name}")
    def series(name: str) -> dict[str, Any]:
        if name not in RANGES:
            raise HTTPException(404, "Unknown range")
        return reports.series(name)

    @app.get("/api/battery")
    def battery() -> dict[str, Any]:
        return {"days": reports.battery_days()}

    @app.get("/api/energy")
    def energy() -> dict[str, Any]:
        return reports.energy()

    @app.get("/api/ev")
    def ev_page() -> dict[str, Any]:
        _need_ev()
        return reports.ev_page()

    @app.get("/api/ev/series")
    def ev_series(start: int, end: int) -> dict[str, Any]:
        _need_ev()
        if not 0 < end - start <= 400 * 86400:
            raise HTTPException(400, "Bad time range")
        return reports.ev_series(start, end)

    @app.post("/api/ev/control")
    async def ev_control(order: Order, x_dashboard: str | None = Header(None)) -> dict[str, Any]:
        async with car_lock:
            _may_control(x_dashboard)
            try:
                await charger.control(order.action, order.value)
            except ControlError as exc:
                raise HTTPException(422, str(exc)) from exc
            except (httpx.HTTPError, ChargerError) as exc:
                if may_have_worked(exc):
                    guard.person_chose(order.action)
                raise HTTPException(502, describe(exc, charger.cloud or "The charger")) from None
            guard.person_chose(order.action)
            ev.event(int(time.time()), f"control_{order.action}",
                     None if order.value is None else f"{order.value:g}")
            await asyncio.sleep(charger.settles)
            await collector.poll("charger")
            if config.provider == "mock":
                await collector.poll("live")
            return {"ev": reports.ev_now(int(time.time()))}

    @app.post("/api/ev/pause-on-battery")
    async def pause_on_battery(switch: Switch, x_dashboard: str | None = Header(None)) -> dict[str, Any]:
        nonlocal config
        async with car_lock:
            _may_control(x_dashboard)
            _save({("charger", "pause_on_battery"): switch.on})
            config = replace(config, ev_pause_on_battery=switch.on)
            guard.enabled = switch.on
            guard.wake.set()
            return {"on": guard.enabled}

    def sign_in_wanted() -> str | None:
        """Why the page may offer to sign in. A login that works is not up for grabs."""
        if signed_in or config.public_demo:
            return None
        if config.provider == "mock":
            return "first"
        return "ended" if any(s["signed_out"] for s in collector.sources.values()) else None

    async def _signing_in(x_dashboard: str | None, step: Callable[[], Any]) -> Any:
        _from_dashboard(x_dashboard)
        if not sign_in_wanted():
            raise HTTPException(409, "This dashboard is signed in already")
        try:
            return await step()
        except (SignInError, AuthenticationError) as exc:
            raise HTTPException(422, str(exc)) from None
        except httpx.HTTPError as exc:
            raise HTTPException(502, describe(exc)) from None

    @app.post("/api/sign-in")
    async def email_code(asked: Email, x_dashboard: str | None = Header(None)) -> dict[str, Any]:
        async with sign_in_lock:
            return {"id": await _signing_in(x_dashboard, lambda: sign_in.start(asked.email))}

    @app.post("/api/sign-in/code")
    async def enter_code(asked: Code, x_dashboard: str | None = Header(None)) -> dict[str, Any]:
        nonlocal signed_in
        async with sign_in_lock:
            got = await _signing_in(x_dashboard, lambda: sign_in.finish(asked.id, asked.code, asked.home))
            if isinstance(got, list):
                return {"homes": got}
            _save(got)
            signed_in = True
            start_over()
            return {"done": True}

    @app.get("/api/settings")
    def settings() -> dict[str, Any]:
        shown = public(config)
        shown["ev"]["pause_on_battery"] = config.ev_pause_on_battery
        shown["ifttt"]["last"] = notifier.state["last"]
        shown["telegram"]["last"] = telegram.state["last"]
        return shown

    @app.post("/api/settings/ev")
    async def set_car(asked: CarSettings, x_dashboard: str | None = Header(None)) -> dict[str, Any]:
        nonlocal config, charger, ev, guard, reports
        _from_dashboard(x_dashboard)
        async with car_lock:
            new = _allowed(car_changes, config, asked)
            _save({CAR[name][1]: value for name, value in new.items()})
            before, old = config, charger
            config = replace(config, **{CAR[name][0]: value for name, value in new.items()})
            same = before.ev_enabled and config.ev_enabled and all(
                getattr(before, name) == getattr(config, name)
                for name in ("ev_model", "ev_address", "ev_username", "ev_password", "ev_serial")
            )
            if guard and not (config.ev_enabled and can_control(config) and all(
                getattr(before, name) == getattr(config, name) for name in ("ev_model", "ev_address", "ev_serial")
            )):
                await guard.let_go()
            if not same:
                charger = None
                if config.ev_enabled and config.provider == "mock":
                    charger = old or MockCharger()
                elif config.ev_enabled:
                    charger = make_charger(config)
            ev = (ev or EVLog(db)) if charger else None
            guard = Guard(db, ev, charger, config.ev_pause_on_battery) if ev and can_control(config) else None
            reports = Reports(db, config, ev)
            await collector.set_car(charger, ev, guard)
            if old and old is not charger:
                await old.close()
            if charger:
                await collector.poll("charger")
            if config.provider == "mock":
                # The demo home's own numbers include its car.
                provider.charger = charger
                for name in ("live", "usage", "details"):
                    await collector.poll(name)
            return {"error": collector.sources["charger"]["error"] if charger else None}

    @app.post("/api/settings/ifttt")
    async def set_ifttt(asked: IftttSettings, x_dashboard: str | None = Header(None)) -> dict[str, Any]:
        nonlocal config
        _from_dashboard(x_dashboard)
        new = _allowed(ifttt_changes, config, asked)
        _save({IFTTT[name][1]: value for name, value in new.items()})
        config = replace(config, **{IFTTT[name][0]: value for name, value in new.items()})
        notifier.set(config.ifttt_enabled, config.ifttt_key)
        return {}

    @app.post("/api/ifttt/test")
    async def test_ifttt(test: Test, x_dashboard: str | None = Header(None)) -> dict[str, Any]:
        _from_dashboard(x_dashboard)
        if not config.ifttt_key:
            raise HTTPException(422, "Enter your Webhooks key first")
        try:
            await notifier.send(test.event, int(time.time()), test=True)
        except SendError as exc:
            raise HTTPException(502, str(exc)) from None
        return {}

    @app.post("/api/settings/telegram")
    async def set_telegram(asked: TelegramSettings, x_dashboard: str | None = Header(None)) -> dict[str, Any]:
        nonlocal config
        _from_dashboard(x_dashboard)
        new = _allowed(telegram_changes, config, asked)
        _save({TELEGRAM[name][1]: value for name, value in new.items()})
        config = replace(config, **{TELEGRAM[name][0]: value for name, value in new.items()})
        telegram.set(config.telegram_enabled, config.telegram_token, config.telegram_chat_id)
        return {}

    @app.post("/api/telegram/test")
    async def test_telegram(test: Test, x_dashboard: str | None = Header(None)) -> dict[str, Any]:
        _from_dashboard(x_dashboard)
        if not (config.telegram_token and config.telegram_chat_id):
            raise HTTPException(422, "Enter the bot token and the chat ID first")
        try:
            await telegram.send(test.event, int(time.time()), test=True)
        except SendError as exc:
            raise HTTPException(502, str(exc)) from None
        return {}

    def _allowed(check: Any, *given: Any) -> dict[str, Any]:
        try:
            return check(*given)
        except SettingsError as exc:
            raise HTTPException(422, str(exc)) from None

    def _save(values: dict[tuple[str, str], Any]) -> None:
        try:
            write_values(config.path, values)
        except OSError as exc:
            raise HTTPException(500, "Could not save this to the config file") from exc

    @app.post("/api/polling")
    async def polling(rates: Rates, x_dashboard: str | None = Header(None)) -> dict[str, Any]:
        _from_dashboard(x_dashboard)
        if rates_fixed:
            raise HTTPException(409, "These are set in the compose file. Change them there.")
        pace = collector.pace
        background = max(rates.active, rates.background)
        _save({
            ("collector", "poll_interval_seconds"): rates.active,
            ("collector", "background_poll_seconds"): background,
        })
        pace.set(rates.active, background)
        pace.changed.set()
        return {"active": pace.active, "background": pace.background}

    def _may_control(x_dashboard: str | None) -> None:
        _need_ev()
        if not can_control(config):
            raise HTTPException(403, "Charger control is turned off in the settings, or this model has none")
        _from_dashboard(x_dashboard)

    def _from_dashboard(x_dashboard: str | None) -> None:
        # Browsers will not let another website send this header, so a page someone
        # on this network happens to visit cannot change anything here.
        if x_dashboard != "1":
            raise HTTPException(403, "Not from the dashboard")

    def _need_ev() -> None:
        if ev is None:
            raise HTTPException(404, "No charger is set up")

    @app.get("/api/incidents")
    def incidents() -> dict[str, Any]:
        return {
            "incidents": reports.incidents()[:2000],
            "switches": reports.switches()[:2000],
            "ev": ev.events(limit=1000) if ev else [],
        }

    @app.get("/api/system")
    def system() -> dict[str, Any]:
        return reports.system()

    @app.get("/api/report/{period}")
    def report(
        period: Literal["day", "week", "month", "year"], date: date | None = None
    ) -> dict[str, Any]:
        return reports.report(period, date or reports.today())

    @app.get("/api/export/{kind}.csv")
    def export(kind: Literal["daily", "hourly", "readings", "incidents", "switches", "ev"],
               first: date, last: date) -> Response:
        if last < first or (last - first).days > 3700:
            raise HTTPException(400, "Bad date range")
        rows = _export_rows(kind, first, last)
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(EXPORTS[kind])
        writer.writerows(rows)
        name = f"base-power-{kind}-{first}-to-{last}.csv"
        return Response(out.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    def _export_rows(kind: str, first: date, last: date) -> list[list[Any]]:
        start, end = reports.midnight(first), reports.midnight(last + timedelta(days=1))

        def local(ts: int | None) -> str:
            return datetime.fromtimestamp(ts, reports.tz).isoformat() if ts else ""

        if kind == "daily":
            days = reports.daily(first, last)
            return [[d, *(days[d][f] for f in FIELDS)] for d in sorted(days)]
        if kind == "hourly":
            return [[local(r["ts"]), *(r[f] for f in FIELDS)]
                    for r in reports.hourly(start, end)]
        if kind == "ev":
            _need_ev()
            return [
                [local(s["started_at"]), local(s["ended_at"]), round(s["kwh"], 2),
                 None if s["cost"] is None else round(s["cost"], 2), round(s["seconds"] / 60),
                 s["peak_kw"], s["source"]]
                for s in reversed(reports._with_cost(ev.sessions(start, end)))
            ]
        if kind == "switches":
            return [
                [local(s["ts"]), s["to"], round(s["seconds"] / 60, 1) if "seconds" in s else "",
                 s.get("used_kwh", ""), "" if s["soc"] is None else s["soc"]]
                for s in reversed(reports.switches(start, end))
            ]
        if kind == "incidents":
            return [
                [i["type"], local(i["started_at"]), local(i["ended_at"]),
                 round((i["ended_at"] - i["started_at"]) / 60, 1) if i["ended_at"] else "", i["extreme"]]
                for i in reversed(db.incidents(start, end))
            ]
        rows = db.query("SELECT * FROM readings WHERE ts >= ? AND ts < ? ORDER BY ts", (start, end))
        return [[local(r["ts"]), *list(r.values())[1:]] for r in rows]

    @app.get("/brand/logo.svg")
    def logo() -> Response:
        path = config.path.parent / "logo.svg"
        if not path.is_file():
            raise HTTPException(404, "No logo installed")
        return FileResponse(path, media_type="image/svg+xml")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    return app
