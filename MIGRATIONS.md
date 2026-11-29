# Database migration notes

## Force-join slots

The force-join schema is created by the existing `Database` startup initialization in `database.py`. The migration uses `CREATE TABLE IF NOT EXISTS` and inserts missing slot rows 1–4 with `ON CONFLICT DO NOTHING`. It does not delete or rewrite player, inventory, economy, battle, or clan data. Slot numbers are constrained to the range 1–4.

No manual SQL, environment variable, or file edit is needed. On deployment, the bot's existing PostgreSQL connection must be available and the database role must retain its existing schema-creation/alter permissions. The startup migration was reviewed and exercised with a mocked database cursor, but was not run against the production database.

## Configure through Telegram

1. Make sure the bot has administrator status in the public or private channel/group. Telegram membership verification depends on that access.
2. Open a private chat with the bot and send `/admin`, then choose **Force Join Management** (or send `/admin forcejoin`).
3. Select one of the four slots and choose **Configure / Replace**. Send `@channel_username | https://t.me/join_link | Display name`, a numeric chat ID, or forward a channel post. Private channels require an HTTPS Telegram invite link; after forwarding/identifying a private channel, send the invite URL as prompted.
4. A saved slot starts disabled. Review the slot and enable it when ready. Enable/disable-all and slot clearing require a confirmation.

`/cancel` cancels an in-progress setup. Clearing a slot removes only that slot's settings. Disabling every slot leaves the configuration stored but stops membership checks.
