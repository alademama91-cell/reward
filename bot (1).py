import json
import logging
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO
)
log = logging.getLogger("vipbot")

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x}
DB_PATH = os.getenv("DB_PATH", "data/bot.db")

# Tunable program rules
DAILY_BASE = 10
STREAK_STEP = 5          # extra points per streak day
STREAK_CAP = 6           # max extra days counted
REFERRAL_BONUS = 50      # for the inviter
WELCOME_BONUS = 20       # for the invited user
TIERS = [("🥉 Bronze", 0), ("🥈 Silver", 200), ("🥇 Gold", 1000), ("💎 VIP", 3000)]

REWARDS = json.loads((Path(__file__).parent / "rewards.json").read_text(encoding="utf-8"))

Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
db.executescript(
    """
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        first_name TEXT,
        points INTEGER NOT NULL DEFAULT 0,
        lifetime INTEGER NOT NULL DEFAULT 0,
        streak INTEGER NOT NULL DEFAULT 0,
        last_checkin TEXT,
        referred_by INTEGER,
        referrals INTEGER NOT NULL DEFAULT 0,
        joined TEXT
    );
    CREATE TABLE IF NOT EXISTS redemptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        reward_id TEXT,
        cost INTEGER,
        created TEXT
    );
    """
)
db.commit()


# ---------- helpers ----------
def today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def get_user(uid: int):
    return db.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone()


def add_points(uid: int, amount: int) -> None:
    db.execute(
        "UPDATE users SET points=points+?, lifetime=lifetime+? WHERE user_id=?",
        (amount, max(amount, 0), uid),
    )
    db.commit()


def tier_info(lifetime: int):
    current = TIERS[0]
    nxt = None
    for i, (name, need) in enumerate(TIERS):
        if lifetime >= need:
            current = (name, need)
            nxt = TIERS[i + 1] if i + 1 < len(TIERS) else None
    return current, nxt


def register(user, referrer_id: int | None):
    """Create the user if new. Returns (row, is_new)."""
    row = get_user(user.id)
    if row:
        return row, False
    valid_ref = None
    if referrer_id and referrer_id != user.id and get_user(referrer_id):
        valid_ref = referrer_id
    db.execute(
        "INSERT INTO users (user_id, username, first_name, referred_by, joined) "
        "VALUES (?,?,?,?,?)",
        (user.id, user.username, user.first_name, valid_ref, today()),
    )
    db.commit()
    add_points(user.id, WELCOME_BONUS)
    if valid_ref:
        add_points(valid_ref, REFERRAL_BONUS)
        db.execute("UPDATE users SET referrals=referrals+1 WHERE user_id=?", (valid_ref,))
        db.commit()
    return get_user(user.id), True


def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✅ Daily Check-in", callback_data="checkin")],
            [
                InlineKeyboardButton("👤 My Profile", callback_data="profile"),
                InlineKeyboardButton("🎁 Rewards", callback_data="rewards"),
            ],
            [
                InlineKeyboardButton("👥 Invite Friends", callback_data="invite"),
                InlineKeyboardButton("🏆 Leaderboard", callback_data="top"),
            ],
        ]
    )


def back_row() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Menu", callback_data="home")]])


HOME_TEXT = "🌟 <b>VIP Rewards Club</b>\n\nCheck in daily, invite friends and unlock perks. Choose an option:"


# ---------- commands ----------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    ref = None
    if context.args and context.args[0].startswith("ref_"):
        try:
            ref = int(context.args[0][4:])
        except ValueError:
            pass
    row, is_new = register(user, ref)
    text = HOME_TEXT
    if is_new:
        text = f"🎉 Welcome, {escape(user.first_name or 'friend')}! You got <b>{WELCOME_BONUS}</b> bonus points.\n\n" + HOME_TEXT
        if row["referred_by"]:
            try:
                await context.bot.send_message(
                    row["referred_by"],
                    f"👥 A friend joined with your link! +{REFERRAL_BONUS} points.",
                )
            except Exception:
                pass
    await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=main_menu())


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "How it works:\n"
        "• Check in daily to earn points (streaks earn more)\n"
        "• Invite friends with your personal link\n"
        "• Spend points in the Rewards shop\n"
        "• Lifetime points raise your tier: Bronze, Silver, Gold, VIP\n\n"
        "Use /start to open the menu."
    )


async def addpoints(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user.id not in ADMIN_IDS:
        return
    try:
        uid, amount = int(context.args[0]), int(context.args[1])
    except (IndexError, ValueError):
        await update.message.reply_text("Usage: /addpoints <user_id> <amount>")
        return
    if not get_user(uid):
        await update.message.reply_text("User not found.")
        return
    add_points(uid, amount)
    await update.message.reply_text(f"Done. User {uid} now has {get_user(uid)['points']} points.")
    try:
        await context.bot.send_message(uid, f"🎁 You received {amount} bonus points!")
    except Exception:
        pass


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user.id not in ADMIN_IDS:
        return
    users = db.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]
    reds = db.execute("SELECT COUNT(*) c FROM redemptions").fetchone()["c"]
    await update.message.reply_text(f"Users: {users}\nRedemptions: {reds}")


# ---------- button handler ----------
async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    user = q.from_user
    row, _ = register(user, None)
    action, _, arg = q.data.partition(":")

    async def show(text: str, markup=None):
        await q.edit_message_text(
            text, parse_mode=ParseMode.HTML, reply_markup=markup or back_row()
        )

    if action == "home":
        await show(HOME_TEXT, main_menu())

    elif action == "checkin":
        t = today()
        if row["last_checkin"] == t:
            await show("✅ You already checked in today. Come back tomorrow!")
            return
        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
        streak = row["streak"] + 1 if row["last_checkin"] == yesterday else 1
        earned = DAILY_BASE + min(streak - 1, STREAK_CAP) * STREAK_STEP
        db.execute(
            "UPDATE users SET streak=?, last_checkin=? WHERE user_id=?", (streak, t, user.id)
        )
        add_points(user.id, earned)
        await show(
            f"✅ Checked in! <b>+{earned}</b> points\n🔥 Streak: <b>{streak}</b> day(s)\n"
            f"💰 Balance: <b>{get_user(user.id)['points']}</b>"
        )

    elif action == "profile":
        (tier, _), nxt = tier_info(row["lifetime"])
        nxt_line = (
            f"\nNext tier: {nxt[0]} at {nxt[1]} lifetime points ({nxt[1] - row['lifetime']} to go)"
            if nxt
            else "\nYou have reached the top tier! 👑"
        )
        await show(
            f"👤 <b>{escape(user.first_name or 'Member')}</b>\n"
            f"Tier: <b>{tier}</b>\n"
            f"Points: <b>{row['points']}</b>\n"
            f"Lifetime points: {row['lifetime']}\n"
            f"Streak: {row['streak']} day(s)\n"
            f"Friends invited: {row['referrals']}{nxt_line}"
        )

    elif action == "invite":
        link = f"https://t.me/{context.bot.username}?start=ref_{user.id}"
        await show(
            f"👥 <b>Invite friends</b>\n\nYou get <b>{REFERRAL_BONUS}</b> points for every friend "
            f"who joins, and they get <b>{WELCOME_BONUS}</b> too.\n\nYour link:\n{link}"
        )

    elif action == "rewards":
        buttons = [
            [InlineKeyboardButton(f"{r['name']} — {r['cost']} pts", callback_data=f"redeem:{r['id']}")]
            for r in REWARDS
        ]
        buttons.append([InlineKeyboardButton("⬅️ Menu", callback_data="home")])
        await show(
            f"🎁 <b>Rewards shop</b>\nYour balance: <b>{row['points']}</b> points\n\nTap a reward to redeem:",
            InlineKeyboardMarkup(buttons),
        )

    elif action == "redeem":
        reward = next((r for r in REWARDS if r["id"] == arg), None)
        if not reward:
            return
        cur = db.execute(
            "UPDATE users SET points=points-? WHERE user_id=? AND points>=?",
            (reward["cost"], user.id, reward["cost"]),
        )
        if cur.rowcount == 0:
            db.commit()
            await show(f"Not enough points for <b>{escape(reward['name'])}</b> yet. Keep checking in!")
            return
        db.execute(
            "INSERT INTO redemptions (user_id, reward_id, cost, created) VALUES (?,?,?,?)",
            (user.id, reward["id"], reward["cost"], today()),
        )
        db.commit()
        await show(
            f"🎉 Redeemed <b>{escape(reward['name'])}</b>!\nOur team will contact you shortly."
        )
        handle = f"@{user.username}" if user.username else f"id {user.id}"
        for admin in ADMIN_IDS:
            try:
                await context.bot.send_message(
                    admin, f"🎁 Redemption: {reward['name']} by {handle} (id {user.id})"
                )
            except Exception:
                pass

    elif action == "top":
        rows = db.execute(
            "SELECT first_name, lifetime FROM users ORDER BY lifetime DESC LIMIT 10"
        ).fetchall()
        medals = ["🥇", "🥈", "🥉"]
        lines = [
            f"{medals[i] if i < 3 else str(i + 1) + '.'} {escape(r['first_name'] or 'Member')} — {r['lifetime']}"
            for i, r in enumerate(rows)
        ]
        await show("🏆 <b>Top members</b>\n\n" + "\n".join(lines))


def main() -> None:
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("addpoints", addpoints))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CallbackQueryHandler(on_button))
    log.info("Bot started")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
