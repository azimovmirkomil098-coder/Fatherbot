"""
BotForge — pulli bot-konstruktor (aiogram 3)

Shablonlar : SMM, Kino, Anime, Premium/Stars
Mijoz      : bot yaratadi (pullik), dizaynini (matn/tugmalar) oʻzi sozlaydi
Admin      : narxlar, rekvizit, aloqa, statistika, broadcast, balans, botlarni boshqarish

O'rnatish  : pip install aiogram
Ishga tushirish:
    export BOT_TOKEN="asosiy_bot_tokeni"
    export ADMIN_IDS="123456789,987654321"     # sizning Telegram ID'ingiz
    python botforge_bot.py
"""
import asyncio
import json
import logging
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (BufferedInputFile, CallbackQuery, KeyboardButton, Message,
                           ReplyKeyboardMarkup)
from aiogram.utils.keyboard import InlineKeyboardBuilder

MAIN_TOKEN = os.getenv("BOT_TOKEN", "")
ADMINS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}

# ============================================================ MA'LUMOTLAR BAZASI
DB_PATH = os.getenv("DB_PATH", "botforge.db")  # Renderda: /data/botforge.db
os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
db.executescript("""
create table if not exists users(id integer primary key, name text, balance integer default 0);
create table if not exists setting(key text primary key, value text);
create table if not exists bots(id integer primary key autoincrement, token text unique,
    owner integer, username text, template text, design text);
create table if not exists cusers(token text, uid integer, primary key(token, uid));
create table if not exists items(id integer primary key autoincrement, token text, kind text,
    name text, sub text, price integer default 0, file_id text);
create table if not exists orders(id integer primary key autoincrement, token text, uid integer,
    item text, info text, total integer, status text);
create table if not exists payments(id integer primary key autoincrement, uid integer,
    amount integer, status text);
create table if not exists history(id integer primary key autoincrement, ts integer, uid integer,
    uname text, bot text, tpl text, event text, amount integer default 0);
create table if not exists favorites(token text, uid integer, item_id integer,
    primary key(token, uid, item_id));
create table if not exists bot_admins(token text, uid integer, added_by integer,
    primary key(token, uid));
create table if not exists channels(token text, channel text, kind text,
    primary key(token, channel, kind));
create table if not exists scheduled_posts(id integer primary key autoincrement, token text,
    channel text, file_id text, caption text, next_at integer, interval_sec integer default 0,
    end_at integer default 0, active integer default 1);
""")
for _col, _ddl in (("expires", "integer default 0"), ("active", "integer default 1"),
                   ("warned", "integer default 0"), ("metadata", "text default '{}'")):
    try:
        db.execute(f"alter table bots add column {_col} {_ddl}")
    except sqlite3.OperationalError:
        pass
db.execute("update bots set expires=? where (expires=0 or expires is null) and active=1",
           (int(time.time()) + 30 * 86400,))
db.commit()


def sql(q, a=()):
    cur = db.execute(q, a)
    db.commit()
    return cur


def one(q, a=()):
    return db.execute(q, a).fetchone()


def many(q, a=()):
    return db.execute(q, a).fetchall()


def money(n) -> str:
    return f"{int(n):,}".replace(",", " ")


TZ = timezone(timedelta(hours=5))


def fmt(ts) -> str:
    return datetime.fromtimestamp(int(ts), TZ).strftime("%d.%m.%Y %H:%M")


def log(uid, uname, bot, tpl, event, amount=0):
    sql("insert into history(ts,uid,uname,bot,tpl,event,amount) values(?,?,?,?,?,?,?)",
        (int(time.time()), uid, uname, bot, tpl, event, amount))


DEFAULT_SETTINGS = {
    "price_smm": "50000", "price_kino": "50000", "price_anime": "50000", "price_stars": "70000",
    "card": "💳 Karta: 0000 0000 0000 0000 (Ism Familiya)", "admin_contact": "@admin",
    "price_hosting": "20000", "hosting_days": "30",
    "premium_text": ("⭐ Premium hosting\n\nTezkor server, 24/7 barqaror ishlash va ustuvor qoʻllab-quvvatlash.\n\n"
                     "Buyurtma berish va narxlarni bilish uchun adminga murojaat qiling 👇"),
}
for k, v in DEFAULT_SETTINGS.items():
    sql("insert or ignore into setting values(?,?)", (k, v))


def setting(k):
    return one("select value from setting where key=?", (k,))["value"]


def price(tpl):
    return int(setting("price_" + tpl))


def balance(uid):
    r = one("select balance from users where id=?", (uid,))
    return r["balance"] if r else 0


def ensure_user(u):
    sql("insert or ignore into users(id,name) values(?,?)", (u.id, u.full_name))


COMMON = {"contact": "@admin", "card": "💳 Rekvizit hali kiritilmagan (/setcard)",
          "done": "✅ Buyurtmangiz bajarildi, rahmat!"}
TEMPLATES = {
    "smm": {"name": "📈 SMM bot", "design": {
        "welcome": "📈 SMM xizmatlar botiga xush kelibsiz!\nKerakli xizmatni tanlang.",
        "btn1": "📈 Xizmatlar", "btn2": "📦 Buyurtmalarim", "btn3": "☎️ Aloqa"},
        "seed": [("service", "Instagram obunachi (1000 ta)", 15000),
                 ("service", "Telegram aʼzo (1000 ta)", 12000),
                 ("service", "Instagram layk (1000 ta)", 8000)]},
    "kino": {"name": "🎬 Kino bot", "design": {
        "welcome": "🎬 Kino botga xush kelibsiz!\nKino kodini yuboring.",
        "btn1": "🔎 Kino qidirish", "btn2": "🔥 Soʻnggi kinolar", "btn3": "☎️ Aloqa"}, "seed": []},
    "anime": {"name": "🌸 Anime bot", "design": {
        "welcome": "🌸 Anime botga xush kelibsiz!\nAnime tanlang yoki nomini yozing.",
        "btn1": "🌸 Animelar", "btn2": "🔎 Qidirish", "btn3": "☎️ Aloqa"}, "seed": []},
    "stars": {"name": "⭐ Premium/Stars bot", "design": {
        "welcome": "⭐ Telegram Stars va Premium xarid boti!\nPaketni tanlang.",
        "btn1": "⭐ Stars", "btn2": "💎 Premium", "btn3": "☎️ Aloqa"},
        "seed": [("stars", "50 Stars", 12000), ("stars", "100 Stars", 23000),
                 ("stars", "500 Stars", 110000), ("premium", "Premium 3 oy", 170000),
                 ("premium", "Premium 6 oy", 230000), ("premium", "Premium 12 oy", 400000)]},
    "video": {"name": "🎥 Video yaratish bot", "design": {
        "welcome": "🎥 Video xizmatlari botiga xush kelibsiz!", "btn1": "🎬 Xizmatlar",
        "btn2": "📦 Buyurtmalarim", "btn3": "☎️ Aloqa"}, "seed": []},
    "quiz": {"name": "📝 Mock test bot", "design": {
        "welcome": "📝 Mock test platformasiga xush kelibsiz!", "btn1": "📚 Testlar",
        "btn2": "🏆 Natijalarim", "btn3": "☎️ Aloqa"}, "seed": []},
}
DESIGN_LABELS = {
    "welcome": "👋 Salomlashuv matni", "btn1": "1-tugma nomi", "btn2": "2-tugma nomi",
    "btn3": "3-tugma nomi", "contact": "☎️ Aloqa (@username)",
    "card": "💳 Toʻlov rekvizitlari", "done": "✅ Buyurtma bajarildi matni",
}


def get_design(token):
    r = one("select design from bots where token=?", (token,))
    return json.loads(r["design"]) if r else None


def save_design(token, d):
    sql("update bots set design=? where token=?", (json.dumps(d, ensure_ascii=False), token))


class Order(StatesGroup):
    info = State()
    qty = State()
    receipt = State()


def child_menu(d, tpl=None):
    rows = [[KeyboardButton(text=d["btn1"]), KeyboardButton(text=d["btn2"])],
            [KeyboardButton(text=d["btn3"])]]
    if tpl == "stars":
        rows.insert(1, [KeyboardButton(text="🎮 Oʻyin donatlari"), KeyboardButton(text="🎁 Giftlar")])
    return ReplyKeyboardMarkup(resize_keyboard=True, keyboard=rows)


def build_child(token: str) -> Dispatcher:
    b = one("select * from bots where token=?", (token,))
    owner, tpl = b["owner"], b["template"]
    dp = Dispatcher()
    D = lambda: get_design(token)

    OWNER_HELP = (
        "🛠 Bot egasi buyruqlari:\n/stat — statistika\n/broadcast matn — hammaga xabar\n"
        "/setcard matn — toʻlov rekvizitini oʻzgartirish\n"
        "Dizaynni asosiy botdagi «📂 Botlarim» → «🎨 Dizayn» orqali oʻzgartiring.\n"
        + {"smm": "/additem nom | narx(1000 ta uchun)",
           "stars": "/additem stars|premium|pubg|freefire|game|gift | nom | narx",
           "kino": "Video yuboring, izohiga: kod | Kino nomi",
           "anime": "Video yuboring, izohiga: Anime nomi | qism raqami",
           "video": "/additem video | xizmat nomi | narx",
           "quiz": "/additem test | test nomi | narx"}[tpl])

    @dp.message(CommandStart())
    async def start(m: Message, state: FSMContext):
        await state.clear()
        sql("insert or ignore into cusers values(?,?)", (token, m.from_user.id))
        d = D()
        await m.answer(d["welcome"], reply_markup=child_menu(d, tpl))

    def owner_only(m):
        return m.from_user.id == owner or bool(one(
            "select 1 from bot_admins where token=? and uid=?", (token, m.from_user.id)))

    @dp.message(Command("id"))
    async def show_id(m: Message):
        await m.answer(f"Telegram ID: {m.from_user.id}")

    @dp.message(Command("addadmin"))
    async def add_admin(m: Message):
        if not owner_only(m):
            return await m.answer("Ruxsat yoʻq.")
        try:
            uid = int(m.text.split(maxsplit=1)[1])
            if uid <= 0:
                raise ValueError
            sql("insert or ignore into bot_admins(token,uid,added_by) values(?,?,?)",
                (token, uid, m.from_user.id))
            await m.answer(f"✅ {uid} ushbu botga admin qilindi.")
        except Exception:
            await m.answer("Format: /addadmin TELEGRAM_ID")

    @dp.message(Command("deladmin"))
    async def del_admin(m: Message):
        if m.from_user.id != owner:
            return await m.answer("Faqat asosiy egasi adminni olib tashlay oladi.")
        try:
            uid = int(m.text.split(maxsplit=1)[1])
            sql("delete from bot_admins where token=? and uid=?", (token, uid))
            await m.answer("✅ Admin huquqi olib tashlandi.")
        except Exception:
            await m.answer("Format: /deladmin TELEGRAM_ID")

    @dp.message(Command("panel"))
    async def panel(m: Message):
        if owner_only(m):
            await m.answer("👑 Siz ushbu bot egasisiz — admin huquqlari faol.\n\n" + OWNER_HELP)
        else:
            await m.answer("Bu botning boshqaruv paneli faqat egasiga ochiq.")

    @dp.message(Command("stat"))
    async def stat(m: Message):
        if not owner_only(m):
            return
        u = one("select count(*) c from cusers where token=?", (token,))["c"]
        o = one("select count(*) c from orders where token=?", (token,))["c"]
        await m.answer(f"👥 Foydalanuvchilar: {u}\n📦 Buyurtmalar: {o}")

    @dp.message(Command("broadcast"))
    async def bc(m: Message):
        if not owner_only(m) or " " not in m.text:
            return
        text, n = m.text.split(" ", 1)[1], 0
        for r in many("select uid from cusers where token=?", (token,)):
            try:
                await m.bot.send_message(r["uid"], text)
                n += 1
                await asyncio.sleep(0.05)
            except Exception:
                pass
        await m.answer(f"📢 {n} ta foydalanuvchiga yuborildi.")

    @dp.message(Command("setcard"))
    async def setcard(m: Message):
        if owner_only(m) and " " in m.text:
            d = D()
            d["card"] = m.text.split(" ", 1)[1]
            save_design(token, d)
            await m.answer("✅ Rekvizit saqlandi.")

    @dp.message(Command("additem"))
    async def additem(m: Message):
        if not owner_only(m) or tpl not in ("smm", "stars", "video", "quiz"):
            return
        try:
            p = [x.strip() for x in m.text.split(" ", 1)[1].split("|")]
            kind, name, pr = (p if tpl in ("stars", "video", "quiz") else ["service", p[0], p[1]])
            assert kind in ("service", "stars", "premium", "pubg", "freefire", "game", "gift", "donat", "video", "test")
            sql("insert into items(token,kind,name,price) values(?,?,?,?)", (token, kind, name, int(pr)))
            await m.answer("✅ Qoʻshildi.")
        except Exception:
            await m.answer("Format xato. /panel ni qarang.")

    @dp.message(Command("items"))
    async def items(m: Message):
        if owner_only(m):
            rs = many("select * from items where token=? and kind not in ('movie','anime')", (token,))
            await m.answer("\n".join(f"{r['id']}. {r['name']} — {money(r['price'])}" for r in rs) or "Boʻsh")

    @dp.message(Command("setprice"))
    async def setprice(m: Message):
        if owner_only(m):
            try:
                _, i, pr = m.text.split()
                sql("update items set price=? where id=? and token=?", (int(pr), int(i), token))
                await m.answer("✅ Narx yangilandi.")
            except Exception:
                await m.answer("Format: /setprice id narx")

    @dp.message(Command("delitem"))
    async def delitem(m: Message):
        if owner_only(m):
            try:
                sql("delete from items where id=? and token=?", (int(m.text.split()[1]), token))
                await m.answer("🗑 Oʻchirildi.")
            except Exception:
                await m.answer("Format: /delitem id")

    @dp.message(F.video)
    async def upload(m: Message):
        if not owner_only(m) or tpl not in ("kino", "anime"):
            return
        try:
            a, bb = [x.strip() for x in m.caption.split("|", 1)]
        except Exception:
            return await m.answer("Izoh formati: " + ("kod | Kino nomi" if tpl == "kino" else "Anime nomi | qism"))
        if tpl == "kino":
            sql("insert into items(token,kind,name,sub,file_id) values(?,?,?,?,?)",
                (token, "movie", bb, a, m.video.file_id))
        else:
            sql("insert into items(token,kind,name,sub,file_id) values(?,?,?,?,?)",
                (token, "anime", a, bb, m.video.file_id))
        await m.answer("✅ Saqlandi.")

    async def show_items(m: Message, kind: str, title: str):
        rs = many("select * from items where token=? and kind=?", (token, kind))
        if not rs:
            return await m.answer("Hozircha boʻsh.")
        kb = InlineKeyboardBuilder()
        for r in rs:
            kb.button(text=f"{r['name']} — {money(r['price'])} soʻm", callback_data=f"buy:{r['id']}")
        kb.adjust(1)
        await m.answer(title, reply_markup=kb.as_markup())

    @dp.callback_query(F.data.startswith("cat:"))
    async def category(c: CallbackQuery):
        if tpl != "stars":
            return await c.answer("Bu bo‘lim mavjud emas", show_alert=True)
        kind = c.data.split(":", 1)[1]
        if kind not in ("pubg", "freefire", "game"):
            return await c.answer("Notoʻgʻri kategoriya", show_alert=True)
        rs = many("select * from items where token=? and kind=?", (token, kind))
        if not rs:
            await c.message.answer("Bu boʻlimga paket qoʻshilmagan.")
        else:
            kb = InlineKeyboardBuilder()
            for r in rs:
                kb.button(text=f"{r['name']} — {money(r['price'])} soʻm", callback_data=f"buy:{r['id']}")
            kb.adjust(1)
            await c.message.answer("📦 Paketni tanlang:", reply_markup=kb.as_markup())
        await c.answer()

    @dp.callback_query(F.data.startswith("buy:"))
    async def buy(c: CallbackQuery, state: FSMContext):
        r = one("select * from items where id=? and token=?", (int(c.data[4:]), token))
        if not r:
            return await c.answer("Topilmadi", show_alert=True)
        await state.update_data(item=r["name"], price=r["price"])
        await state.set_state(Order.info)
        await c.message.answer("🔗 Havola (link) yuboring:" if tpl == "smm" else "👤 Telegram @username yuboring:")
        await c.answer()

    async def ask_payment(m: Message, state: FSMContext, total: int):
        await state.update_data(total=total)
        await state.set_state(Order.receipt)
        await m.answer(f"💵 Toʻlov summasi: {money(total)} soʻm\n\n{D()['card']}\n\nToʻlov chekini (rasm) yuboring 👇")

    @dp.message(Order.info, F.text)
    async def got_info(m: Message, state: FSMContext):
        await state.update_data(info=m.text)
        if tpl == "smm":
            await state.set_state(Order.qty)
            return await m.answer("🔢 Miqdorni yuboring (kamida 100):")
        await ask_payment(m, state, (await state.get_data())["price"])

    @dp.message(Order.qty, F.text)
    async def got_qty(m: Message, state: FSMContext):
        if not m.text.isdigit() or int(m.text) < 100:
            return await m.answer("Kamida 100 ta, raqam bilan yozing.")
        s = await state.get_data()
        await state.update_data(info=f"{s['info']} | {m.text} ta")
        await ask_payment(m, state, s["price"] * int(m.text) // 1000)

    @dp.message(Order.receipt, F.photo)
    async def receipt(m: Message, state: FSMContext):
        s = await state.get_data()
        oid = sql("insert into orders(token,uid,item,info,total,status) values(?,?,?,?,?,'pending')",
                  (token, m.from_user.id, s["item"], s["info"], s["total"])).lastrowid
        kb = InlineKeyboardBuilder()
        kb.button(text="✅ Bajarildi", callback_data=f"ok:{oid}")
        kb.button(text="❌ Rad etish", callback_data=f"no:{oid}")
        await m.bot.send_photo(owner, m.photo[-1].file_id, reply_markup=kb.as_markup(),
            caption=f"🆕 Buyurtma #{oid}\n👤 {m.from_user.full_name} ({m.from_user.id})\n📦 {s['item']}\nℹ️ {s['info']}\n💵 {money(s['total'])} soʻm")
        await state.clear()
        await m.answer("✅ Chek yuborildi. Admin tekshirgach xabar beradi.")

    @dp.message(Order.receipt)
    async def receipt_bad(m: Message):
        await m.answer("Iltimos, chekni rasm sifatida yuboring.")

    @dp.callback_query(F.data.regexp(r"^(ok|no):\d+$"))
    async def decide(c: CallbackQuery):
        if c.from_user.id != owner:
            return await c.answer("Ruxsat yoʻq", show_alert=True)
        act, oid = c.data.split(":")
        o = one("select * from orders where id=? and token=?", (int(oid), token))
        if not o or o["status"] != "pending":
            return await c.answer("Allaqachon koʻrilgan")
        st = "done" if act == "ok" else "rejected"
        sql("update orders set status=? where id=?", (st, o["id"]))
        txt = D()["done"] if act == "ok" else "❌ Buyurtma rad etildi. Admin bilan bogʻlaning."
        await c.bot.send_message(o["uid"], f"#{o['id']} — {txt}")
        await c.message.edit_caption(caption=c.message.caption + ("\n\n✅ BAJARILDI" if act == "ok" else "\n\n❌ RAD ETILDI"))
        await c.answer()

    @dp.callback_query(F.data.startswith("an:"))
    async def anime_eps(c: CallbackQuery):
        r = one("select name from items where id=? and token=? and kind='anime'", (int(c.data[3:]), token))
        if not r:
            return await c.answer("Anime topilmadi", show_alert=True)
        eps = many("select id, sub from items where token=? and kind='anime' and name=? order by cast(sub as int)",
                   (token, r["name"]))
        kb = InlineKeyboardBuilder()
        for e in eps:
            kb.button(text=f"{e['sub']}-qism", callback_data=f"ep:{e['id']}")
        kb.adjust(4)
        await c.message.answer(f"🌸 {r['name']} — qismni tanlang:", reply_markup=kb.as_markup())
        await c.answer()

    @dp.callback_query(F.data.startswith("ep:"))
    async def anime_play(c: CallbackQuery):
        r = one("select * from items where id=? and token=? and kind='anime'", (int(c.data[3:]), token))
        if not r:
            return await c.answer("Qism topilmadi", show_alert=True)
        await c.message.answer_video(r["file_id"], caption=f"🌸 {r['name']} — {r['sub']}-qism")
        await c.answer()

    async def anime_list(m: Message, like: str = "%"):
        rs = many("select min(id) id, name from items where token=? and kind='anime' and name like ? group by name",
                  (token, like))
        if not rs:
            return await m.answer("Topilmadi 😕")
        kb = InlineKeyboardBuilder()
        for r in rs[:30]:
            kb.button(text=r["name"], callback_data=f"an:{r['id']}")
        kb.adjust(1)
        await m.answer("🌸 Animelar:", reply_markup=kb.as_markup())

    @dp.message(F.text, StateFilter(None))
    async def text(m: Message):
        d, t = D(), m.text.strip()
        if t == d["btn3"]:
            return await m.answer(f"☎️ Aloqa: {d['contact']}")
        if tpl == "smm":
            if t == d["btn1"]:
                return await show_items(m, "service", "📈 Xizmatlar:")
            if t == d["btn2"]:
                rs = many("select * from orders where token=? and uid=? order by id desc limit 10", (token, m.from_user.id))
                return await m.answer("\n".join(f"#{r['id']} {r['item']} — {r['status']}" for r in rs) or "Buyurtma yoʻq")
        elif tpl == "stars":
            if t == d["btn1"]:
                return await show_items(m, "stars", "⭐ Stars paketlari:")
            if t == d["btn2"]:
                return await show_items(m, "premium", "💎 Premium obuna:")
            if t == "🎮 Oʻyin donatlari":
                kb = InlineKeyboardBuilder()
                for label, kind in [("PUBG Mobile UC", "pubg"), ("Free Fire diamond", "freefire"), ("Boshqa oʻyin donati", "game")]:
                    kb.button(text=label, callback_data=f"cat:{kind}")
                kb.adjust(1)
                return await m.answer("🎮 Oʻyinni tanlang:", reply_markup=kb.as_markup())
            if t == "🎁 Giftlar":
                return await show_items(m, "gift", "🎁 Telegram Giftlar:")
        elif tpl in ("video", "quiz"):
            if t == d["btn1"]:
                kinds = ("test", "video", "service") if tpl == "quiz" else ("video", "service")
                rs = []
                for kind in kinds:
                    rs.extend(many("select * from items where token=? and kind=?", (token, kind)))
                if not rs:
                    return await m.answer("Hozircha xizmat yoki test qoʻshilmagan.")
                kb = InlineKeyboardBuilder()
                for r in rs:
                    kb.button(text=f"{r['name']} — {money(r['price'])} soʻm", callback_data=f"buy:{r['id']}")
                kb.adjust(1)
                return await m.answer("Kerakli xizmatni tanlang:", reply_markup=kb.as_markup())
            if t == d["btn2"]:
                rs = many("select * from orders where token=? and uid=? order by id desc limit 10", (token, m.from_user.id))
                return await m.answer("\n".join(f"#{r['id']} {r['item']} — {r['status']}" for r in rs) or "Hozircha natija yoʻq")
        elif tpl == "kino":
            if t == d["btn1"]:
                return await m.answer("🔎 Kino kodini yoki nomini yozing:")
            if t == d["btn2"]:
                rs = many("select * from items where token=? and kind='movie' order by id desc limit 10", (token,))
                return await m.answer("\n".join(f"🎬 {r['name']} — kod: {r['sub']}" for r in rs) or "Hozircha kino yoʻq")
            r = one("select * from items where token=? and kind='movie' and (sub=? or name like ?)",
                    (token, t, f"%{t}%"))
            if r:
                return await m.answer_video(r["file_id"], caption=f"🎬 {r['name']}")
            return await m.answer("Topilmadi 😕")
        elif tpl == "anime":
            if t == d["btn1"]:
                return await anime_list(m)
            if t == d["btn2"]:
                return await m.answer("🔎 Anime nomini yozing:")
            return await anime_list(m, f"%{t}%")

    return dp


tasks: dict[str, asyncio.Task] = {}


async def run_child(token: str):
    bot = Bot(token)
    try:
        await build_child(token).start_polling(bot, handle_signals=False)
    except asyncio.CancelledError:
        pass
    except Exception as e:
        logging.error("Bola bot toʻxtadi: %s", e)
    finally:
        await bot.session.close()


def launch(token: str):
    tasks[token] = asyncio.create_task(run_child(token))


def stop_bot(token: str):
    t = tasks.pop(token, None)
    if t:
        t.cancel()


def start_bot(token: str):
    t = tasks.get(token)
    if not t or t.done():
        launch(token)


def toggle_bot(b, uid, name) -> str:
    if b["active"]:
        stop_bot(b["token"])
        sql("update bots set active=0 where id=?", (b["id"],))
        log(uid, name, b["username"], b["template"], "⏹ toʻxtatildi")
        return "⏹ Bot toʻxtatildi."
    if b["expires"] <= time.time():
        return "⚠️ Hosting muddati tugagan. Avval hostingni uzaytiring."
    sql("update bots set active=1 where id=?", (b["id"],))
    start_bot(b["token"])
    log(uid, name, b["username"], b["template"], "▶️ ishga tushirildi")
    return "▶️ Bot ishga tushirildi."


class CreateBot(StatesGroup):
    token = State()


class Topup(StatesGroup):
    amount = State()
    receipt = State()


class Contact(StatesGroup):
    msg = State()


class AdminReply(StatesGroup):
    text = State()


class AdminEdit(StatesGroup):
    value = State()


class AdminBC(StatesGroup):
    text = State()


class AdminBal(StatesGroup):
    data = State()


class DesignEdit(StatesGroup):
    value = State()


dp = Dispatcher()


def main_menu(uid):
    rows = [[KeyboardButton(text="🤖 Bot yaratish"), KeyboardButton(text="📂 Botlarim")],
            [KeyboardButton(text="💰 Balans"), KeyboardButton(text="💵 Narxlar")],
            [KeyboardButton(text="💬 Admin bilan bogʻlanish"), KeyboardButton(text="⭐ Premium hosting")]]
    if uid in ADMINS:
        rows.append([KeyboardButton(text="👑 Admin panel")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


async def notify_admins(bot: Bot, text: str, **kw):
    for a in ADMINS:
        try:
            await bot.send_message(a, text, **kw)
        except Exception:
            pass


@dp.message(CommandStart())
async def start(m: Message, state: FSMContext):
    await state.clear()
    ensure_user(m.from_user)
    await m.answer("👋 BotForge'ga xush kelibsiz!\nBu yerda SMM, Kino, Anime, Premium/Stars, Video xizmatlari va Mock test botlarini yaratib, dizaynini oʻzingizga moslashingiz mumkin.",
                   reply_markup=main_menu(m.from_user.id))


@dp.message(F.text == "💵 Narxlar")
async def prices(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("💵 Bot yaratish narxlari:\n\n" + "\n".join(
        f"{t['name']} — {money(price(k))} soʻm" for k, t in TEMPLATES.items())
        + f"\n\n🌐 Hosting avtomatik ulanmaydi. Alohida buyurtma: {money(setting('price_hosting'))} soʻm / {setting('hosting_days')} kun")


@dp.message(F.text == "🤖 Bot yaratish")
async def create(m: Message, state: FSMContext):
    await state.clear()
    ensure_user(m.from_user)
    kb = InlineKeyboardBuilder()
    for k, t in TEMPLATES.items():
        kb.button(text=f"{t['name']} — {money(price(k))} soʻm", callback_data=f"new:{k}")
    kb.adjust(1)
    await m.answer(f"Qaysi botni yaratamiz?\n💰 Balansingiz: {money(balance(m.from_user.id))} soʻm",
                   reply_markup=kb.as_markup())


@dp.callback_query(F.data.startswith("new:"))
async def new_cb(c: CallbackQuery, state: FSMContext):
    tpl = c.data[4:]
    if balance(c.from_user.id) < price(tpl):
        await c.message.answer(f"❌ Balans yetarli emas. Narx: {money(price(tpl))} soʻm.\n«💰 Balans» boʻlimidan hisobni toʻldiring.")
        return await c.answer()
    await state.set_state(CreateBot.token)
    await state.update_data(tpl=tpl)
    await c.message.answer("1) @BotFather → /newbot\n2) Nom va username bering\n3) Olingan TOKENni shu yerga yuboring 👇")
    await c.answer()


@dp.message(CreateBot.token, F.text)
async def got_token(m: Message, state: FSMContext):
    tpl, token = (await state.get_data())["tpl"], m.text.strip()
    if one("select 1 from bots where token=?", (token,)):
        return await m.answer("Bu bot allaqachon ulangan.")
    try:
        tb = Bot(token)
        me = await tb.get_me()
        await tb.session.close()
    except Exception:
        return await m.answer("❌ Token notoʻgʻri. Qayta yuboring yoki /start.")
    uid = m.from_user.id
    if balance(uid) < price(tpl):
        await state.clear()
        return await m.answer("❌ Balans yetarli emas.")
    sql("update users set balance=balance-? where id=?", (price(tpl), uid))
    design = {**COMMON, **TEMPLATES[tpl]["design"], "contact": "@" + (m.from_user.username or "admin")}
    expires = 0
    sql("insert into bots(token,owner,username,template,design,expires,active) values(?,?,?,?,?,?,0)",
        (token, uid, me.username, tpl, json.dumps(design, ensure_ascii=False), expires))
    log(uid, m.from_user.full_name, me.username, tpl, "🆕 yaratildi", price(tpl))
    for kind, name, pr in TEMPLATES[tpl]["seed"]:
        sql("insert into items(token,kind,name,price) values(?,?,?,?)", (token, kind, name, pr))
    await state.clear()
    try:
        await m.delete()
    except Exception:
        pass
    await m.answer(f"🎉 @{me.username} BotForge’ga muvaffaqiyatli qoʻshildi!\n\n1) Sizning Telegram ID: {uid} — bot egasi/admini.\n2) Botingizga /panel yozib boshqaruvni oching (hosting ulangach).\n3) Hosting avtomatik ulanmagan; alohida pulli xizmat sifatida ulanadi.\n4) Dizayn: «📂 Botlarim» → botni tanlang → «🎨 Dizayn».",
                   reply_markup=main_menu(uid))
    await notify_admins(m.bot, f"🆕 Yangi bot: @{me.username} ({tpl}) — {m.from_user.full_name}, +{money(price(tpl))} soʻm")


@dp.message(F.text == "📂 Botlarim")
async def mybots(m: Message, state: FSMContext):
    await state.clear()
    rs = many("select * from bots where owner=?", (m.from_user.id,))
    if not rs:
        return await m.answer("Sizda hali bot yoʻq. «🤖 Bot yaratish» ni bosing.")
    kb = InlineKeyboardBuilder()
    for r in rs:
        on = r["active"] and r["expires"] > time.time()
        kb.button(text=f"{'🟢' if on else '🔴'} {TEMPLATES[r['template']]['name']} @{r['username']}",
                  callback_data=f"my:{r['id']}")
    kb.adjust(1)
    await m.answer("Botni tanlang:", reply_markup=kb.as_markup())


def bot_card(b) -> str:
    on = b["active"] and b["expires"] > time.time()
    status = "🟢 Ishlayapti" if on else ("🟡 Hosting ulanmagan" if not b["expires"] else "🔴 Toʻxtagan")
    hosting = f"🌐 Hosting: {fmt(b['expires'])} gacha" if b["expires"] else "🌐 Hosting: alohida buyurtma qilinadi"
    return f"🤖 @{b['username']} ({TEMPLATES[b['template']]['name']})\n{status}\n{hosting}"


@dp.callback_query(F.data.startswith("my:"))
async def my_menu(c: CallbackQuery):
    b = one("select * from bots where id=? and owner=?", (int(c.data[3:]), c.from_user.id))
    if not b:
        return await c.answer("Topilmadi", show_alert=True)
    kb = InlineKeyboardBuilder()
    kb.button(text="🎨 Dizayn", callback_data=f"des:{b['id']}")
    kb.button(text="⏹ Toʻxtatish" if b["active"] else "▶️ Ishga tushirish", callback_data=f"tg:{b['id']}")
    kb.button(text=f"🔁 Hosting +{setting('hosting_days')} kun — {money(setting('price_hosting'))} soʻm", callback_data=f"rn:{b['id']}")
    kb.button(text="⭐ Premium hosting", callback_data="prem")
    kb.adjust(2, 1, 1)
    await c.message.answer(bot_card(b), reply_markup=kb.as_markup())
    await c.answer()


@dp.callback_query(F.data.startswith("tg:"))
async def my_toggle(c: CallbackQuery):
    b = one("select * from bots where id=? and owner=?", (int(c.data[3:]), c.from_user.id))
    if not b:
        return await c.answer("Topilmadi", show_alert=True)
    await c.message.answer(toggle_bot(b, c.from_user.id, c.from_user.full_name))
    await c.answer()


@dp.callback_query(F.data.startswith("rn:"))
async def my_renew(c: CallbackQuery):
    b = one("select * from bots where id=? and owner=?", (int(c.data[3:]), c.from_user.id))
    if not b:
        return await c.answer("Topilmadi", show_alert=True)
    p, days = int(setting("price_hosting")), int(setting("hosting_days"))
    if balance(c.from_user.id) < p:
        return await c.answer(f"Balans yetarli emas. Kerak: {money(p)} soʻm", show_alert=True)
    sql("update users set balance=balance-? where id=?", (p, c.from_user.id))
    new = max(b["expires"], int(time.time())) + days * 86400
    sql("update bots set expires=?, active=1, warned=0 where id=?", (new, b["id"]))
    start_bot(b["token"])
    log(c.from_user.id, c.from_user.full_name, b["username"], b["template"], "🔁 hosting uzaytirildi", p)
    await c.message.answer(f"✅ Hosting {fmt(new)} gacha uzaytirildi. Bot ishlayapti.")
    await c.answer()


@dp.callback_query(F.data.startswith("des:"))
async def des_menu(c: CallbackQuery):
    b = one("select * from bots where id=? and owner=?", (int(c.data[4:]), c.from_user.id))
    if not b:
        return await c.answer("Topilmadi", show_alert=True)
    kb = InlineKeyboardBuilder()
    for k, label in DESIGN_LABELS.items():
        kb.button(text=label, callback_data=f"dk:{b['id']}:{k}")
    kb.adjust(1)
    await c.message.answer(f"🎨 @{b['username']} dizayni. Nimani oʻzgartiramiz?", reply_markup=kb.as_markup())
    await c.answer()


@dp.callback_query(F.data.startswith("dk:"))
async def des_key(c: CallbackQuery, state: FSMContext):
    _, bid, key = c.data.split(":")
    b = one("select * from bots where id=? and owner=?", (int(bid), c.from_user.id))
    if not b:
        return await c.answer("Topilmadi", show_alert=True)
    await state.set_state(DesignEdit.value)
    await state.update_data(token=b["token"], key=key)
    await c.message.answer(f"Hozirgi:\n{get_design(b['token']).get(key, '—')}\n\nYangi matnni yuboring (emoji mumkin):")
    await c.answer()


@dp.message(DesignEdit.value, F.text)
async def des_save(m: Message, state: FSMContext):
    s = await state.get_data()
    d = get_design(s["token"])
    d[s["key"]] = m.text
    save_design(s["token"], d)
    bb = one("select * from bots where token=?", (s["token"],))
    log(m.from_user.id, m.from_user.full_name, bb["username"], bb["template"], "🎨 dizayn: " + DESIGN_LABELS[s["key"]])
    await state.clear()
    await m.answer("✅ Saqlandi! Bot darhol yangi dizaynda ishlaydi (/start bosib koʻring).")


@dp.message(F.text == "💰 Balans")
async def bal(m: Message, state: FSMContext):
    await state.clear()
    ensure_user(m.from_user)
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Balansni toʻldirish", callback_data="topup")
    await m.answer(f"💰 Balansingiz: {money(balance(m.from_user.id))} soʻm", reply_markup=kb.as_markup())


@dp.callback_query(F.data == "topup")
async def topup(c: CallbackQuery, state: FSMContext):
    await state.set_state(Topup.amount)
    await c.message.answer("Qancha summa to��ldirmoqchisiz? (soʻmda, raqam bilan)")
    await c.answer()


@dp.message(Topup.amount, F.text)
async def topup_amount(m: Message, state: FSMContext):
    if not m.text.isdigit() or int(m.text) < 1000:
        return await m.answer("Summani raqam bilan yozing (kamida 1000).")
    await state.update_data(amount=int(m.text))
    await state.set_state(Topup.receipt)
    await m.answer(f"{setting('card')}\n\nSumma: {money(m.text)} soʻm\nToʻlov chekini (rasm) yuboring 👇")


@dp.message(Topup.receipt, F.photo)
async def topup_receipt(m: Message, state: FSMContext):
    amount = (await state.get_data())["amount"]
    pid = sql("insert into payments(uid,amount,status) values(?,?,'pending')", (m.from_user.id, amount)).lastrowid
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Tasdiqlash", callback_data=f"pay:ok:{pid}")
    kb.button(text="❌ Rad etish", callback_data=f"pay:no:{pid}")
    for a in ADMINS:
        try:
            await m.bot.send_photo(a, m.photo[-1].file_id, reply_markup=kb.as_markup(),
                                   caption=f"💰 Toʻlov #{pid}\n👤 {m.from_user.full_name} ({m.from_user.id})\n💵 {money(amount)} soʻm")
        except Exception:
            pass
    await state.clear()
    await m.answer("✅ Chek yuborildi. Admin tasdiqlagach balans toʻldiriladi.")


@dp.callback_query(F.data.startswith("pay:"))
async def pay_decide(c: CallbackQuery):
    if c.from_user.id not in ADMINS:
        return await c.answer("Ruxsat yoʻq", show_alert=True)
    _, act, pid = c.data.split(":")
    p = one("select * from payments where id=?", (int(pid),))
    if not p or p["status"] != "pending":
        return await c.answer("Allaqachon koʻrilgan")
    if act == "ok":
        sql("update payments set status='ok' where id=?", (p["id"],))
        sql("update users set balance=balance+? where id=?", (p["amount"], p["uid"]))
        await c.bot.send_message(p["uid"], f"✅ Balansingiz {money(p['amount'])} soʻmga toʻldirildi.")
    else:
        sql("update payments set status='no' where id=?", (p["id"],))
        await c.bot.send_message(p["uid"], "❌ Toʻlov rad etildi. Admin bilan bogʻlaning.")
    await c.message.edit_caption(caption=c.message.caption + ("\n\n✅ TASDIQLANDI" if act == "ok" else "\n\n❌ RAD ETILDI"))
    await c.answer()


def premium_view():
    kb = InlineKeyboardBuilder()
    kb.button(text="💬 Adminga murojaat qilish", callback_data="prem_contact")
    ac = setting("admin_contact").strip()
    if ac.startswith("@") and len(ac) > 1:
        kb.button(text=f"📞 {ac}", url=f"https://t.me/{ac[1:]}")
    kb.adjust(1)
    return setting("premium_text"), kb.as_markup()


@dp.message(F.text == "⭐ Premium hosting")
async def premium_msg(m: Message, state: FSMContext):
    await state.clear()
    text, kb = premium_view()
    await m.answer(text, reply_markup=kb)


@dp.callback_query(F.data == "prem")
async def premium_cb(c: CallbackQuery):
    text, kb = premium_view()
    await c.message.answer(text, reply_markup=kb)
    await c.answer()


@dp.callback_query(F.data == "prem_contact")
async def premium_contact(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.set_state(Contact.msg)
    await state.update_data(topic="⭐ Premium hosting soʻrovi")
    await c.message.answer("✍️ Premium hosting boʻyicha xabaringizni yozing, adminga yetkazaman.")
    await c.answer()


@dp.message(F.text == "💬 Admin bilan bogʻlanish")
async def contact(m: Message, state: FSMContext):
    await state.clear()
    await state.set_state(Contact.msg)
    await m.answer(f"✍️ Xabaringizni yozing, adminga yetkazaman.\n(Toʻgʻridan-toʻgʻri: {setting('admin_contact')})")


@dp.message(Contact.msg)
async def contact_send(m: Message, state: FSMContext):
    topic = (await state.get_data()).get("topic", "📩 Xabar")
    kb = InlineKeyboardBuilder()
    kb.button(text="↩️ Javob berish", callback_data=f"rp:{m.from_user.id}")
    for a in ADMINS:
        try:
            await m.bot.send_message(a, f"{topic}\n👤 {m.from_user.full_name} (@{m.from_user.username}, {m.from_user.id}):")
            await m.copy_to(a, reply_markup=kb.as_markup())
        except Exception:
            pass
    await state.clear()
    await m.answer("✅ Xabaringiz adminga yuborildi.")


@dp.callback_query(F.data.startswith("rp:"))
async def reply_cb(c: CallbackQuery, state: FSMContext):
    if c.from_user.id not in ADMINS:
        return await c.answer()
    await state.set_state(AdminReply.text)
    await state.update_data(uid=int(c.data[3:]))
    await c.message.answer("Javob matnini yozing:")
    await c.answer()


@dp.message(AdminReply.text)
async def reply_send(m: Message, state: FSMContext):
    uid = (await state.get_data())["uid"]
    await state.clear()
    try:
        await m.bot.send_message(uid, "💬 Admin javobi:")
        await m.copy_to(uid)
        await m.answer("✅ Yuborildi.")
    except Exception:
        await m.answer("❌ Yuborib boʻlmadi.")


def admin_kb():
    kb = InlineKeyboardBuilder()
    for text, cb in [("💵 Bot narxlari", "adm:prices"), ("💳 Rekvizit (karta)", "adm:card"),
                     ("📞 Admin aloqa", "adm:contact"), ("📊 Statistika", "adm:stat"),
                     ("📢 Xabar yuborish", "adm:bc"), ("➕ Balans qoʻshish", "adm:bal"),
                     ("🤖 Botlar roʻyxati", "adm:bots"), ("📜 Loyihalar tarixi", "adm:hist"),
                     ("⭐ Premium matni", "adm:premium")]:
        kb.button(text=text, callback_data=cb)
    kb.adjust(2)
    return kb.as_markup()


@dp.message(F.text == "👑 Admin panel")
async def admin_panel(m: Message, state: FSMContext):
    await state.clear()
    if m.from_user.id in ADMINS:
        await m.answer("👑 Admin panel", reply_markup=admin_kb())


@dp.callback_query(F.data.startswith("adm:"))
async def adm(c: CallbackQuery, state: FSMContext):
    if c.from_user.id not in ADMINS:
        return await c.answer("Ruxsat yoʻq", show_alert=True)
    act = c.data[4:]
    if act == "prices":
        kb = InlineKeyboardBuilder()
        for k, t in TEMPLATES.items():
            kb.button(text=f"{t['name']}: {money(price(k))}", callback_data=f"ae:price_{k}")
        kb.button(text=f"🌐 Hosting narxi: {money(setting('price_hosting'))}", callback_data="ae:price_hosting")
        kb.button(text=f"🗓 Hosting muddati: {setting('hosting_days')} kun", callback_data="ae:hosting_days")
        kb.adjust(1)
        await c.message.answer("Qaysi narxni oʻzgartiramiz?", reply_markup=kb.as_markup())
    elif act in ("card", "contact", "premium"):
        key = {"card": "card", "contact": "admin_contact", "premium": "premium_text"}[act]
        await state.set_state(AdminEdit.value)
        await state.update_data(key=key)
        await c.message.answer(f"Hozirgi: {setting(key)}\n\nYangi qiymatni yuboring:")
    elif act == "stat":
        u = one("select count(*) c from users")["c"]
        b = one("select count(*) c from bots")["c"]
        inc = one("select coalesce(sum(amount),0) s from payments where status='ok'")["s"]
        await c.message.answer(f"👥 Foydalanuvchilar: {u}\n🤖 Botlar: {b}\n💰 Tasdiqlangan toʻlovlar: {money(inc)} soʻm")
    elif act == "bc":
        await state.set_state(AdminBC.text)
        await c.message.answer("Barcha foydalanuvchilarga yuboriladigan xabarni yozing:")
    elif act == "bal":
        await state.set_state(AdminBal.data)
        await c.message.answer("Format: user_id summa")
    elif act == "bots":
        rs = many("select * from bots order by id desc limit 30")
        kb = InlineKeyboardBuilder()
        now = time.time()
        for r in rs:
            on = r["active"] and r["expires"] > now
            kb.button(text=f"{'🟢' if on else '🔴'} @{r['username']} ({r['template']})", callback_data=f"ab:{r['id']}")
        kb.adjust(1)
        await c.message.answer("Botni tanlang:" if rs else "Botlar yoʻq.", reply_markup=kb.as_markup())
    elif act == "hist":
        text, kb = hist_page(0)
        await c.message.answer(text, reply_markup=kb)
    await c.answer()


@dp.callback_query(F.data.startswith("ae:"))
async def admin_edit_price(c: CallbackQuery, state: FSMContext):
    if c.from_user.id not in ADMINS:
        return await c.answer()
    key = c.data[3:]
    await state.set_state(AdminEdit.value)
    await state.update_data(key=key)
    unit = "kun" if key == "hosting_days" else "soʻm"
    await c.message.answer(f"Hozirgi: {money(setting(key))} {unit}\nYangi qiymatni yuboring (raqam):")
    await c.answer()


@dp.message(AdminEdit.value, F.text)
async def admin_edit_save(m: Message, state: FSMContext):
    key = (await state.get_data())["key"]
    if (key.startswith("price_") or key == "hosting_days") and not m.text.isdigit():
        return await m.answer("Faqat raqam yuboring.")
    sql("insert or replace into setting values(?,?)", (key, m.text))
    await state.clear()
    await m.answer("✅ Saqlandi.", reply_markup=admin_kb())


@dp.message(AdminBC.text)
async def admin_bc(m: Message, state: FSMContext):
    await state.clear()
    n = 0
    for r in many("select id from users"):
        try:
            await m.copy_to(r["id"])
            n += 1
            await asyncio.sleep(0.05)
        except Exception:
            pass
    await m.answer(f"📢 {n} ta foydalanuvchiga yuborildi.")


@dp.message(AdminBal.data, F.text)
async def admin_bal(m: Message, state: FSMContext):
    try:
        uid, amount = m.text.split()
        sql("update users set balance=balance+? where id=?", (int(amount), int(uid)))
        await state.clear()
        await m.answer(f"✅ Yangi balans: {money(balance(int(uid)))} soʻm")
    except Exception:
        await m.answer("Format: user_id summa")


@dp.callback_query(F.data.startswith("adel:"))
async def admin_del_bot(c: CallbackQuery):
    if c.from_user.id not in ADMINS:
        return await c.answer()
    b = one("select * from bots where id=?", (int(c.data[5:]),))
    if b:
        t = tasks.pop(b["token"], None)
        if t:
            t.cancel()
        sql("delete from bots where id=?", (b["id"],))
        log(c.from_user.id, "ADMIN", b["username"], b["template"], "🗑 admin oʻchirdi")
        await c.message.answer(f"🗑 @{b['username']} oʻchirildi.")
    await c.answer()


def hist_page(page: int):
    per = 8
    total = one("select count(*) c from history")["c"]
    rs = many("select * from history order by id desc limit ? offset ?", (per, page * per))
    if not rs:
        return "📜 Tarix hozircha boʻsh.", None
    lines = []
    for r in rs:
        line = f"{fmt(r['ts'])}\n{r['event']} — @{r['bot']} ({r['tpl']})\n👤 {r['uname'] or r['uid']}"
        if r["amount"]:
            line += f" • {money(r['amount'])} soʻm"
        lines.append(line)
    pages = (total + per - 1) // per
    kb = InlineKeyboardBuilder()
    if page > 0:
        kb.button(text="⬅️ Yangiroq", callback_data=f"hp:{page - 1}")
    if page + 1 < pages:
        kb.button(text="Eskiroq ➡️", callback_data=f"hp:{page + 1}")
    return f"📜 Loyihalar tarixi ({page + 1}/{pages})\n\n" + "\n\n".join(lines), kb.as_markup()


@dp.callback_query(F.data.startswith("hp:"))
async def hist_cb(c: CallbackQuery):
    if c.from_user.id not in ADMINS:
        return await c.answer("Ruxsat yoʻq", show_alert=True)
    text, kb = hist_page(int(c.data[3:]))
    await c.message.edit_text(text, reply_markup=kb)
    await c.answer()


@dp.callback_query(F.data.startswith("ab:"))
async def admin_bot(c: CallbackQuery):
    if c.from_user.id not in ADMINS:
        return await c.answer("Ruxsat yoʻq", show_alert=True)
    b = one("select * from bots where id=?", (int(c.data[3:]),))
    if not b:
        return await c.answer("Topilmadi", show_alert=True)
    kb = InlineKeyboardBuilder()
    kb.button(text="⏯ Toʻxtatish / yoqish", callback_data=f"atg:{b['id']}")
    kb.button(text=f"🎁 +{setting('hosting_days')} kun (bepul)", callback_data=f"aex:{b['id']}")
    kb.button(text="🗑 Oʻchirish", callback_data=f"adel:{b['id']}")
    kb.adjust(1)
    await c.message.answer(bot_card(b) + f"\n👤 Egasi ID: {b['owner']}", reply_markup=kb.as_markup())
    await c.answer()


@dp.callback_query(F.data.startswith("atg:"))
async def admin_toggle(c: CallbackQuery):
    if c.from_user.id not in ADMINS:
        return await c.answer("Ruxsat yoʻq", show_alert=True)
    b = one("select * from bots where id=?", (int(c.data[4:]),))
    if b:
        await c.message.answer(toggle_bot(b, c.from_user.id, "ADMIN"))
    await c.answer()


@dp.callback_query(F.data.startswith("aex:"))
async def admin_extend(c: CallbackQuery):
    if c.from_user.id not in ADMINS:
        return await c.answer("Ruxsat yoʻq", show_alert=True)
    b = one("select * from bots where id=?", (int(c.data[4:]),))
    if not b:
        return await c.answer("Topilmadi", show_alert=True)
    new = max(b["expires"], int(time.time())) + int(setting("hosting_days")) * 86400
    sql("update bots set expires=?, active=1, warned=0 where id=?", (new, b["id"]))
    start_bot(b["token"])
    log(c.from_user.id, "ADMIN", b["username"], b["template"], "🎁 admin hostingni uzaytirdi")
    await c.message.answer(f"✅ @{b['username']} hosting: {fmt(new)} gacha.")
    await c.answer()


async def watchdog(bot: Bot):
    while True:
        try:
            now = int(time.time())
            for b in many("select * from bots where active=1"):
                left = b["expires"] - now
                if left <= 0:
                    stop_bot(b["token"])
                    sql("update bots set active=0 where id=?", (b["id"],))
                    log(b["owner"], "", b["username"], b["template"], "⌛ hosting muddati tugadi")
                    msg = f"⌛ @{b['username']} hosting muddati tugadi, bot toʻxtatildi."
                elif left < 86400 and not b["warned"]:
                    sql("update bots set warned=1 where id=?", (b["id"],))
                    msg = f"⚠️ @{b['username']} hosting muddati 24 soatdan kam qoldi. Uzaytirishni unutmang."
                else:
                    continue
                try:
                    await bot.send_message(b["owner"], msg)
                except Exception:
                    pass
        except Exception as e:
            logging.error("watchdog xatosi: %s", e)
        await asyncio.sleep(600)


BACKUP_EVERY = 1800


def make_backup_bytes() -> bytes:
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "botforge.db")
        dst = sqlite3.connect(path)
        db.backup(dst)
        dst.close()
        with open(path, "rb") as f:
            return f.read()


async def backup_loop(bot: Bot):
    last = db.total_changes
    while True:
        await asyncio.sleep(BACKUP_EVERY)
        try:
            if db.total_changes == last:
                continue
            data = make_backup_bytes()
            last = db.total_changes
            u = one("select count(*) c from users")["c"]
            b = one("select count(*) c from bots")["c"]
            for a in ADMINS:
                await bot.send_document(a, BufferedInputFile(data, filename="botforge-backup.db"),
                    caption=f"💾 Zaxira {fmt(time.time())}\n👥 {u} ta foydalanuvchi, 🤖 {b} ta bot")
        except Exception as e:
            logging.error("backup xatosi: %s", e)


@dp.message(F.document)
async def restore_db(m: Message):
    if m.from_user.id not in ADMINS or not (m.caption or "").startswith("/restore"):
        return
    if (m.document.file_size or 0) > 20 * 1024 * 1024:
        return await m.answer("❌ Fayl juda katta.")
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "in.db")
        await m.bot.download(m.document, destination=path)
        try:
            src = sqlite3.connect(path)
            src.execute("select count(*) from bots").fetchone()
            src.backup(db)
            src.close()
        except Exception as e:
            return await m.answer(f"❌ Fayl yaroqsiz: {e}")
    for r in many("select token from bots where active=1 and expires>?", (int(time.time()),)):
        start_bot(r["token"])
    await m.answer("✅ Baza tiklandi, faol botlar qayta ishga tushirildi.")


async def keepalive_loop():
    url = os.getenv("RENDER_EXTERNAL_URL")
    if not url:
        return
    import aiohttp
    while True:
        await asyncio.sleep(600)
        try:
            async with aiohttp.ClientSession() as ses:
                await ses.get(url, timeout=aiohttp.ClientTimeout(total=20))
        except Exception:
            pass


async def health_server():
    from aiohttp import web
    app = web.Application()
    app.router.add_get("/", lambda r: web.Response(text="BotForge ishlayapti ✅"))
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", "10000"))).start()


async def main():
    logging.basicConfig(level=logging.INFO)
    if not MAIN_TOKEN or not ADMINS:
        raise SystemExit("BOT_TOKEN va ADMIN_IDS muhit oʻzgaruvchilarini kiriting!")
    if os.getenv("PORT"):
        await health_server()
    now = int(time.time())
    for r in many("select token from bots where active=1 and expires>0 and expires>?", (now,)):
        launch(r["token"])
    main_bot = Bot(MAIN_TOKEN)
    bg = [asyncio.create_task(watchdog(main_bot)), asyncio.create_task(backup_loop(main_bot)),
          asyncio.create_task(keepalive_loop())]
    await dp.start_polling(main_bot)


if __name__ == "__main__":
    asyncio.run(main())
