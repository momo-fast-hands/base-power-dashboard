# Security

- **There is no login on the dashboard.** Anyone on your network who can reach
  the port can see your energy use, bill and Wi-Fi name. Do not forward the port
  to the internet. For remote access use a VPN such as WireGuard or Tailscale. The one
  exception is a [public demo](CONFIGURATION.md#a-public-demo), which has nothing of yours.
- **`config/config.toml` is your Base login.** Anyone holding it can act as you
  with Base. It also holds your IFTTT key and charger password, if you use those. For
  Emporia and Wallbox that is the password of your account with them. The scripts keep it readable only by you, and git ignores
  everything in `config/` except the template.
- **Until you sign in, anyone on your network can**, with their own Base account. After that the page
  accepts no other login while yours works, and never another home. The page is told no more than
  whether a sign-in is needed, never the email or the login that is saved.
- **It cannot control the battery.** `providers/base.py` refuses any call that is
  not on its read-only list, and a test checks that.
- **It can control a car charger, if you allow it.** With control buttons on
  anyone on your network can press the buttons, as they already can on the
  charger's own page unless you set a password there. It is off by default.
  - The current can only be lowered. An OpenEVSE override can go past the
    charger's own limit, which protects the wiring, so the server reads that limit
    before every change and refuses anything above it.
  - Every change ends when the car is unplugged. On models other than OpenEVSE the dashboard
    sees to that itself, so it has to be running.
  - Other websites cannot press the buttons through your browser.
- **Anyone on your network can change what is on the Settings page**: the polling rate, the
  car charger and whether it can be controlled, and the IFTTT key. To prevent that for a
  setting, set it in the compose file, which locks it.
  - A saved password or key is never sent back to the page. It can only be replaced or
    removed.
  - Changing the charger's address or model removes its saved password, so it cannot be
    sent to another device or company.
- **Emporia and Wallbox chargers** are read by signing in to your account with them, over the
  internet. Nothing else is sent. The other models are read on your own network.
- **IFTTT** and Telegram are the only other places anything is sent to, besides Base and its sign-in
  service, and only if you turn them on. IFTTT gets the event name, the charge and the backup time. Anyone with
  your Webhooks key can set off your Applets, and so can anyone on your network with the
  test buttons. Think of that before an Applet unlocks or opens anything.
- **Telegram** gets the message texts, with the charge and backup time, if you turn it on. The bot token
  is in `config/config.toml` and is never sent back to the page. Anyone on your network can change
  who the messages go to, and send a test.
- Errors shown on the page never include addresses or tokens.
- When asking for help, share `/api/health` and the log, not `config/` or `data/`.
