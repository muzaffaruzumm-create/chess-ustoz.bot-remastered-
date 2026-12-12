# ARXIV: chess ustoz.bot (remastered)

> Claude uchun: shu faylni o'qi va "Keyingi aniq qadam"dan davom et.
> Butun loyihani o'qima, faqat shu qadamga kerakli fayllarni GitHub'dan ol.
> Har yirik qadamdan keyin qo'lda to'ldiriladigan bo'limlarni yangilab, push qil.
> AUTO belgilari orasini skript yozadi. Parol va tokenlarni yozma.

## Maqsad
Telegram Mini App: shaxmat o'rganish, botga (Stockfish, 3 daraja) qarshi va do'st/tasodifiy raqib bilan o'ynash.
Texnik topshiriq: Project hujjati claude/texnik-topshiriq.md. Kod GitHub'da: muzaffaruzumm-create/chess-ustoz.bot-remastered-
QOIDA: har bir g'oya/o'zgarishdan keyin foydalanuvchi ruxsatisiz yangi kod yozilmaydi; dizayn va funksiyalar savollar bilan kelishiladi.

## Bajarildi
- 1-bo'lim: config, db, auth (Telegram initData), testlar
- 2-bo'lim: o'yin yadrosi (qoidalar, soat, durang, taslim), Elo
- 3-bo'lim: Stockfish (3 daraja, maslahat, tahlil) + zaxira dvigatel
- 4-bo'lim: service.py (o'yinlar, bot, taklif havolasi, tasodifiy raqib, soat taymeri), api.py (REST + WebSocket /api/ws), bot.py (aiogram, webhook, admin buyruqlari), main.py
- 64 ta avtomatik test o'tadi (pytest)

## Qoldi
- 5-bo'lim: Mini App (webapp/): yog'och taxta, sensorda yurish, uz/ru, ekranlar
- 6-bo'lim: darslar (0 dan pro gacha, ochiq manbalar) va AI ustoz (bepul xizmat)
- 7-bo'lim: Dockerfile + bepul hosting, README, brauzerda sinov

## Hozirgi joy
Backend tayyor va sinalgan. webapp/index.html hozircha vaqtinchalik sahifa.

## Keyingi aniq qadam
- 5-bo'lim: Mini App dizayni va ekranlarini foydalanuvchi bilan kelishib, so'ng yozish.

## Qarorlar va sabablari
- GitHub orqali ishlaymiz; rasm/video yuborilmaydi.
- Noldan yozildi. Taxta: Mini App, sensorda yurish. Bot darajalari: 3 (Oson/O'rta/Qiyin). Soat: vaqtsiz, 3, 5, 10, 30 daqiqa.
- Do'st bilan: taklif havolasi + tasodifiy raqib. Til: uz (lotin), ru. Dizayn: klassik yog'och. Bepul server.
- Reyting (Elo) faqat odamlar o'rtasida; bot o'yinlari reytingsiz. Takrorlanish 3 marta bo'lganda va 50 yurish qoidasida avtomatik durang.
- Bot durang taklifini o'zi teng yoki yomon turganda qabul qiladi. Bir vaqtda bitta bot o'yini (yangisi eskisini bekor qiladi).
- Bir foydalanuvchida eng ko'pi 5 ta ochiq odamlar o'yini.

## Muammolar
- Tasdiqlanmagan: tarixdagi o'yinlarni qayta ko'rish ekrani, taxta/dona uslubi tanlovi (5-bo'limda so'raladi).

<!-- AUTO:BOSHI -->
<!-- AUTO:OXIRI -->
