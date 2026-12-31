from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Mapping

from .chargers import MODELS

TEMPLATE = Path(__file__).resolve().parent.parent / "config" / "config.example.toml"
# In the image, because the config folder there is covered by the user's own.
IMAGE_TEMPLATE = TEMPLATE.parent.parent / "config.example.toml"


def _yes_or_no(text: str) -> bool:
    answer = {"true": True, "yes": True, "on": True, "1": True,
              "false": False, "no": False, "off": False, "0": False}.get(text.lower())
    if answer is None:
        raise ValueError(text)
    return answer


def _numbers(text: str) -> list[float]:
    return [float(part) for part in text.strip("[]").split(",") if part.strip()]


_EXPECTED = {_yes_or_no: "Use true or false.", int: "Use a whole number.", float: "Use a number.",
             _numbers: "Use one number, or two with a comma between."}

# Settings that can also come from the environment, for a NAS whose files are hard to
# reach. The login is not here because Base replaces it, and pause_on_battery is not
# because the switch on the System page has to be able to change it.
# The OPENEVSE_ names are from before other chargers. They still work, and a CHARGER_
# name beats one, so those come later.
ENVIRONMENT: dict[str, tuple[str, str, Callable[[str], Any]]] = {
    "PUBLIC_DEMO": ("server", "public_demo", _yes_or_no),
    "SITE_NAME": ("display", "site_name", str),
    "THEME": ("display", "theme", str),
    "TIMEZONE": ("display", "timezone", str),
    "IDLE_RETURN_SECONDS": ("display", "idle_return_seconds", int),
    "POLL_INTERVAL_SECONDS": ("collector", "poll_interval_seconds", int),
    "BACKGROUND_POLL_SECONDS": ("collector", "background_poll_seconds", int),
    "HISTORY_RETENTION_DAYS": ("collector", "history_retention_days", int),
    "VOLTAGE_LOW": ("incidents", "voltage_low", float),
    "VOLTAGE_HIGH": ("incidents", "voltage_high", float),
    "BATTERY_CAPACITY_KWH": ("battery", "capacity_kwh", float),
    "OPENEVSE_ENABLED": ("charger", "enabled", _yes_or_no),
    "OPENEVSE_ADDRESS": ("charger", "address", str),
    "OPENEVSE_USERNAME": ("charger", "username", str),
    "OPENEVSE_PASSWORD": ("charger", "password", str),
    "OPENEVSE_ALLOW_CONTROL": ("charger", "allow_control", _yes_or_no),
    "OPENEVSE_MILES_PER_KWH": ("charger", "miles_per_kwh", _numbers),
    "CHARGER_ENABLED": ("charger", "enabled", _yes_or_no),
    "CHARGER_MODEL": ("charger", "model", str.lower),
    "CHARGER_ADDRESS": ("charger", "address", str),
    "CHARGER_USERNAME": ("charger", "username", str),
    "CHARGER_PASSWORD": ("charger", "password", str),
    "CHARGER_SERIAL": ("charger", "serial", str),
    "CHARGER_ALLOW_CONTROL": ("charger", "allow_control", _yes_or_no),
    "CHARGER_MILES_PER_KWH": ("charger", "miles_per_kwh", _numbers),
    "IFTTT_ENABLED": ("ifttt", "enabled", _yes_or_no),
    "IFTTT_KEY": ("ifttt", "key", str),
    "TELEGRAM_ENABLED": ("telegram", "enabled", _yes_or_no),
    "TELEGRAM_TOKEN": ("telegram", "token", str),
    "TELEGRAM_CHAT_ID": ("telegram", "chat_id", str),
}


def apply_environment(values: dict[str, Any], environment: Mapping[str, str]) -> list[str]:
    """Put settings from the environment over those from the file. Blank ones do not count."""
    used = []
    for name, (section, key, convert) in ENVIRONMENT.items():
        text = environment.get(name, "").strip()
        if not text:
            continue
        try:
            values.setdefault(section, {})[key] = convert(text)
        except ValueError as exc:
            raise ConfigError(f"{name} is set to something it cannot be. {_EXPECTED[convert]}") from exc
        used.append(name)
    return used


# For a copy strangers can open. Whatever else is set, it has made-up data, a pretend car
# to click on, and nothing of anyone's.
PUBLIC_DEMO: dict[str, Any] = {
    "provider": "mock", "base_address_id": "", "base_email": "", "base_client_token": "", "base_session_id": "",
    "ev_enabled": True, "ev_model": "openevse", "ev_address": "192.168.1.50", "ev_username": "", "ev_password": "",
    "ev_serial": "", "ev_control": True, "ev_pause_on_battery": True, "ev_miles_per_kwh": (2.5, 3.5),
    "ifttt_enabled": False, "ifttt_key": "",
    "telegram_enabled": False, "telegram_token": "", "telegram_chat_id": "",
}


class ConfigError(Exception):
    """Something the user can fix. The message says how."""


def ensure_config(path: str | Path) -> None:
    """Start from the template when there is no config yet, so no script is needed."""
    config_path = Path(path)
    if config_path.is_file():
        return
    template = IMAGE_TEMPLATE if IMAGE_TEMPLATE.is_file() else TEMPLATE
    try:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        # It will hold a login, so only the owner may read it.
        with open(os.open(config_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
            stream.write(template.read_bytes())
    except OSError as exc:
        raise ConfigError(
            f"Cannot create {config_path}: {exc.strerror}. "
            "Let the container write to the config and data folders."
        ) from exc
    print(f"Created {config_path} with demo data on. Open the dashboard to sign in", flush=True)


@dataclass(frozen=True)
class Config:
    host: str = "0.0.0.0"
    port: int = 8080
    database_path: str = "data/base-power.db"
    provider: str = "mock"
    public_demo: bool = False
    poll_interval_seconds: int = 60
    background_poll_seconds: int = 240
    history_retention_days: int = 365
    base_api_url: str = "https://dashboard.baseapis.net"
    base_address_id: str = ""
    base_email: str = ""
    base_client_token: str = ""
    base_session_id: str = ""
    site_name: str = "My Base Power"
    timezone: str = ""
    theme: str = "auto"
    idle_return_seconds: int = 180
    capacity_kwh: float = 0
    voltage_low: float = 228
    voltage_high: float = 252
    ev_enabled: bool = False
    ev_model: str = "openevse"
    ev_address: str = ""
    ev_username: str = ""
    ev_password: str = ""
    ev_serial: str = ""
    ev_control: bool = False
    ev_pause_on_battery: bool = False
    ev_miles_per_kwh: tuple[float, ...] = ()
    ifttt_enabled: bool = False
    ifttt_key: str = ""
    telegram_enabled: bool = False
    telegram_token: str = ""
    telegram_chat_id: str = ""
    # Names set outside the file, which a change to the file would not beat.
    from_environment: tuple[str, ...] = ()
    path: Path = Path("config/config.toml")

    @classmethod
    def load(cls, path: str | Path) -> "Config":
        config_path = Path(path)
        if not config_path.exists():
            raise FileNotFoundError(
                f"Missing {config_path}. Copy config/config.example.toml to config/config.toml."
            )

        try:
            # Windows editors may add an invisible mark at the start of the file.
            values: dict[str, Any] = tomllib.loads(config_path.read_text(encoding="utf-8-sig"))
        except OSError as exc:
            raise ConfigError(f"Cannot read {config_path}: {exc.strerror}") from exc
        except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
            raise ConfigError(f"There is a mistake in {config_path}: {exc}") from exc

        used = apply_environment(values, os.environ)
        if used:
            print("Settings from the environment: " + ", ".join(used), flush=True)

        server = values.get("server", {})
        collector = values.get("collector", {})
        base = values.get("base", {})
        display = values.get("display", {})
        battery = values.get("battery", {})
        incidents = values.get("incidents", {})
        ev = values.get("charger", {})
        if ev.get("model", cls.ev_model) == "openevse":
            # Where these were before there were other models.
            ev = {**values.get("openevse", {}), **ev}
        if str(ev.get("model", cls.ev_model)) not in MODELS:
            raise ConfigError(f"Unknown charger model \"{ev['model']}\". Use one of: {', '.join(MODELS)}.")
        ifttt = values.get("ifttt", {})
        telegram = values.get("telegram", {})
        miles = ev.get("miles_per_kwh", [])
        config = cls(
            host=str(server.get("host", cls.host)),
            port=int(server.get("port", cls.port)),
            database_path=str(server.get("database_path", cls.database_path)),
            provider=str(collector.get("provider", cls.provider)),
            poll_interval_seconds=int(
                collector.get("poll_interval_seconds", cls.poll_interval_seconds)
            ),
            background_poll_seconds=int(
                collector.get("background_poll_seconds", cls.background_poll_seconds)
            ),
            from_environment=tuple(used),
            history_retention_days=int(
                collector.get("history_retention_days", cls.history_retention_days)
            ),
            base_api_url=str(base.get("api_url", cls.base_api_url)),
            base_address_id=str(base.get("address_id", "")),
            base_email=str(base.get("email", "")),
            base_client_token=str(base.get("client_token", "")),
            base_session_id=str(base.get("session_id", "")),
            site_name=str(display.get("site_name", cls.site_name)),
            timezone=str(display.get("timezone", "")),
            theme=str(display.get("theme", cls.theme)),
            idle_return_seconds=int(
                display.get("idle_return_seconds", cls.idle_return_seconds)
            ),
            capacity_kwh=float(battery.get("capacity_kwh", cls.capacity_kwh)),
            voltage_low=float(incidents.get("voltage_low", cls.voltage_low)),
            voltage_high=float(incidents.get("voltage_high", cls.voltage_high)),
            ev_enabled=bool(ev.get("enabled", cls.ev_enabled)),
            ev_model=str(ev.get("model", cls.ev_model)),
            ev_address=str(ev.get("address", "")),
            ev_username=str(ev.get("username", "")),
            ev_password=str(ev.get("password", "")),
            ev_serial=str(ev.get("serial", "")),
            ev_control=bool(ev.get("allow_control", cls.ev_control)),
            ev_pause_on_battery=bool(ev.get("pause_on_battery", cls.ev_pause_on_battery)),
            ev_miles_per_kwh=tuple(
                sorted(float(m) for m in (miles if isinstance(miles, list) else [miles]) if m)
            ),
            ifttt_enabled=bool(ifttt.get("enabled", cls.ifttt_enabled)),
            ifttt_key=str(ifttt.get("key", "")),
            telegram_enabled=bool(telegram.get("enabled", cls.telegram_enabled)),
            telegram_token=str(telegram.get("token", "")),
            telegram_chat_id=str(telegram.get("chat_id", "")),
            path=config_path.resolve(),
        )
        if server.get("public_demo", False) is True:
            print("Public demo: made-up data only, and nothing is saved", flush=True)
            return replace(config, public_demo=True, **PUBLIC_DEMO)
        return config

