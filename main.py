import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format, *args):
        return

def start_health_server():
    port = int(os.getenv("PORT") or "8080")
    server = HTTPServer(("0.0.0.0", port), _HealthHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    


import os
import html
import sqlite3
from datetime import datetime, timezone
import aiohttp
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ChatJoinRequestHandler,
    ContextTypes,
)

# APNA NAYA TOKEN YAHAN DALO - PURANA WALA REVOKE KAR DO, LEAK HO GAYA HAI
BOT_TOKEN = "9204914240:AAGqlcTCfF4JQJ1UhVxSht58a1ww35q-A7I"

GAMESKINBO_INFO_URL = "https://api.gameskinbo.com/ff-info/get"
GAMESKINBO_API_KEY = "qPC7qm0qlgmAc8fjibeAIEmUq1b6HeK0Yu5aIE_xXgc"

PARAM_UID = "uid"

# ---------------- YAHAN APNA CONFIG DAALEIN ----------------
FORCE_CHANNEL_ID = -1004334558910
UPDATES_LINK = "https://t.me/zexon_Bot_updates"
SUPPORT_LINK = "https://t.me/URL_Uploadex_Robot"
ADMIN_IDS = {8562470788}
DB_PATH = "bot_users.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            full_name TEXT,
            first_seen TEXT,
            last_seen TEXT,
            queries INTEGER DEFAULT 0
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS join_requests (
            user_id INTEGER,
            chat_id INTEGER,
            requested_at TEXT,
            PRIMARY KEY (user_id, chat_id)
        )
        """
    )
    conn.commit()
    conn.close()

def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

def record_user(user, inc_query: bool = False):
    if not user:
        return
    ts = now_iso()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT queries FROM users WHERE user_id = ?", (user.id,))
    row = cur.fetchone()
    if row is None:
        cur.execute(
            """
            INSERT INTO users (user_id, username, full_name, first_seen, last_seen, queries)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user.id,
                user.username or "",
                user.full_name or "",
                ts,
                ts,
                1 if inc_query else 0,
            ),
        )
    else:
        new_q = row[0] + (1 if inc_query else 0)
        cur.execute(
            """
            UPDATE users
            SET username = ?, full_name = ?, last_seen = ?, queries = ?
            WHERE user_id = ?
            """,
            (user.username or "", user.full_name or "", ts, new_q, user.id),
        )
    conn.commit()
    conn.close()

def save_join_request(user_id: int, chat_id: int):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT OR REPLACE INTO join_requests (user_id, chat_id, requested_at)
        VALUES (?, ?, ?)
        """,
        (user_id, chat_id, now_iso()),
    )
    conn.commit()
    conn.close()

def has_pending_request(user_id: int, chat_id: int) -> bool:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT 1 FROM join_requests WHERE user_id = ? AND chat_id = ?",
        (user_id, chat_id),
    )
    ok = cur.fetchone() is not None
    conn.close()
    return ok

def get_stats() -> dict:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    total_users = cur.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    active_today = cur.execute(
        "SELECT COUNT(*) FROM users WHERE last_seen LIKE ?", (f"{today}%",)
    ).fetchone()[0]
    total_queries = cur.execute(
        "SELECT COALESCE(SUM(queries), 0) FROM users"
    ).fetchone()[0]
    recent = cur.execute(
        """
        SELECT user_id, username, full_name, queries
        FROM users
        ORDER BY last_seen DESC
        LIMIT 10
        """
    ).fetchall()
    conn.close()
    return {
        "total_users": total_users,
        "active_today": active_today,
        "total_queries": total_queries,
        "recent": recent,
    }

async def is_user_allowed(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if FORCE_CHANNEL_ID == 0 or user_id in ADMIN_IDS:
        return True
    try:
        member = await context.bot.get_chat_member(chat_id=FORCE_CHANNEL_ID, user_id=user_id)
        if member.status in ("member", "administrator", "creator"):
            return True
    except Exception:
        pass
    return has_pending_request(user_id, FORCE_CHANNEL_ID)

def welcome_buttons() -> InlineKeyboardMarkup:
    # Welcome post ke niche: Left Updates, Right Support
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("ᴜᴘᴅᴀᴛᴇꜱ 🔊", url=UPDATES_LINK, api_kwargs={"style": "success"}),
                InlineKeyboardButton("ꜱᴜᴘᴘᴏʀᴛ 💬", url=SUPPORT_LINK, api_kwargs={"style": "success"}),
            ]
        ]
    )

def join_buttons() -> InlineKeyboardMarkup:
    # Join request message ke niche: Upar Updates, Niche Check Joined
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("ᴜᴘᴅᴀᴛᴇꜱ 🔊", url=UPDATES_LINK, api_kwargs={"style": "success"})],
            [InlineKeyboardButton("ᴄʜᴇᴄᴋ ᴊᴏɪɴᴇᴅ ✅", callback_data="check_join", api_kwargs={"style": "success"})],
        ]
    )

async def check_join_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.from_user:
        return
    ok = await is_user_allowed(query.from_user.id, context)
    if ok:
        await query.answer("Joined verified Now /info <uid> continue.", show_alert=True)
        try:
            await query.message.edit_text(
                "<blockquote><b>✅ ᴊᴏɪɴ ᴠᴇʀɪꜰɪᴇᴅ!</b></blockquote>\n"
                "<blockquote>Now you can use <code>/info &lt;uid&gt;</code> continue.</blockquote>",
                parse_mode=ParseMode.HTML,
            )
        except Exception:
            pass
    else:
        await query.answer(
            "Please First Join my update channel the continue ❌",
            show_alert=True,
        )

async def on_join_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    req = update.chat_join_request
    if not req:
        return
    save_join_request(req.from_user.id, req.chat.id)
    record_user(req.from_user, inc_query=False)
    try:
        await context.bot.send_message(
            chat_id=req.from_user.id,
            text=(
                "<blockquote><b>ᴛʜᴀɴᴋꜱ ꜰᴏʀ ᴊᴏɪɴɪɴɢ ᴍʏ ᴄʜᴀɴɴᴇʟ ɴᴏᴡ ᴄᴏɴᴛɪɴᴜᴇ</b></blockquote>\n"
                "<blockquote>Ab aap <code>/info &lt;uid&gt;</code> use kar sakte hain.</blockquote>"
            ),
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        pass

def format_ts(ts_val) -> str:
    try:
        ts = int(str(ts_val).strip())
        if ts <= 0:
            return "-"
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    except Exception:
        return str(ts_val) if ts_val else "-"

def clean_enum(val, prefix: str) -> str:
    if not val:
        return "-"
    s = str(val)
    return s.replace(prefix, "").replace("_", " ").strip() or s

def extract_account_info(payload: dict) -> dict:
    root = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    acc = root.get("AccountInfo") if isinstance(root.get("AccountInfo"), dict) else root
    prof = root.get("AccountProfileInfo") if isinstance(root.get("AccountProfileInfo"), dict) else {}
    equipped = root.get("EquippedItemsInfo") if isinstance(root.get("EquippedItemsInfo"), dict) else {}
    social = root.get("SocialInfo") if isinstance(root.get("SocialInfo"), dict) else {}
    pet = root.get("PetInfo") if isinstance(root.get("PetInfo"), dict) else {}
    credit = root.get("CreditScoreInfo") if isinstance(root.get("CreditScoreInfo"), dict) else {}
    guild = root.get("GuildInfo") if isinstance(root.get("GuildInfo"), dict) else {}

    weapons = equipped.get("EquippedWeapon") or []
    outfits = equipped.get("EquippedOutfit") or []
    skills = equipped.get("EquippedSkills") or []

    return {
        "name": acc.get("AccountName") or "Unknown",
        "level": acc.get("AccountLevel", "-"),
        "exp": acc.get("AccountEXP", "-"),
        "region": acc.get("AccountRegion", "-"),
        "prime": acc.get("PrimeLevel", "-"),
        "likes": acc.get("AccountLikes", "-"),
        "last_login": format_ts(acc.get("AccountLastLogin")),
        "created": format_ts(acc.get("AccountCreateTime")),
        "season": acc.get("AccountSeasonId", "-"),
        "version": root.get("ReleaseVersion", "-"),
        "account_type": root.get("AccountType", "-"),
        "br_rank": prof.get("BrMaxRank", "-"),
        "br_points": prof.get("BrRankPoint", "-"),
        "cs_rank": prof.get("CsMaxRank", "-"),
        "cs_points": prof.get("CsRankPoint", "-"),
        "show_br": prof.get("ShowBrRank", "-"),
        "show_cs": prof.get("ShowCsRank", "-"),
        "title": prof.get("Title", "-"),
        "avatar_id": equipped.get("EquippedAvatarId", "-"),
        "banner_id": equipped.get("EquippedBannerId", "-"),
        "bp_badges": equipped.get("EquippedBPBadges", "-"),
        "bp_id": equipped.get("EquippedBPID", "-"),
        "weapons": ", ".join(str(x) for x in weapons) if weapons else "-",
        "outfits_count": len(outfits) if isinstance(outfits, list) else 0,
        "skills_count": len(skills) if isinstance(skills, list) else 0,
        "social_id": social.get("accountId", "-"),
        "gender": clean_enum(social.get("gender"), "Gender_"),
        "language": clean_enum(social.get("language"), "Language_"),
        "rank_show": clean_enum(social.get("rankShow"), "RankShow_"),
        "signature": social.get("signature") or "-",
        "pet_id": pet.get("id", "-"),
        "pet_level": pet.get("level", "-"),
        "pet_exp": pet.get("exp", "-"),
        "pet_selected": pet.get("isSelected", "-"),
        "pet_skin": pet.get("skinId", "-"),
        "pet_skill": pet.get("selectedSkillId", "-"),
        "credit_score": credit.get("creditScore", "-"),
        "credit_reward": clean_enum(credit.get("rewardState"), "REWARD_STATE_"),
        "credit_end": format_ts(credit.get("periodicSummaryEndTime")),
        "guild_name": guild.get("GuildName") or "-",
        "guild_id": guild.get("GuildID") or "-",
        "guild_level": guild.get("GuildLevel", "-"),
        "guild_members": f"{guild.get('GuildMember', '-')}/{guild.get('GuildCapacity', '-')}" if guild else "-",
        "guild_owner": guild.get("GuildOwner") or "-",
    }

async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.effective_user:
        return
    record_user(update.effective_user, inc_query=False)
    user_name = update.effective_user.first_name or "Dear"
    text = (
        f"<i>Hey Dear, {html.escape(user_name)}</i>\n"
        "<blockquote>ᴡᴇʟᴄᴏᴍᴇ ꜰʀᴇᴇ ꜰɪʀᴇ ᴘʟᴀʏᴇʀ ɪɴꜰᴏ ʙᴏᴛ</blockquote>\n"
        "<blockquote>ᴡᴇ ᴄᴀɴ ɢᴇɴᴇʀᴀᴛᴇ ʏᴏᴜʀ ꜰʀᴇᴇ ꜰɪʀᴇ ᴜɪᴅ ɪɴꜰᴏ ꜰʀᴏᴍ ɢᴀʀᴇɴᴀ ꜱᴇʀᴠᴇʀ ᴊᴜꜱᴛ ᴜꜱᴇ ᴄᴏᴍᴍᴀɴᴅ ᴛʜᴀᴛ ꜱɪᴅᴇ ʏᴏᴜʀ ᴜɪᴅ ꜱᴇɴᴅ ɪ ᴀᴍ ɢɪᴠᴇ ʏᴏᴜʀ ꜰꜰ ᴀᴄᴄᴏᴜɴᴛ ᴅᴇᴛᴀɪʟꜱ ɪɴꜱᴛᴀɴᴛʟʏ.</blockquote>\n"
        "<blockquote>ᴜꜱᴇ ᴛʜɪꜱ ᴄᴏᴍᴍᴀɴᴅ : <code>/info &lt;uid&gt;</code></blockquote>\n"
        "<blockquote>ꜱᴇᴇ ᴛʜɪꜱ ᴇxᴀᴍᴘʟᴇ : <code>/info 1234567890</code></blockquote>\n"
        "<blockquote>ɪꜰ ʏᴏᴜ ᴡᴀɴᴛ ᴛᴏ ɢᴇᴛ ʏᴏᴜʀ ᴀᴄᴄᴏᴜɴᴛ ʜɪꜱᴛᴏʀʏ ᴊᴜꜱᴛ ꜱᴇɴᴅ ᴍᴇ ᴜɪᴅ ʙʏ ᴄᴏᴍᴍᴀɴᴅ</blockquote>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
    )
    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=welcome_buttons(),
        reply_to_message_id=update.message.message_id,
    )

async def info_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.effective_user:
        return

    user = update.effective_user
    record_user(user, inc_query=True)

    if not await is_user_allowed(user.id, context):
        await update.message.reply_text(
            "<blockquote><b>🔒 CHANNEL REQUIRED</b></blockquote>\n"
            "<blockquote>Pehle channel join karein ya join request bhejein, phir <b>Check Joined</b> dabayein.</blockquote>",
            parse_mode=ParseMode.HTML,
            reply_markup=join_buttons(),
            reply_to_message_id=update.message.message_id,
        )
        return

    if not context.args:
        await update.message.reply_text(
            "<blockquote>Usage: <code>/info 14567700394</code></blockquote>",
            parse_mode=ParseMode.HTML,
            reply_to_message_id=update.message.message_id,
        )
        return

    uid = str(context.args[0]).strip()
    params = {PARAM_UID: uid}
    headers = {
        "Accept": "application/json",
        "x-api-key": str(GAMESKINBO_API_KEY).strip(),
    }

    wait_msg = await update.message.reply_text(
        "<blockquote><b><i>𝙿ʟᴇᴀꜱᴇ ᴡᴀɪᴛ ɢᴇɴᴇʀᴀᴛɪɴɢ...</i></b></blockquote>",
        parse_mode=ParseMode.HTML,
        reply_to_message_id=update.message.message_id,
    )

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                GAMESKINBO_INFO_URL,
                params=params,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=25),
            ) as resp:
                status = resp.status
                data = await resp.json(content_type=None)

        if status != 200 or not isinstance(data, dict):
            await wait_msg.edit_text(
                f"<blockquote>❌ API error (HTTP {status}).</blockquote>",
                parse_mode=ParseMode.HTML,
            )
            return

        info = extract_account_info(data)
        reply = (
            "<blockquote><b>𝙲ᴏɴɢʀᴀᴛᴜʟᴀᴛɪᴏɴꜱ ʏᴏᴜʀ ɪᴅ ʜɪꜱᴛᴏʀʏ ⚘</b></blockquote>\n"
            f"<blockquote><b>Name :</b> {html.escape(str(info['name']))}\n"
            f"<b>UID :</b> <code>{html.escape(uid)}</code>\n"
            f"<b>Region :</b> {html.escape(str(info['region']))}\n"
            f"<b>Max Level :</b> {html.escape(str(info['level']))}\n"
            f"<b>Full EXP :</b> {html.escape(str(info['exp']))}\n"
            f"<b>Total Likes :</b> {html.escape(str(info['likes']))}\n"
            f"<b>Prime Level :</b> {html.escape(str(info['prime']))}\n"
            f"<b>Season ID :</b> {html.escape(str(info['season']))}\n"
            f"<b>Version :</b> {html.escape(str(info['version']))}\n"
            f"<b>Account Type :</b> {html.escape(str(info['account_type']))}\n"
            f"<b>Created :</b> {html.escape(str(info['created']))}\n"
            f"<b>Last Login :</b> {html.escape(str(info['last_login']))}</blockquote>\n"
            f"<blockquote><b>BR Max Rank :</b> {html.escape(str(info['br_rank']))} ({html.escape(str(info['br_points']))} pts)\n"
            f"<b>CS Max Rank :</b> {html.escape(str(info['cs_rank']))} ({html.escape(str(info['cs_points']))} pts)\n"
            f"<b>Show BR/CS :</b> {html.escape(str(info['show_br']))} / {html.escape(str(info['show_cs']))}\n"
            f"<b>Title :</b> <code>{html.escape(str(info['title']))}</code></blockquote>\n"
            f"<blockquote><b>Gender :</b> {html.escape(str(info['gender']))}\n"
            f"<b>Language :</b> {html.escape(str(info['language']))}\n"
            f"<b>Rank Show :</b> {html.escape(str(info['rank_show']))}\n"
            f"<b>Bio :</b> {html.escape(str(info['signature']))}</blockquote>\n"
            f"<blockquote><b>Pet ID :</b> <code>{html.escape(str(info['pet_id']))}</code> (Lv.{html.escape(str(info['pet_level']))}, EXP:{html.escape(str(info['pet_exp']))})\n"
            f"<b>Pet Selected :</b> {html.escape(str(info['pet_selected']))}\n"
            f"<b>Pet Skin :</b> <code>{html.escape(str(info['pet_skin']))}</code>\n"
            f"<b>Pet Skill :</b> <code>{html.escape(str(info['pet_skill']))}</code></blockquote>\n"
            f"<blockquote><b>Credit Score :</b> {html.escape(str(info['credit_score']))} ({html.escape(str(info['credit_reward']))})\n"
            f"<b>Credit End :</b> {html.escape(str(info['credit_end']))}</blockquote>\n"
            f"<blockquote><b>Guild Name :</b> {html.escape(str(info['guild_name']))}\n"
            f"<b>Guild ID :</b> <code>{html.escape(str(info['guild_id']))}</code>\n"
            f"<b>Guild Level :</b> {html.escape(str(info['guild_level']))}\n"
            f"<b>Guild Members :</b> {html.escape(str(info['guild_members']))}\n"
            f"<b>Guild Owner :</b> <code>{html.escape(str(info['guild_owner']))}</code></blockquote>\n"
            f"<blockquote><b>Avatar :</b> <code>{html.escape(str(info['avatar_id']))}</code>\n"
            f"<b>Banner :</b> <code>{html.escape(str(info['banner_id']))}</code>\n"
            f"<b>BP Badges :</b> {html.escape(str(info['bp_badges']))}\n"
            f"<b>BP ID :</b> <code>{html.escape(str(info['bp_id']))}</code>\n"
            f"<b>Weapons :</b> <code>{html.escape(str(info['weapons']))}</code>\n"
            f"<b>Outfits :</b> {html.escape(str(info['outfits_count']))} | <b>Skills :</b> {html.escape(str(info['skills_count']))}</blockquote>\n"
            "━━━━━━━━━━━━━━━━━━━━━━━\n"
            "<blockquote><b>𝐏ᴏᴡᴇʀᴇᴅ : @FF_Playex_info_Bot</b></blockquote>"
        )
        await wait_msg.edit_text(reply, parse_mode=ParseMode.HTML)
    except Exception as exc:
        await wait_msg.edit_text(
            f"<blockquote>❌ Error: <code>{html.escape(str(exc))}</code></blockquote>",
            parse_mode=ParseMode.HTML,
        )

async def status_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.effective_user:
        return
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text(
            "<blockquote>ᴛʜɪꜱ ᴄᴏᴍᴍᴀɴᴅ ᴏɴʟʏ ꜰᴏʀ ᴏᴡɴᴇʀ ❌.</blockquote>",
            parse_mode=ParseMode.HTML,
            reply_to_message_id=update.message.message_id,
        )
        return

    st = get_stats()
    lines = []
    for uid, uname, fname, q in st["recent"]:
        tag = f"@{uname}" if uname else (fname or "User")
        lines.append(f"• <code>{uid}</code> — {html.escape(tag)} ({q}x)")

    recent_block = "\n".join(lines) if lines else "No users yet."
    reply = (
        "<blockquote><b>📊 BOT USERS STATUS</b></blockquote>\n"
        f"<blockquote><b>Total Users:</b> {st['total_users']}\n"
        f"<b>Active Today:</b> {st['active_today']}\n"
        f"<b>Total /info Calls:</b> {st['total_queries']}</blockquote>\n"
        f"<blockquote><b>Recent Users:</b>\n{recent_block}</blockquote>"
    )
    await update.message.reply_text(
        reply,
        parse_mode=ParseMode.HTML,
        reply_to_message_id=update.message.message_id,
    )

def main():
    init_db()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(ChatJoinRequestHandler(on_join_request))
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("info", info_cmd))
    app.add_handler(CommandHandler("status", status_cmd))
    app.add_handler(CallbackQueryHandler(check_join_cb, pattern="^check_join$"))
    app.run_polling(drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
