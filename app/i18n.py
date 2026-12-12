"""Bot xabarlari: o'zbek (lotin) va rus tillarida."""

T = {
    "uz": {
        "welcome": "♟ <b>Shaxmat ustoz</b>ga xush kelibsiz, {name}!\n\n"
                   "Bu yerda siz:\n"
                   "• shaxmatni 0 dan o'rganasiz\n"
                   "• kompyuterga qarshi o'ynaysiz\n"
                   "• do'stlaringiz yoki tasodifiy raqib bilan bellashasiz\n\n"
                   "Boshlash uchun pastdagi tugmani bosing.",
        "btn_play": "♟ O'ynash",
        "btn_open_game": "♟ O'yinni ochish",
        "help": "<b>Buyruqlar</b>\n/start — bosh sahifa\n/play — ilovani ochish\n/top — eng kuchlilar\n"
                "/me — mening natijalarim\n/lang — tilni o'zgartirish\n/help — yordam",
        "joined": "✅ Siz o'yinga qo'shildingiz! Pastdagi tugma orqali o'yinni oching.",
        "invite_not_found": "❌ Taklif havolasi topilmadi yoki eskirgan.",
        "invite_used": "❌ Bu taklifga allaqachon boshqa kishi qo'shilgan.",
        "own_game": "Bu sizning o'zingiz yaratgan o'yin. Havolani do'stingizga yuboring.",
        "too_many_games": "❌ Sizda juda ko'p ochiq o'yinlar bor. Avval ba'zilarini tugating.",
        "friend_joined": "🎉 {name} o'yiningizga qo'shildi! O'yinni oching.",
        "top_title": "🏆 <b>Eng kuchli o'yinchilar</b>\n",
        "top_empty": "Hozircha reytingli o'yinlar yo'q. Birinchi bo'ling!",
        "me": "👤 <b>{name}</b>\nReyting: <b>{rating}</b>\nO'yinlar: {games} (g'alaba {wins}, durang {draws}, mag'lubiyat {losses})",
        "lang_pick": "Tilni tanlang:",
        "lang_set": "✅ Til o'zgartirildi.",
        "win": "🏆 Siz g'alaba qozondingiz!",
        "loss": "😔 Siz yutqazdingiz.",
        "draw": "🤝 Durang.",
        "reason": {"mate": "mat", "resign": "taslim bo'lish", "timeout": "vaqt tugadi",
                   "stalemate": "pat", "insufficient": "material yetishmaydi", "repetition": "takrorlanish",
                   "50moves": "50 yurish qoidasi", "75moves": "75 yurish qoidasi", "agreed": "kelishuv"},
        "finished": "{head}\nSabab: {reason}{delta}",
        "btn_review": "🔍 Tahlil qilish",
        "banned": "⛔ Siz bloklangansiz.",
        "admin_only": "Bu buyruq faqat adminlar uchun.",
        "stats": "📊 <b>Statistika</b>\nFoydalanuvchilar: {users} (24 soatda faol: {users_24h}, yangi: {new_users_24h})\n"
                 "O'yinlar: {games} (24 soatda: {games_24h})\nFaol: {active_games}, kutayotgan: {waiting_games}\n"
                 "Bloklangan: {banned}\nDvigatel: {engine}",
        "broadcast_usage": "Ishlatish: /broadcast xabar matni",
        "broadcast_start": "Yuborish boshlandi...",
        "broadcast_done": "✅ Yuborildi: {ok}, yetib bormadi: {fail}",
        "ban_usage": "Ishlatish: /ban 123456789",
        "ban_done": "Bajarildi.",
        "ban_nf": "Foydalanuvchi topilmadi.",
    },
    "ru": {
        "welcome": "♟ Добро пожаловать в <b>Шахматный наставник</b>, {name}!\n\n"
                   "Здесь вы можете:\n"
                   "• учиться шахматам с нуля\n"
                   "• играть против компьютера\n"
                   "• играть с друзьями или случайным соперником\n\n"
                   "Нажмите кнопку ниже, чтобы начать.",
        "btn_play": "♟ Играть",
        "btn_open_game": "♟ Открыть партию",
        "help": "<b>Команды</b>\n/start — главная\n/play — открыть приложение\n/top — лучшие игроки\n"
                "/me — мои результаты\n/lang — сменить язык\n/help — помощь",
        "joined": "✅ Вы присоединились к партии! Откройте её кнопкой ниже.",
        "invite_not_found": "❌ Ссылка-приглашение не найдена или устарела.",
        "invite_used": "❌ К этому приглашению уже присоединился другой игрок.",
        "own_game": "Это ваша собственная партия. Отправьте ссылку другу.",
        "too_many_games": "❌ У вас слишком много открытых партий. Сначала завершите некоторые.",
        "friend_joined": "🎉 {name} присоединился к вашей партии! Откройте её.",
        "top_title": "🏆 <b>Лучшие игроки</b>\n",
        "top_empty": "Пока нет рейтинговых партий. Будьте первым!",
        "me": "👤 <b>{name}</b>\nРейтинг: <b>{rating}</b>\nПартий: {games} (побед {wins}, ничьих {draws}, поражений {losses})",
        "lang_pick": "Выберите язык:",
        "lang_set": "✅ Язык изменён.",
        "win": "🏆 Вы победили!",
        "loss": "😔 Вы проиграли.",
        "draw": "🤝 Ничья.",
        "reason": {"mate": "мат", "resign": "сдача", "timeout": "время вышло",
                   "stalemate": "пат", "insufficient": "недостаточно материала", "repetition": "повторение",
                   "50moves": "правило 50 ходов", "75moves": "правило 75 ходов", "agreed": "по соглашению"},
        "finished": "{head}\nПричина: {reason}{delta}",
        "btn_review": "🔍 Разобрать партию",
        "banned": "⛔ Вы заблокированы.",
        "admin_only": "Эта команда только для администраторов.",
        "stats": "📊 <b>Статистика</b>\nПользователи: {users} (активны за 24 ч: {users_24h}, новых: {new_users_24h})\n"
                 "Партии: {games} (за 24 ч: {games_24h})\nАктивных: {active_games}, ожидают: {waiting_games}\n"
                 "Заблокировано: {banned}\nДвижок: {engine}",
        "broadcast_usage": "Использование: /broadcast текст сообщения",
        "broadcast_start": "Рассылка началась...",
        "broadcast_done": "✅ Отправлено: {ok}, не доставлено: {fail}",
        "ban_usage": "Использование: /ban 123456789",
        "ban_done": "Готово.",
        "ban_nf": "Пользователь не найден.",
    },
}


def tr(lang: str, key: str, **kw):
    table = T.get(lang) or T["uz"]
    val = table.get(key, T["uz"].get(key, key))
    return val.format(**kw) if kw and isinstance(val, str) else val
