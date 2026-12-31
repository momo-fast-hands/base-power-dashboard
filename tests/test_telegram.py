from __future__ import annotations

import asyncio
import json
import logging

import httpx
import pytest

from app.config import Config
from app.database import Database
from app.ifttt import SendError
from app.models import Reading
from app.telegram import Telegram
from test_settings import OURS, _app, _with

TOKEN = "123456789:AAabcdefghijklmnopqrstuvwxyz_-01234"


class Phone:
    """Stands in for Telegram and remembers what it was sent."""

    def __init__(self):
        self.status, self.texts = 200, []

    def __call__(self, request):
        assert request.url.host == "api.telegram.org" and request.url.path == f"/bot{TOKEN}/sendMessage"
        if self.status is None:
            raise httpx.ConnectError(f"no route to {request.url}")
        body = json.loads(request.content)
        assert body["chat_id"] == "42"
        if self.status == 200:
            self.texts.append(body["text"])
        return httpx.Response(self.status)


class House:
    def __init__(self, tmp_path):
        self.db, self.phone, self.now, self.soc = Database(tmp_path / "n.db"), Phone(), 1_000_000, 88.4
        self.restart()

    def restart(self):
        live = lambda: {"soc": self.soc, "backup_h": 2.5}
        self.news = Telegram(self.db, live, True, TOKEN, "42", httpx.MockTransport(self.phone))

    def minutes(self, count, state, soc=None):
        self.soc = self.soc if soc is None else soc
        for _ in range(count):
            self.now += 60
            self.db.save_readings([Reading(ts=self.now, state=state)])
            asyncio.run(self.news.step(self.now))
        return self.phone.texts


@pytest.fixture
def house(tmp_path):
    h = House(tmp_path)
    yield h
    h.db.close()


def test_an_outage_from_start_to_end(house):
    assert house.minutes(3, "onGrid") == []
    house.minutes(3, "offGridOutage")
    assert house.phone.texts == ["The house is on battery power. Charge 88%. About 2 h 30 min left at this rate."]
    house.minutes(3, "offGridOutage", 30)
    assert house.phone.texts[1:] == ["Battery is low: 30%. About 2 h 30 min left at this rate."]
    house.restart()
    house.minutes(3, "offGridOutage", 25)
    assert len(house.phone.texts) == 2
    house.minutes(3, "offGridOutage", 14)
    assert house.phone.texts[2:] == ["Battery is low: 14%. About 2 h 30 min left at this rate."]
    house.minutes(5, "onGrid")
    assert house.phone.texts[3:] == ["The house is back on grid power."]
    house.minutes(3, "offGridOutage", 20)
    assert len(house.phone.texts) == 6


def test_a_low_battery_is_no_news_on_the_grid_or_when_the_charge_is_unknown(house):
    house.minutes(5, "onGrid", 10)
    assert house.phone.texts == []
    house.news.live = lambda: {"soc": None, "backup_h": None}
    house.minutes(3, "offGridOutage")
    assert house.phone.texts == ["The house is on battery power."]


def test_falling_past_both_levels_at_once_is_one_message(house):
    house.minutes(1, "onGrid")
    house.minutes(1, "offGridOutage")
    house.phone.status = None
    house.minutes(1, "offGridOutage", 28)
    house.phone.status = 200
    house.minutes(5, "offGridOutage", 9)
    assert house.phone.texts[1:] == ["Battery is low: 9%. About 2 h 30 min left at this rate."]


@pytest.mark.parametrize("status", [None, 400, 401, 403, 404, 429, 500])
def test_the_token_is_never_in_an_error_or_the_log(house, status, caplog):
    caplog.set_level(logging.DEBUG, logger="root")
    house.phone.status = status
    house.minutes(1, "onGrid")
    house.minutes(1, "offGridOutage")
    with pytest.raises(SendError) as error:
        asyncio.run(house.news.send("grid", house.now, test=True))
    kept = json.dumps(house.db.get("telegram")) + str(error.value) + " ".join(
        r.getMessage() for r in caplog.records if r.name == "root")
    assert TOKEN not in kept and house.news.state["last"]["error"]
    assert house.news.state["told"] == "grid"


def test_settings_are_saved_and_the_token_never_shown(tmp_path):
    async def work(client):
        post = lambda body: client.post("/api/settings/telegram", json=body, headers=OURS)
        for bad in ({"token": "nope"}, {"token": TOKEN + "/x"}, {"chat_id": "me"}, {"enabled": True},
                    {"enabled": True, "token": TOKEN}):
            assert (await post(bad)).status_code == 422, bad
        assert (await client.post("/api/settings/telegram", json={"chat_id": "42"})).status_code == 403
        assert (await client.post("/api/telegram/test", json={"event": "grid"}, headers=OURS)).status_code == 422
        assert (await post({"enabled": True, "token": f" {TOKEN} ", "chat_id": "-10042"})).status_code == 200
        shown = await client.get("/api/settings")
        assert TOKEN not in shown.text
        saved = Config.load(tmp_path / "config.toml")
        assert (saved.telegram_enabled, saved.telegram_token, saved.telegram_chat_id) == (True, TOKEN, "-10042")
        await post({"token": ""})
        return shown.json()["telegram"], (await client.get("/api/settings")).json()["telegram"]

    first, last = _with(_app(tmp_path), work)
    assert (first["enabled"], first["has_token"], first["chat_id"]) == (True, True, "-10042")
    assert (last["enabled"], last["has_token"]) == (False, False)


def test_a_public_demo_has_no_telegram(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    path.write_text(f'[telegram]\nenabled = true\ntoken = "{TOKEN}"\nchat_id = "42"\n')
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    config = Config.load(path)
    assert (config.telegram_enabled, config.telegram_token, config.telegram_chat_id) == (False, "", "")


def test_says_when_it_can_no_longer_see_the_battery(house):
    trouble = {"signed_out": False, "error": "Could not reach Base over the internet"}
    house.news.sources = lambda: {"live": trouble}
    house.news.started = house.now
    house.minutes(3, "onGrid")
    for _ in range(29):
        house.now += 60
        asyncio.run(house.news.step(house.now))
    assert house.phone.texts == []
    house.now += 60
    asyncio.run(house.news.step(house.now))
    asyncio.run(house.news.step(house.now + 60))
    assert house.phone.texts == [
        "No news from the battery for 30 min, so an outage would go unnoticed. Could not reach Base over the internet."]
    trouble["error"] = None
    assert house.minutes(3, "onGrid")[1:] == ["The dashboard can see the battery again."]


def test_a_battery_that_stops_reporting_is_noticed_though_base_still_answers(house):
    house.news.started = house.now
    house.minutes(2, "onGrid")
    house.minutes(40, "telemetryUnavailable")
    assert house.phone.texts == [
        "No news from the battery for 30 min, so an outage would go unnoticed. The battery is not reporting to Base."]


def test_an_ended_sign_in_is_said_at_once(house):
    house.minutes(2, "onGrid")
    house.news.sources = lambda: {"usage": {"signed_out": True, "error": "x"}}
    assert house.minutes(3, "onGrid") == [
        "The Base sign-in has ended, so an outage would go unnoticed. Open the dashboard to sign in again."]


def test_a_dashboard_that_was_off_gets_time_to_catch_up(house):
    house.minutes(2, "onGrid")
    house.now += 86400
    house.restart()
    house.news.started = house.now
    asyncio.run(house.news.step(house.now))
    assert house.phone.texts == []


def test_a_restart_while_blind_is_not_good_news(house):
    house.news.started = house.now
    house.minutes(1, "onGrid")
    house.minutes(32, "telemetryUnavailable")
    house.restart()
    house.news.started = house.now
    house.minutes(35, "telemetryUnavailable")
    assert len(house.phone.texts) == 1
    assert house.minutes(1, "onGrid")[1:] == ["The dashboard can see the battery again."]


def test_an_outage_while_blind_comes_first(house):
    house.news.started = house.now
    house.minutes(1, "onGrid")
    house.minutes(32, "telemetryUnavailable")
    house.minutes(3, "offGridOutage")
    assert [t.split(".")[0] for t in house.phone.texts[1:]] == [
        "The house is on battery power", "The dashboard can see the battery again"]


def test_a_failed_poll_also_wakes_telegram_but_not_ifttt(tmp_path):
    from app.collector import Collector
    from app.ifttt import Notifier

    class Down:
        async def fetch_live(self):
            raise httpx.ConnectError("no route")

    async def work():
        db = Database(tmp_path / "c.db")
        both = Notifier(db, lambda: None, True, "k"), Telegram(db, lambda: None, True, TOKEN, "42")
        await Collector(Down(), db, Config(), notifiers=both).poll("live")
        woken = [n.wake.is_set() for n in both]
        for n in both:
            await n.close()
        db.close()
        return woken

    assert asyncio.run(work()) == [False, True]
