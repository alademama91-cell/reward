# VIP Rewards Telegram Bot

A loyalty bot: daily check-in with streaks, referral link, lifetime-points tiers (Bronze, Silver, Gold, VIP), a rewards shop and a leaderboard.

## Customize
- Rewards: edit `rewards.json` (id, name, cost in points).
- Point values and tier thresholds: constants at the top of `bot.py`.

## Run locally
```bash
pip install -r requirements.txt
export BOT_TOKEN=your_token
export ADMIN_IDS=your_telegram_id
python bot.py
```

## Deploy (GitHub + Railway)
1. Create a bot with @BotFather and copy the token.
2. Push this folder to GitHub.
3. Railway: New Project -> Deploy from GitHub repo.
4. Variables: `BOT_TOKEN`, `ADMIN_IDS`, `DB_PATH=/data/bot.db`.
5. Add a Volume to the service and mount it at `/data`. Without it, the SQLite database is wiped on every redeploy.
6. Deploy and check the logs for "Bot started".

Run only one instance (long polling).

## Admin commands
- `/addpoints <user_id> <amount>` - grant or remove points
- `/stats` - user and redemption counts
Redemption requests are sent to every ID in `ADMIN_IDS`.

## BotFather setup
- `/setdescription` and `/setabouttext`: paste your texts
- `/setcommands`:
  ```
  start - Open the VIP menu
  help - How the rewards work
  ```
