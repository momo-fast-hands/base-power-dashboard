# Configuration

The settings people change most are on the dashboard: open **System**, then **Settings**.
The car charger, IFTTT, the polling rate and light or dark are all there, and take effect
at once.

Everything is also in `config/config.toml`, including the settings that are not on the
page. The template, `config/config.example.toml`, explains each one. After changing the
file yourself, start the dashboard again: `scripts/start.sh`, `scripts\start.cmd` on
Windows, or restart the container.

The page writes to the same file. Anything set in a compose file is shown on the page but
locked, because the compose file would win.

The only setting outside the file is the port, because Docker needs it before the program
starts: copy `.env.example` to `.env` and change `PORT`.

## Settings without the file

On a NAS, or anywhere the file is hard to reach, set these in the compose file under
`environment`, or with `-e` in `docker run`. One that is set wins over `config.toml`. One
that is blank or missing is ignored. The container's log lists the ones in use.

`scripts/start.sh` does not read these. If you use the scripts, use the Settings page or `config.toml`.

| Name | In `config.toml` | Example |
|---|---|---|
| `SITE_NAME` | `site_name` | `My house` |
| `PUBLIC_DEMO` | `public_demo` under `[server]` | See [A public demo](#a-public-demo) |
| `THEME` | `theme` | `dark` |
| `TIMEZONE` | `timezone` | `America/Chicago` |
| `IDLE_RETURN_SECONDS` | `idle_return_seconds` | `180` |
| `POLL_INTERVAL_SECONDS` | `poll_interval_seconds` | `60` |
| `BACKGROUND_POLL_SECONDS` | `background_poll_seconds` | `240` |
| `HISTORY_RETENTION_DAYS` | `history_retention_days` | `365` |
| `VOLTAGE_LOW`, `VOLTAGE_HIGH` | `voltage_low`, `voltage_high` | `228` |
| `BATTERY_CAPACITY_KWH` | `capacity_kwh` | `39.2` |
| `CHARGER_ENABLED` | `enabled` under `[charger]` | `true` |
| `CHARGER_MODEL` | `model` | `openevse` |
| `CHARGER_ADDRESS` | `address` | `192.168.1.50` |
| `CHARGER_USERNAME`, `CHARGER_PASSWORD` | `username`, `password` | |
| `CHARGER_SERIAL` | `serial` | |
| `CHARGER_ALLOW_CONTROL` | `allow_control` | `true` |
| `CHARGER_MILES_PER_KWH` | `miles_per_kwh` | `2.5, 3.5` |
| `IFTTT_ENABLED` | `enabled` under `[ifttt]` | `true` |
| `IFTTT_KEY` | `key` under `[ifttt]` | |
| `TELEGRAM_ENABLED` | `enabled` under `[telegram]` | `true` |
| `TELEGRAM_TOKEN` | `token` under `[telegram]` | |
| `TELEGRAM_CHAT_ID` | `chat_id` under `[telegram]` | `123456789` |

The names before version 0.8.0 still work: `OPENEVSE_ENABLED`, `OPENEVSE_ADDRESS`,
`OPENEVSE_USERNAME`, `OPENEVSE_PASSWORD`, `OPENEVSE_ALLOW_CONTROL` and `OPENEVSE_MILES_PER_KWH`.

Two things are set elsewhere. You [sign in](#login) on the page, because
Base replaces the login from time to time and the dashboard has to save the new one. Pausing the car during an outage is the switch on the Settings page.

## Polling rate

How often the dashboard asks Base for news. The rate in use is always shown at the top
right, and the Settings page changes both.

| Rate | Used | Normally |
|---|---|---|
| Active, `poll_interval_seconds` | While a page is open with its screen on, and during an outage | 60 seconds |
| Background, `background_poll_seconds` | The rest of the time | 240 seconds |

Both can be 30 to 600 seconds. Opening a page brings fresh numbers right away. If either
is set in the compose file, change it there; the Settings page shows them but cannot
change them.

**Slow mode** is a switch on the Settings page for one device. That device then does not
count as someone watching, so the background rate stays in use. Turn it on for a screen
that is always on. The browser remembers it in a cookie, so clearing cookies turns it off.
While another device is watching, or the grid is down, the active rate is used anyway.

What a slower rate costs:

- **Automations wait for it.** The dashboard only learns about an outage when it next asks
  Base, so pausing the car and telling IFTTT can take up to one full interval to start.
  Lower the background rate if you want them sooner. Base can take a little longer to
  report an outage itself, and that comes on top.
- The time of a switch in the log is off by as much.
- An outage shorter than the rate may not be logged as a switch to battery.
- Above 240 seconds, a brief dip in voltage can be missed.
- Energy and cost totals are not affected. Base adds those up itself.

Please do not lower these without a reason. Base's service was not made for this, and
every home running the dashboard adds to its load.

## Login

A new dashboard opens with a page to sign in. You enter your account's email, Base emails a code,
and you type it in. With more than one home on the account, it asks which. It saves:

| Key | What it is |
|---|---|
| `client_token` | Long-lived login. Base may replace it; the dashboard saves the new one |
| `session_id` | Which session to renew |
| `address_id` | Which home to show |

If the sign-in ever ends, **Sign in again** appears at the top right of every page. While a login
works, the page does not let anyone replace it. It also refuses an account for another home than
the one already recorded, as their histories would mix. For another home, use a new copy of the
dashboard.

Accounts that only use Google or Apple sign-in may not be offered a code.

### From a terminal

This does the same, except that the code stays invisible as you type it, and that you restart the
dashboard yourself afterwards. It replaces a login that works too.

| With | Run |
|---|---|
| The code, on Linux or a Mac | `./scripts/login.sh`, then `./scripts/start.sh` |
| The code, on Windows | `scripts\login.cmd`, which also starts it |
| The image | `docker exec -it base-power-dashboard python -m app.login`, then `docker restart base-power-dashboard` |

## Logo

The Base logo is their trademark, so it is not in this repository. Put any SVG
at `config/logo.svg` to show it at the top left. White on transparent looks
right. Without one, the word "Base" is shown.

## Car charger

Open System, then Settings. Choose your **Car charger model**, fill in what it asks for, and
turn on **Car charger support**. OpenEVSE is tested. Tesla, Grizzl-E, Emporia and Wallbox are
not, or not fully: see [CHARGERS.md](CHARGERS.md).

In the file, the same settings are under `[charger]`. An `[openevse]` part from before version
0.8.0 still works; what is under `[charger]` wins over it.

| Key | What it does |
|---|---|
| `enabled` | `true` turns on the EV page and the EV color in every graph. `false` hides all of it |
| `model` | `openevse`, `tesla`, `grizzl-e`, `emporia` or `wallbox` |
| `address` | The charger's IP address, for those on your network. Reserve it in your router |
| `username`, `password` | The charger's own, if it has one. For Emporia and Wallbox, your account's email and password |
| `serial` | For Emporia and Wallbox, only if your account has several chargers |
| `allow_control` | `true` adds pause and resume buttons, and on OpenEVSE also current and energy limit. Not for Tesla |
| `pause_on_battery` | `true` pauses the car during an outage. Needs `allow_control` |
| `miles_per_kwh` | Optional, for rough miles added and cost per mile. One number, or a low and a high when different cars charge there, such as `2.5, 3.5` on the page or `[2.5, 3.5]` in the file. Blank hides both |

From then on "House" means everything except the car, and the two add up to what
Base reports. The car's cost uses Base's price for the hours it charged in.

Charging is recorded from the day you turn this on. To enter an earlier charge,
give a day, or a start and an end, and the kWh:

```bash
docker exec base-power-dashboard python -m app.ev_add 2026-11-03 40
docker exec base-power-dashboard python -m app.ev_add 2026-11-07T22:00 2026-11-08T02:30 30
```

### Pausing the car during an outage

Turn it on under System, then Settings. It needs the control buttons on too, and works with
every model but Tesla. **Only OpenEVSE is tested**, so with another, try the pause button first.

The car is paused when Base reports the house has gone to battery, and resumed once the grid
has been back for 2 minutes.

- It takes up to about the polling rate to notice: 240 seconds normally, 60 with a page
  open. A car charging at 6 kW uses about 0.4 kWh in 240 seconds.
- It only ends pauses it made. A car you paused yourself stays paused.
- "Charge anyway" on the EV page overrules it until the grid is back.
- **It needs your internet connection**, because the news that the grid is down
  comes from Base's cloud. If the internet goes down with the grid, it cannot act.
  If the internet goes down later, the car stays as it was.
- If the dashboard is off when the grid returns, the car stays paused until the
  dashboard is back, you resume it, or it is unplugged. On models other than OpenEVSE,
  unplugging [may not end it](CHARGERS.md#good-to-know).

## IFTTT

[IFTTT](https://ifttt.com) can turn things on or off, send messages and much more. The
dashboard tells it when the house goes on battery and when the grid is back. What happens
then is up to you. It is off until you set it up.

### 1. Get your key

On IFTTT, connect [Webhooks](https://ifttt.com/maker_webhooks) and open its
**Documentation**. It shows your key, or an address with the key at the end:

```text
https://maker.ifttt.com/trigger/{event}/with/key/v2.aBcDeFgHiJkLmNoP
```

The key is everything after `/key/`. Newer ones start with `v2.`, and that is part of it.

### 2. Give it to the dashboard

Open **System**, then **Settings**. Under **IFTTT**, paste the key or the whole address,
press **Save**, and turn on **Tell IFTTT**.

### 3. Make the Applets

On IFTTT, choose **Create**. You need one Applet for each event:

1. **If This:** choose **Webhooks**, then **Receive a web request**. Do not choose the one
   that says "with a JSON payload"; the dashboard does not set that off.
2. Type one of these event names, exactly:

   | Event name | Sent |
   |---|---|
   | `base_on_battery` | When Base reports that the grid is down |
   | `base_on_grid` | When the grid has been back for 2 minutes |

3. **Then That:** choose anything you like. An email or a phone notification is a good
   first one. To do several things, make more Applets with the same event name.

These can go into the text of an email or notification:

| Name | What it is | Example |
|---|---|---|
| `Value1` | Battery charge, in percent | `87` |
| `Value2` | Backup time left | `11 h 1 min` |
| `Value3` | A ready-made sentence | `The house is on battery power. About 11 h 1 min left at this rate.` |

`Value1` and `Value2` are empty if Base did not say. In a test, `Value3` starts with `Test:`.

### 4. Test it

Press **Test on battery** and **Test on grid**. **This runs your Applets for real**, so
whatever they switch will switch. The page shows the last message and whether it was sent.

If it was sent but nothing happened, the event name in the Applet is different, the Applet
is turned off, or it uses the JSON trigger. IFTTT accepts any event name, so the dashboard
cannot tell. The Applet's activity on IFTTT shows whether it ran.

### Good to know

- **It can take up to one polling interval**, 240 seconds normally, and 60 with a page
  open. `base_on_grid` then waits at least 2 minutes more. For faster messages, lower the
  background rate. See [Polling rate](#polling-rate).
- **It needs your internet during the outage**, so the modem, the router and whatever runs
  the dashboard need backed-up power. So does anything IFTTT is to control.
- If the grid comes and goes, you get one message each way, not many.
- A message that does not get through is tried again, up to every 15 minutes, while it is
  still true.
- Restarting or updating the dashboard in an outage does not repeat a message or lose one.
- Turning it on during an outage sends `base_on_battery` straight away.
- Grid support, when Base uses your battery with the grid still up, sends nothing.
- IFTTT's free plan has a monthly limit on how often Applets run.
- **Keep the key private.** Anyone who has it can set off your Applets. If it gets out,
  make a new one on IFTTT and paste it over the old one.

### Without the page

In `config.toml`, set `enabled` and `key` under `[ifttt]`, or use `IFTTT_ENABLED` and
`IFTTT_KEY` in the compose file. There, give only the key, not the whole address.

## Telegram

Messages on your phone, without IFTTT: when the house goes on battery, when the charge falls to
30% and again at 15% in an outage, and when the grid has been back for 2 minutes.

1. In Telegram, open [BotFather](https://t.me/BotFather), send `/newbot`, and copy the token it gives you.
2. Open your new bot and send it any message. A bot cannot write to you first.
3. Find your chat ID: open `https://api.telegram.org/bot<TOKEN>/getUpdates` in a private browser
   window, with your token in place of `<TOKEN>`. It is the number after `"chat":{"id":`.
4. Open **System**, then **Settings**. Under **Telegram**, enter both, press **Save**, turn it on,
   and press **Send a test**.

It also tells you when an outage would go unnoticed: after 30 minutes without a clear reading, or
at once when the Base sign-in has ended. Another message follows when it is over. It cannot tell you
that the dashboard itself, or your internet, is down.

The [same limits](#good-to-know) as for IFTTT apply: it can take a polling interval, and the
internet has to stay up in the outage. **Keep the token private.** If it gets out, send `/revoke`
to BotFather and enter the new one. Use a bot of its own for this.

In `config.toml` the settings are `enabled`, `token` and `chat_id` under `[telegram]`.

## A public demo

`PUBLIC_DEMO=true` in the environment makes a copy that is safe for strangers to open:

- Made-up data only, whatever else is set. It never contacts Base, a charger, IFTTT or Telegram.
- Everything can be clicked, but no setting is saved. People can pause the pretend car, and that is
  undone after 5 minutes.
- It starts over every 12 hours, and links to the project at the top right.

**Never use it for your own dashboard, and never put your own dashboard on the internet.**

This project's own is at <https://base-power-dashboard-demo.onrender.com>.

[render.yaml](../render.yaml) sets one up on [Render](https://render.com), whose free plan is
enough. It sleeps after 15 minutes without visitors, and takes about a minute to wake. To make your
own, open `https://render.com/deploy?repo=` followed by the address of your copy on GitHub.

## Voltage band

`voltage_low` and `voltage_high` decide what counts as a voltage problem. The
defaults, 228 and 252, are 5% either side of 240 V.
