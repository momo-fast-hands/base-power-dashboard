# Operations

## Is it working?

The System page shows each data source, when it last answered, and the error if
it did not. The same information is at `/api/health`. For the log:

```bash
docker logs --tail 50 base-power-dashboard
```

| You see | It means |
|---|---|
| The Base sign-in has ended | Press **Sign in again** at the top right of any page |
| Could not reach Base over the internet | Your internet or Base is down. It keeps trying, every few minutes |
| Base answered with HTTP 4xx or 5xx | A fault at Base, or they changed the service. It waits longer after each try, up to about 20 minutes |
| Lost contact with the dashboard server | The browser cannot reach the container |
| Could not reach the charger, or it did not answer in time | It has no power or Wi-Fi, or its address changed. Check the address under System, then Settings |
| What answers at that address is not ... | Another device has that address, or it is another model. Find the charger's address, and reserve it in your router |
| Emporia or Wallbox did not accept the email and password | Type them again under System, then Settings. It tries again after longer and longer waits, up to about an hour |
| This Wallbox account may not control that charger | Make the account an admin of the charger in Wallbox's app or website |
| This account has several chargers | Copy the serial number of the one to watch from the message, and save it under System, then Settings |
| IFTTT did not accept the key | Copy the key again from IFTTT's Webhooks page. IFTTT messages are shown under System, then Settings |
| Could not reach IFTTT, or it did not answer in time | Your internet or IFTTT is down. It tries again while the message is still true |
| IFTTT says too many messages were sent | Your IFTTT plan's limit. Check your account there |
| An IFTTT test was sent, but nothing happened | The event name in the Applet is different. See [Test it](CONFIGURATION.md#4-test-it) |
| No new reading for ... | The battery has stopped reporting to Base |

## Backup

```bash
./scripts/stop.sh
tar czf ../base-power-backup.tgz config data
./scripts/start.sh
```

On other systems, stop the container, copy the `config` and `data` folders, and start it.

If Docker keeps the files and there are no folders to copy, this puts a copy in the folder
you are in:

```bash
docker stop base-power-dashboard
docker cp base-power-dashboard:/app/config ./backup-config
docker cp base-power-dashboard:/app/data ./backup-data
docker start base-power-dashboard
```

To put it back, stop the container, run these, and start it:

```bash
docker cp ./backup-config/. base-power-dashboard:/app/config
docker cp ./backup-data/. base-power-dashboard:/app/data
```

A backup contains your login. Keep it private.

### Every night

On Linux or a Mac, `scripts/backup.sh` saves the history while the dashboard runs, to
`~/base-power-backups`, and removes copies older than 30 days. Set `BACKUP_DIR` or `KEEP_DAYS` to
change that. To run it at 3:30 every night, add this line with `crontab -e`:

```text
30 3 * * * $HOME/base-power-dashboard/scripts/backup.sh >> $HOME/base-power-backup.log 2>&1
```

It holds no login, but it does show when the house is busy and when it is not, so keep it private. A copy
on the same disk does not help when that disk fails, so copy the folder to another computer too.

To put one back, with the name of the one you want:

```bash
docker stop base-power-dashboard
mv data/base-power.db data/base-power.before-restore.db
gunzip -c ~/base-power-backups/base-power-DATE.db.gz > data/base-power.db
docker start base-power-dashboard
```

## Update

See [UPDATING.md](UPDATING.md). Settings and history are kept.

## Storage

Minute-by-minute detail older than `history_retention_days` is deleted. Hourly
totals, daily totals and events are kept forever. The System page shows the size
of the database.
