# BotForge — yangilangan versiya

## Kiritilganlar
- SMM, Kino, Anime, Stars/Premium shablonlari saqlangan.
- Video xizmatlari va Mock test uchun katalog/buyurtma shablonlari qo'shilgan.
- Botni yaratgan Telegram foydalanuvchisi avtomatik bot egasi bo'ladi.
- `/id`, `/addadmin TELEGRAM_ID`, `/deladmin TELEGRAM_ID` buyruqlari.
- Stars shablonida PUBG, Free Fire, boshqa o'yin donatlari va Gift kategoriyalari.
- Xizmat/paket qo'shish, narxni yangilash va o'chirish.
- UptimeRobot uchun Render health URL admin panelda ko'rsatiladi.
- Bot yaratilganda hosting avtomatik yoqilmaydi. Hostingni alohida faollashtirish kerak.

## O'rnatish
1. `pip install -r requirements.txt`
2. `.env.example` nusxasini `.env` qilib, qiymatlarni to'ldiring.
3. `BOT_TOKEN` — BotFather bergan asosiy BotForge tokeni.
4. `ADMIN_IDS` — konstruktor egasining Telegram ID raqami.
5. `python botforge_bot.py`

Render muhitida shu qiymatlarni Environment Variables bo'limiga kiriting.
`render.yaml` faqat konfiguratsiya namunasi; hech qanday xizmatni avtomatik yaratmaydi.
`plan: starter` — pulli Render rejimi. Deploy qilishdan oldin narx va resurslarni Render'da tekshiring.

## Bola botidagi buyruqlar
- `/id` — Telegram ID ni ko'rish.
- `/panel` — egaga boshqaruv buyruqlari.
- `/addadmin TELEGRAM_ID` — qo'shimcha admin berish.
- `/deladmin TELEGRAM_ID` — qo'shimcha adminni olib tashlash (faqat asosiy egasi).
- `/stat` — foydalanuvchi va buyurtmalar statistikasi.
- `/setcard MATN` — qo'lda to'lov rekvizitlari.
- `/additem nom | narx` — SMM xizmati.
- `/additem stars|premium|pubg|freefire|game|gift | nom | narx` — Stars/o'yin/Gift katalogi.
- `/additem video|test | nom | narx` — video/test xizmat katalogi.
- `/items`, `/setprice ID NARX`, `/delitem ID`.

To'lovlar chek orqali qo'lda tasdiqlanadi. Avtomatik bank/payment API ulanmagan.

## UptimeRobot
Render'da servis ishga tushgandan so'ng BotForge admin panel → `🌐 UptimeRobot URL` orqali health URL ko'rinadi.
UptimeRobot'da HTTP(s) monitor yarating va shu URL'ni kiriting. Bu asosiy Render servisining HTTP holatini tekshiradi; har bir alohida bola botni mustaqil monitoring qilmaydi.

## Hozircha to'liq ishlab chiqilmagan
- Anime/kino uchun janr, yil, til metama'lumotlari va avtomatik kod katalogi.
- Anime sevimlilar, majburiy obuna kanallari, post kanallari va takrorlanuvchi rejalashtirilgan postlar.
- To'liq mock test: savollar, javob variantlari, vaqt, ball va natijalar.
- AI video yaratish mexanizmi.
- PUBG/Free Fire uchun haqiqiy ID orqali avtomatik yetkazib berish API'si.

Bu funksiyalar katalog/buyurtma shablonlari bilan bir xil narsa emas; ular uchun alohida backend yoki ishonchli API kerak.
