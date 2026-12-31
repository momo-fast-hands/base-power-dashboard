# Architecture

One Python process: a collector that polls Base, a SQLite file, and a web server
for the JSON and the pages. The pages are plain JavaScript with no build step
and load nothing from the internet.

```text
Base cloud -> providers/base.py -> collector.py -> database.py -> reports.py -> main.py -> browser
                                      |
                                      +-> ev_guard.py -> car charger
                                      +-> ifttt.py -> IFTTT
                                      +-> telegram.py -> Telegram
```

| File | Job |
|---|---|
| `providers/base.py` | The only code that knows Base's formats. Has an allowlist of read-only calls |
| `providers/mock.py` | Demo data, stored separately in `data/demo.db` |
| `collector.py` | Polls Base and the charger on separate clocks, so one failing does not stop the others |
| `database.py` | Storage, and `IncidentTracker`, which turns readings into incidents |
| `reports.py` | Every number the pages show |
| `battery.py` | Battery size and charge estimate |
| `pace.py` | How often to ask Base, and how long to wait after a failure |
| `chargers/` | One file per charger model, a pretend one for the demo, and `base.py`, what they share. [Adding one](CHARGERS.md#adding-a-model) |
| `ev.py` | Car readings, energy per hour, charges and charger events |
| `ev_guard.py` | Pauses the car while the house is on battery |
| `ifttt.py` | Tells IFTTT when the house goes on battery and back |
| `telegram.py` | The same by Telegram, plus a low charge. Shares the logic in `ifttt.py` |
| `auth.py` | Base's sign-in service: the emailed code, and renewing the login |
| `sign_in.py` | The steps of signing in on the page. `login.py` is the same in a terminal |
| `settings.py` | What the Settings page may change, and what it may see |
| `static/js/` | `app.js` routing, `pages.js` pages, `signin.js` the first page, `chart.js` charts, `ui.js` helpers |

## What is polled

| Source | Every | Contents |
|---|---|---|
| live | 60 s while someone is watching or the grid is down, else 240 s | Power, backup time, state, grid voltage |
| usage | 15 min | Hourly energy and cost, quarter-hour power, grid support |
| details | 6 h | Daily totals for a month, bill, plan, hardware, Wi-Fi |
| charger | 20 to 90 s, by model | Power, energy, temperature, state |

On first run that gives 24 hours of power and about a month of daily totals.
Voltage, battery power and outages are known only from the first run onward.

### Going easy on Base

Many homes may run this, and each live reading is about three requests: power, voltage
and a login renewal. So `pace.py` decides how often to ask.

- A page asks this server for news every 20 seconds while its screen is on. That counts
  as watching. A page in slow mode sends a cookie and does not count.
- When someone starts watching, a reading that is already due by the active rate is
  taken at once.
- An outage uses the active rate until 10 minutes after the grid is back.
- After a failure the wait doubles each time, up to 15 minutes, with a random part so
  that homes do not all return together. Opening a page does not shorten it. A lost
  internet connection is retried within 3 minutes, as that costs Base nothing.
- 240 seconds is not arbitrary. Base returns the last 5 minutes of voltage, so readings
  up to that far apart still see every sample.

Do not poll faster without a good reason.

### Signing in

The page gets a random name for the sign-in under way, never a token. Once it is done the login is
saved and `__main__.py` starts the whole app over with it, inside the same process. So it does not
depend on Docker restarting anything. The page sees that `started` in `/api/health` has changed, and
reloads.

### Telling IFTTT

After each reading `ifttt.py` compares the grid state with what IFTTT was last told.

- Down, and it was not told: `base_on_battery` at once.
- Up for 2 minutes, and it was last told battery: `base_on_grid`.
- Unknown: nothing.

It is a `POST` to `maker.ifttt.com/trigger/EVENT/with/key/KEY`, with `value1` to `value3`
as JSON. A failure is tried again after 60 seconds, doubling to 15 minutes. A refused key
waits the full 15 minutes. IFTTT accepts any event name, so success only means the key is
right. A test does not change what it was last told.

## What is stored

| Table | One row per | Kept |
|---|---|---|
| `readings` | live poll | `history_retention_days` |
| `quarters` | 15 minutes, from Base | `history_retention_days` |
| `hours`, `days` | hour, local day | forever |
| `incidents` | incident, with start, end and worst value | forever |
| `kv` | bill, hardware and Wi-Fi facts, the charger's pause, what IFTTT was last told | latest only |
| `ev_readings` | charger poll | `history_retention_days` |
| `ev_hours`, `ev_sessions`, `ev_events` | hour, charge, event | forever |

Times are Unix seconds. Days are split at midnight in the home's time zone. The
charge estimate is never stored, so correcting the battery size corrects history.

## Rules worth keeping

- A pause made from here must not outlast the car. Where the charger does not see to that,
  `ev_guard.py` remembers the pause and ends it, also after a restart.
- Charger states are stored as OpenEVSE's numbers, whatever the model. Each file in
  `chargers/` turns its own into those.
- The container must work with nothing but two empty folders. It makes its own config,
  and stops with a plain message if it cannot write. Scripts are only a convenience.
- Settings changed on the page take effect without a restart. The charger, its history and
  the reports are replaced as whole objects, so a request under way keeps the old ones.
- What IFTTT was last told is stored, and compared with how things are at each reading. So
  a restart in an outage neither repeats a message nor loses one.
- The database does not use WAL mode. That needs shared memory, which folders shared
  from Windows, a Mac or a network drive may not support.
- Missing is not zero, except inside `powerFlow`, where Base leaves out zeros.
- An unknown state never opens or closes an outage. Only a definite one does.
- Nothing is assumed about a gap between readings longer than 11 minutes.
- An outage is one incident in the database and two entries in the log:
  "Switched to battery" and "Back on grid power".
- Base's totals are never changed. The car's share is taken out of them when
  shown, so turning the charger off in the settings gives the plain totals back.
- The two meters disagree a little (OpenEVSE assumes 240 V unless told), so the
  car's share is capped at the total, and small errors land in "House".
- Car energy comes from the charger's lifetime counter, so a missed poll loses
  nothing. A model without one is counted from the energy of each charge. After a long gap it is spread evenly over the hours missed.
- A charge lasts from plugging in to unplugging, however often it pauses or the
  charger loses power in between.
- If the dashboard itself was off for 15 minutes or more, that is logged,
  because events may be missing.
- Switch times are accurate to the polling rate. An outage shorter than the gap
  between two polls can be missed.
