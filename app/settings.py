"""Settings changed on the System page: what is allowed, and what the page may see."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

from pydantic import BaseModel

from .chargers import MODELS, login_of, missing
from .config import ENVIRONMENT, Config
from .ifttt import clean_key

# What the page calls each setting: its name in Config, and its place in the file.
CAR = {
    "enabled": ("ev_enabled", ("charger", "enabled")),
    "model": ("ev_model", ("charger", "model")),
    "address": ("ev_address", ("charger", "address")),
    "username": ("ev_username", ("charger", "username")),
    "password": ("ev_password", ("charger", "password")),
    "serial": ("ev_serial", ("charger", "serial")),
    "allow_control": ("ev_control", ("charger", "allow_control")),
    "miles_per_kwh": ("ev_miles_per_kwh", ("charger", "miles_per_kwh")),
}
# What gets the dashboard into one charger, and must not follow to another.
LOGIN = ("address", "username", "password", "serial")
IFTTT = {
    "enabled": ("ifttt_enabled", ("ifttt", "enabled")),
    "key": ("ifttt_key", ("ifttt", "key")),
}
TELEGRAM = {
    "enabled": ("telegram_enabled", ("telegram", "enabled")),
    "token": ("telegram_token", ("telegram", "token")),
    "chat_id": ("telegram_chat_id", ("telegram", "chat_id")),
}


class CarSettings(BaseModel):
    """Whatever is left out stays as it is. An empty password removes it."""

    enabled: bool | None = None
    model: str | None = None
    address: str | None = None
    username: str | None = None
    password: str | None = None
    serial: str | None = None
    allow_control: bool | None = None
    miles_per_kwh: str | None = None


class IftttSettings(BaseModel):
    enabled: bool | None = None
    key: str | None = None


class TelegramSettings(BaseModel):
    enabled: bool | None = None
    token: str | None = None
    chat_id: str | None = None


class SettingsError(ValueError):
    """Something the person at the page can put right."""


def locked(config: Config, table: dict[str, Any]) -> list[str]:
    """Settings that come from outside the file. A change to the file would not beat them."""
    outside = {ENVIRONMENT[name][:2] for name in config.from_environment}
    return [name for name, (_, place) in table.items() if place in outside]


def public(config: Config) -> dict[str, Any]:
    """For the page. Says that a password or key is saved, never what it is."""
    return {
        "ev": {
            "enabled": config.ev_enabled,
            "model": config.ev_model,
            "models": [
                {"id": kind.id, "name": kind.name, "tested": kind.tested, "controls": sorted(kind.controls),
                 "untested": kind.untested, "note": kind.note,
                 "boxes": {name: {"label": b.label, "hint": b.hint} for name, b in kind.boxes.items()}}
                for kind in MODELS.values()
            ],
            "address": config.ev_address,
            "username": config.ev_username,
            "has_password": bool(config.ev_password),
            "serial": config.ev_serial,
            "allow_control": config.ev_control,
            "miles_per_kwh": ", ".join(f"{m:g}" for m in config.ev_miles_per_kwh),
            "locked": locked(config, CAR),
        },
        "ifttt": {
            "enabled": config.ifttt_enabled,
            "has_key": bool(config.ifttt_key),
            "locked": locked(config, IFTTT),
        },
        "telegram": {
            "enabled": config.telegram_enabled,
            "has_token": bool(config.telegram_token),
            "chat_id": config.telegram_chat_id,
            "locked": locked(config, TELEGRAM),
        },
    }


def _plain(text: str, what: str, most: int = 200) -> str:
    if len(text) > most or not text.isprintable():
        raise SettingsError(f"The {what} is too long or has characters that cannot be used")
    return text


def _address(text: str) -> str:
    text = _plain(text.strip(), "address").rstrip("/")
    if text and not re.fullmatch(r"(https?://)?[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:\d{1,5})?", text):
        raise SettingsError("Enter the charger's address only, such as 192.168.1.50")
    return text


def _miles(text: str) -> tuple[float, ...]:
    try:
        numbers = sorted(float(part) for part in text.split(",") if part.strip())
    except ValueError:
        numbers = [0.0]
    if len(numbers) > 2 or not all(0.5 <= n <= 20 for n in numbers):
        raise SettingsError("Miles per kWh is one number, or a low and a high such as 2.5, 3.5")
    return tuple(numbers)


def _changes(config: Config, table: dict[str, Any], given: dict[str, Any]) -> dict[str, Any]:
    for name in given:
        if name in locked(config, table):
            raise SettingsError("That is set in the compose file. Change it there")
    return given


def car_changes(config: Config, asked: CarSettings) -> dict[str, Any]:
    """The settings to save, by the name the page uses. Raises SettingsError."""
    new = _changes(config, CAR, asked.model_dump(exclude_none=True))
    model = new.get("model", config.ev_model)
    if model not in MODELS:
        raise SettingsError("Choose a charger model from the list")
    if model != config.ev_model:
        if set(LOGIN) & set(locked(config, CAR)):
            raise SettingsError("This charger is set up in the compose file, so change the model there too")
        new = {**dict.fromkeys(LOGIN, ""), **new}
    for name in set(LOGIN) & set(new) - set(MODELS[model].boxes):
        new[name] = ""
    if "address" in new:
        new["address"] = _address(new["address"])
    if "username" in new:
        new["username"] = _plain(new["username"].strip(), "user name")
    if "password" in new:
        new["password"] = _plain(new["password"], "password")
    if "serial" in new:
        new["serial"] = new["serial"].strip()
        if new["serial"] and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", new["serial"]):
            raise SettingsError("The serial number is letters and numbers only")
    if "password" not in new and config.ev_password and new.get("address", config.ev_address) != config.ev_address:
        # Never hand the old charger's password to whatever is at the new address.
        if "password" in locked(config, CAR):
            raise SettingsError("The password is set in the compose file, so change the address there too")
        new["password"] = ""
    if "miles_per_kwh" in new:
        new["miles_per_kwh"] = _miles(new["miles_per_kwh"])
    if new.get("enabled", config.ev_enabled) and config.provider != "mock":
        login = replace(login_of(config), **{name: new[name] for name in LOGIN if name in new})
        if needs := missing(model, login):
            raise SettingsError(f"Enter the charger's {needs} first" if needs == "address" else f"Enter the {needs} first")
    return new


def ifttt_changes(config: Config, asked: IftttSettings) -> dict[str, Any]:
    new = _changes(config, IFTTT, asked.model_dump(exclude_none=True))
    if new.get("key"):
        try:
            new["key"] = clean_key(new["key"])
        except ValueError as exc:
            raise SettingsError(str(exc)) from None
    elif "key" in new and "enabled" not in locked(config, IFTTT):
        new["enabled"] = False
    if new.get("enabled", config.ifttt_enabled) and not new.get("key", config.ifttt_key):
        raise SettingsError("Enter your Webhooks key first")
    return new


def telegram_changes(config: Config, asked: TelegramSettings) -> dict[str, Any]:
    new = _changes(config, TELEGRAM, asked.model_dump(exclude_none=True))
    for name in {"token", "chat_id"} & set(new):
        new[name] = new[name].strip()
    if new.get("token") and not re.fullmatch(r"\d{5,20}:[A-Za-z0-9_-]{30,100}", new["token"]):
        raise SettingsError("That does not look like a bot token. Copy it from BotFather")
    if new.get("chat_id") and not re.fullmatch(r"-?\d{1,20}", new["chat_id"]):
        raise SettingsError("The chat ID is a number, such as 123456789")
    if new.get("token") == "" and "enabled" not in locked(config, TELEGRAM):
        new["enabled"] = False
    if new.get("enabled", config.telegram_enabled) and not (
            new.get("token", config.telegram_token) and new.get("chat_id", config.telegram_chat_id)):
        raise SettingsError("Enter the bot token and the chat ID first")
    return new
