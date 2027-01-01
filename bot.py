import time
import random
import urllib.parse
from datetime import datetime
import requests
import telebot
from telebot import types

import config
import database as db

bot = telebot.TeleBot(config.BOT_TOKEN)

user_modes = {}
waiting_feedback = {}

TEXT_AI_URL = "https://text." + "pollinations.ai/"
IMG_AI_URL = "https://image." + "pollinations.ai/prompt/"
CRYPTO_API_URL = "https://pay." + "crypt.bot/api/"

TARIFFS = {
    "7": (7, 100, 0.4, "🔹 7 дней (Недельный)"),
    "30": (30, 250, 1.0, "🔸 30 дней (Месячный)"),
    "90": (90, 600, 2.5, "👑 90 дней (Выгодный)"),
}

def setup_bot_commands():
    commands = [
        types.BotCommand("start", "🚀 Главное меню"),
        types.BotCommand("profile", "👤 Мой профиль и лимиты"),
        types.BotCommand("sub", "💎 Купить подписку (Stars / TON)"),
        types.BotCommand("support", "💬 Отзыв или жалоба"),
        types.BotCommand("terms", "📄 Правила и конфиденциальность"),
    ]
    try:
        bot.set_my_commands(commands)
    except Exception as e:
        print(f"Ошибка меню команд: {e}")

def get_main_kb(user_id: int):
    mode = user_modes.get(user_id, "chat")
    chat_label = "✅ 🧠 Режим: Чат / Задачи" if mode == "chat" else "🧠 Режим: Чат / Задачи"
    img_label = "✅ 🎨 Режим: Картинки" if mode == "image" else "🎨 Режим: Картинки"

    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton(chat_label, callback_data="mode_chat"),
        types.InlineKeyboardButton(img_label, callback_data="mode_image"),
    )
    markup.add(types.InlineKeyboardButton("💎 Купить полный доступ (Stars / TON)", callback_data="menu_sub"))
    markup.add(types.InlineKeyboardButton("👤 Мой профиль и остаток запросов", callback_data="my_profile"))
    markup.add(
        types.InlineKeyboardButton("💬 Поддержка / Отзыв", callback_data="support_menu"),
        types.InlineKeyboardButton("📄 Правила", callback_data="show_terms")
    )
    return markup

def get_tariffs_kb():
    markup = types.InlineKeyboardMarkup(row_width=1)
    for key, (days, stars, ton, title) in TARIFFS.items():
        markup.add(
            types.InlineKeyboardButton(
                f"{title} — {stars} ⭐️ / {ton} TON",
                callback_data=f"prepay_{key}"
            )
        )
    return markup

def get_consent_kb(tariff_key: str):
    days, stars, ton, _ = TARIFFS[tariff_key]
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(
        types.InlineKeyboardButton(f"✅ Согласен — Оплатить {stars} ⭐️ (Stars)", callback_data=f"paystars_{tariff_key}")
    )
    if getattr(config, "CRYPTO_PAY_TOKEN", "").strip():
        markup.add(
            types.InlineKeyboardButton(f"✅ Согласен — Оплатить {ton} TON (CryptoBot)", callback_data=f"payton_{tariff_key}")
        )
    markup.add(types.InlineKeyboardButton("❌ Отмена", callback_data="cancel_pay"))
    return markup

def get_support_kb():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("⭐ Оставить отзыв", callback_data="fb_review"),
        types.InlineKeyboardButton("⚠️ Жалоба / Вопрос", callback_data="fb_complaint"),
        types.InlineKeyboardButton("❌ Отмена", callback_data="fb_cancel")
    )
    return markup

def ask_ai_text(prompt: str) -> str:
    headers = {"User-Agent": "Mozilla/5.0"}
    models = ["openai", "mistral", "llama"]

    for attempt in range(3):
        model_name = models[attempt % len(models)]
        try:
            encoded = urllib.parse.quote("Ответь на русском языке: " + prompt[:450])
            url = f"{TEXT_AI_URL}{encoded}?model={model_name}&seed={random.randint(1, 999999)}"
            resp = requests.get(url, headers=headers, timeout=15)
            if resp.status_code == 200 and resp.text.strip():
                text_out = resp.text.strip()
                if "<!DOCTYPE html>" not in text_out and len(text_out) > 1:
                    return text_out
        except Exception:
            pass

        try:
            payload = {
                "messages": [
                    {"role": "system", "content": "Отвечай на русском языке."},
                    {"role": "user", "content": prompt}
                ],
                "model": model_name,
                "seed": random.randint(1, 999999)
            }
            resp = requests.post(TEXT_AI_URL, json=payload, headers={**headers, "Content-Type": "application/json"}, timeout=20)
            if resp.status_code == 200 and resp.text.strip():
                text_out = resp.text.strip()
                if "<!DOCTYPE html>" not in text_out and len(text_out) > 1:
                    return text_out
        except Exception:
            pass

        time.sleep(1)

    raise RuntimeError("Все бесплатные каналы ИИ заняты")

def generate_ai_image(prompt: str) -> bytes:
    clean_prompt = prompt
    for word in ("нарисуй", "сгенерируй", "создай", "картинку", "изображение", "фото"):
        if clean_prompt.lower().startswith(word):
            clean_prompt = clean_prompt[len(word):].strip(" ,:-")

    try:
        en_prompt = ask_ai_text(
            f"Translate this image description to English into a short detailed prompt for an image generator. "
            f"If it mentions a copyrighted character, describe their visual appearance in detail instead. "
            f"Reply ONLY with the English prompt, no quotes: {clean_prompt}"
        )
        if en_prompt and len(en_prompt) < 300:
            clean_prompt = en_prompt
    except Exception:
        pass

    encoded_prompt = urllib.parse.quote(clean_prompt)
    for model_name in ("flux", "turbo"):
        try:
            seed = random.randint(1, 999999)
            url = f"{IMG_AI_URL}{encoded_prompt}?width=1024&height=1024&seed={seed}&model={model_name}&nologo=true"
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
            if resp.status_code == 200 and resp.content and len(resp.content) > 5000:
                return resp.content
        except Exception:
            pass
        time.sleep(2)

    raise RuntimeError("Не удалось сгенерировать фото")

def create_ton_invoice(amount_ton: float, description: str, payload: str):
    token = getattr(config, "CRYPTO_PAY_TOKEN", "").strip()
    headers = {"Crypto-Pay-API-Token": token}
    data = {
        "asset": "TON",
        "amount": str(amount_ton),
        "description": description,
        "payload": payload,
        "expires_in": 1800
    }
    resp = requests.post(CRYPTO_API_URL + "createInvoice", headers=headers, json=data, timeout=15)
    res_json = resp.json()
    if res_json.get("ok"):
        return res_json["result"]
    return None

def check_ton_invoice_paid(invoice_id: int) -> bool:
    token = getattr(config, "CRYPTO_PAY_TOKEN", "").strip()
    headers = {"Crypto-Pay-API-Token": token}
    resp = requests.get(
        CRYPTO_API_URL + "getInvoices",
        headers=headers,
        params={"invoice_ids": str(invoice_id)},
        timeout=15
    )
    res_json = resp.json()
    if res_json.get("ok"):
        items = res_json.get("result", {}).get("items", [])
        if items and items[0].get("status") == "paid":
            return True
    return False
def get_legal_text():
    return (
        "📄 <b>Правовая информация и условия сервиса</b>\n\n"
        f"• <a href='{config.TERMS_URL}'>Пользовательское соглашение (Публичная оферта)</a>\n"
        f"• <a href='{config.PRIVACY_URL}'>Политика конфиденциальности</a>\n\n"
        "<i>Используя бота и оплачивая подписку, вы соглашаетесь с правилами сервиса и обработкой "
        "технических данных (Telegram ID и username) для учета лимитов и подписки.</i>"
    )

def send_profile_message(chat_id: int, user_id: int):
    free_left, sub_until, total_req = db.get_user_info(user_id)
    is_sub = db.has_active_sub(user_id)
    cur_mode = "🧠 Чат / Задачи" if user_modes.get(user_id, "chat") == "chat" else "🎨 Генерация картинок"

    if user_id in config.ADMIN_IDS:
        status_text = "👑 <b>Администратор (Безлимит)</b>"
    elif is_sub and sub_until:
        end_str = datetime.fromisoformat(sub_until).strftime("%d.%m.%Y %H:%M")
        status_text = f"🟢 <b>Активна до {end_str}</b>"
    else:
        status_text = "🔴 <b>Не активна</b>"

    text = (
        f"👤 <b>Ваш профиль</b>\n\n"
        f"🆔 ID: <code>{user_id}</code>\n"
        f"💎 Подписка: {status_text}\n"
        f"🎁 Бесплатных запросов осталось: <b>{free_left} из {config.FREE_REQUESTS_LIMIT}</b>\n"
        f"📊 Всего выполнено запросов: <b>{total_req}</b>\n"
        f"⚙️ Текущий режим: <b>{cur_mode}</b>\n\n"
        f"<i>Просто напишите ваш вопрос или описание картинки в чат!</i>"
    )
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=get_main_kb(user_id))

@bot.message_handler(commands=['start'])
def cmd_start(message):
    uid = message.from_user.id
    waiting_feedback.pop(uid, None)
    db.add_user(uid)
    user_modes.setdefault(uid, "chat")

    welcome_text = (
        "👋 <b>Привет! Я универсальный ИИ-ассистент.</b>\n\n"
        "🧠 <b>В режиме «Чат / Задачи»:</b> решаю примеры, пишу код, сочинения и отвечаю на любые вопросы.\n"
        "🎨 <b>В режиме «Картинки»:</b> создаю уникальные изображения по вашему описанию (достаточно написать <i>«Нарисуй...»</i>).\n\n"
        f"🎁 Вам доступно <b>{config.FREE_REQUESTS_LIMIT} бесплатных запроса</b> для теста!\n"
        "<i>Выберите режим ниже или сразу напишите запрос в чат.</i>"
    )
    bot.send_message(message.chat.id, welcome_text, parse_mode="HTML", reply_markup=get_main_kb(uid))

@bot.message_handler(commands=['profile'])
def cmd_profile(message):
    send_profile_message(message.chat.id, message.from_user.id)

@bot.message_handler(commands=['sub'])
def cmd_sub(message):
    bot.send_message(
        message.chat.id,
        "💎 <b>Выберите тариф полного безлимитного доступа:</b>\n\n"
        "Оплата доступна через <b>Telegram Stars (⭐️)</b> или криптовалюту <b>TON</b>.",
        parse_mode="HTML",
        reply_markup=get_tariffs_kb()
    )

@bot.message_handler(commands=['terms'])
def cmd_terms(message):
    bot.send_message(message.chat.id, get_legal_text(), parse_mode="HTML", disable_web_page_preview=True)

@bot.message_handler(commands=['support'])
def cmd_support(message):
    bot.send_message(
        message.chat.id,
        "💬 <b>Обратная связь</b>\n\nВыберите тему обращения:",
        parse_mode="HTML",
        reply_markup=get_support_kb()
    )

@bot.callback_query_handler(func=lambda call: call.data in ("mode_chat", "mode_image"))
def switch_mode(call):
    uid = call.from_user.id
    new_mode = "chat" if call.data == "mode_chat" else "image"
    user_modes[uid] = new_mode

    mode_desc = (
        "🧠 Включен режим <b>«Чат / Задачи»</b>.\nНапишите любой вопрос, задачу или просьбу написать текст!"
        if new_mode == "chat"
        else "🎨 Включен режим <b>«Генерация картинок»</b>.\nОпишите, что нужно нарисовать (например: <i>леопард бегущий по воде</i>)!"
    )
    try:
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=get_main_kb(uid))
    except Exception:
        pass
    bot.send_message(call.message.chat.id, mode_desc, parse_mode="HTML")
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == "my_profile")
def cb_profile(call):
    bot.answer_callback_query(call.id)
    send_profile_message(call.message.chat.id, call.from_user.id)

@bot.callback_query_handler(func=lambda call: call.data == "show_terms")
def cb_terms(call):
    bot.send_message(call.message.chat.id, get_legal_text(), parse_mode="HTML", disable_web_page_preview=True)
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == "menu_sub")
def cb_menu_sub(call):
    bot.send_message(
        call.message.chat.id,
        "💎 <b>Выберите тариф полного доступа:</b>\n\n"
        "• Безлимитные запросы к ИИ-чату и решению задач\n"
        "• Безлимитная генерация картинок\n"
        "• При повторной покупке дни суммируются!",
        parse_mode="HTML",
        reply_markup=get_tariffs_kb()
    )
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("prepay_"))
def cb_prepay_consent(call):
    tariff_key = call.data.split("_")[1]
    days, stars, ton, title = TARIFFS[tariff_key]

    text = (
        f"📋 <b>Подтверждение перед оплатой</b>\n\n"
        f"• Тариф: <b>{title}</b>\n"
        f"• Стоимость: <b>{stars} ⭐️</b> или <b>{ton} TON</b>\n\n"
        f"Перед оплатой подтвердите согласие с правилами:\n"
        f"1️⃣ <a href='{config.TERMS_URL}'>Пользовательским соглашением</a> (цифровой доступ предоставляется мгновенно и возврату после активации не подлежит)\n"
        f"2️⃣ <a href='{config.PRIVACY_URL}'>Политикой конфиденциальности</a>"
    )
    bot.send_message(
        call.message.chat.id,
        text,
        parse_mode="HTML",
        disable_web_page_preview=True,
        reply_markup=get_consent_kb(tariff_key)
    )
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == "cancel_pay")
def cb_cancel_pay(call):
    bot.edit_message_text("❌ Оплата отменена.", call.message.chat.id, call.message.message_id)
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("paystars_"))
def cb_pay_stars(call):
    tariff_key = call.data.split("_")[1]
    days, stars, _, _ = TARIFFS[tariff_key]

    prices = [types.LabeledPrice(label=f"Подписка на {days} дней", amount=stars)]
    bot.send_invoice(
        chat_id=call.message.chat.id,
        title=f"Полный доступ к ИИ ({days} дн.)",
        description=f"Безлимитный чат, решение задач и генерация картинок на {days} дней.",
        invoice_payload=f"sub_{days}",
        provider_token="",
        currency="XTR",
        prices=prices
    )
    bot.answer_callback_query(call.id)

@bot.pre_checkout_query_handler(func=lambda query: True)
def checkout_handler(pre_checkout_query):
    bot.answer_pre_checkout_query(pre_checkout_query.id, ok=True)

@bot.message_handler(content_types=['successful_payment'])
def successful_payment_handler(message):
    days = int(message.successful_payment.invoice_payload.split("_")[1])
    end_str = db.give_subscription(message.from_user.id, days=days)
    bot.send_message(
        message.chat.id,
        f"🎉 <b>Оплата в Stars прошла успешно!</b>\n"
        f"Подписка активна до <b>{end_str}</b>. Приятного использования!",
        parse_mode="HTML",
        reply_markup=get_main_kb(message.from_user.id)
    )
@bot.callback_query_handler(func=lambda call: call.data.startswith("payton_"))
def cb_pay_ton(call):
    tariff_key = call.data.split("_")[1]
    days, _, ton, title = TARIFFS[tariff_key]
    uid = call.from_user.id

    inv = create_ton_invoice(
        amount_ton=ton,
        description=f"Подписка ИИ-бот ({days} дн.) для ID {uid}",
        payload=f"{uid}_{days}"
    )
    if not inv:
        bot.send_message(
            call.message.chat.id,
            "⚠️ Не удалось создать счет в TON. Проверьте токен CryptoBot или оплатите через Telegram Stars.",
            parse_mode="HTML"
        )
        bot.answer_callback_query(call.id)
        return

    pay_url = inv["bot_invoice_url"]
    invoice_id = inv["invoice_id"]

    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton(f"💎 Оплатить {ton} TON в CryptoBot", url=pay_url),
        types.InlineKeyboardButton("🔄 Я оплатил — Проверить перевод", callback_data=f"chkton_{invoice_id}_{days}")
    )
    bot.send_message(
        call.message.chat.id,
        f"💎 <b>Счет на оплату в TON создан!</b>\n\n"
        f"• Тариф: <b>{title}</b>\n"
        f"• Сумма: <b>{ton} TON</b>\n\n"
        f"1. Нажмите кнопку <b>«Оплатить в CryptoBot»</b> и завершите перевод.\n"
        f"2. Вернитесь сюда и нажмите <b>«🔄 Я оплатил — Проверить перевод»</b>.",
        parse_mode="HTML",
        reply_markup=kb
    )
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("chkton_"))
def cb_check_ton(call):
    parts = call.data.split("_")
    invoice_id = int(parts[1])
    days = int(parts[2])
    uid = call.from_user.id

    if check_ton_invoice_paid(invoice_id):
        end_str = db.give_subscription(uid, days=days)
        bot.edit_message_text(
            f"🎉 <b>Оплата в TON подтверждена!</b>\n"
            f"Подписка активна до <b>{end_str}</b>. Приятного использования!",
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            parse_mode="HTML"
        )
        bot.answer_callback_query(call.id, "✅ Оплата подтверждена!")
    else:
        bot.answer_callback_query(call.id, "⏳ Оплата пока не поступила. Попробуйте через 5 секунд!", show_alert=True)

@bot.callback_query_handler(func=lambda call: call.data == "support_menu")
def cb_support_menu(call):
    bot.send_message(
        call.message.chat.id,
        "💬 <b>Обратная связь</b>\n\nВыберите тему обращения:",
        parse_mode="HTML",
        reply_markup=get_support_kb()
    )
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("fb_"))
def cb_feedback_type(call):
    action = call.data.split("_")[1]
    uid = call.from_user.id

    if action == "cancel":
        waiting_feedback.pop(uid, None)
        bot.send_message(call.message.chat.id, "❌ Обращение отменено.")
    elif action == "review":
        waiting_feedback[uid] = "⭐ ОТЗЫВ"
        bot.send_message(call.message.chat.id, "✍️ Напишите ваш <b>отзыв</b> следующим сообщением:", parse_mode="HTML")
    elif action == "complaint":
        waiting_feedback[uid] = "⚠️ ЖАЛОБА / ВОПРОС"
        bot.send_message(call.message.chat.id, "✍️ Опишите ваш <b>вопрос или проблему</b> следующим сообщением:", parse_mode="HTML")
    bot.answer_callback_query(call.id)

@bot.message_handler(func=lambda message: True)
def handle_all_messages(message):
    if not message.text:
        return

    uid = message.from_user.id
    text = message.text.strip()

    # Ответ любого из админов через свайп
    if uid in config.ADMIN_IDS and message.reply_to_message:
        orig_text = message.reply_to_message.text or ""
        if "ID:" in orig_text:
            try:
                target_id = int(orig_text.split("ID:")[1].split()[0].strip())
                bot.send_message(
                    target_id,
                    f"📩 <b>Ответ от поддержки:</b>\n\n{text}",
                    parse_mode="HTML"
                )
                bot.send_message(uid, "✅ Ответ успешно отправлен!")
                return
            except Exception as e:
                bot.send_message(uid, f"⚠️ Ошибка отправки ответа: {e}")
                return

    # Рассылка нового обращения всем админам
    if uid in waiting_feedback:
        fb_type = waiting_feedback.pop(uid)
        username = f"@{message.from_user.username}" if message.from_user.username else "без юзернейма"
        admin_msg = (
            f"📬 <b>Новое обращение ({fb_type})</b>\n"
            f"👤 От: {message.from_user.first_name} ({username})\n"
            f"🆔 ID: {uid}\n\n"
            f"💬 <b>Текст:</b>\n{text}\n\n"
            f"<i>💡 Чтобы ответить, сделайте свайп (Ответить) на это сообщение.</i>"
        )
        for admin_id in config.ADMIN_IDS:
            try:
                bot.send_message(admin_id, admin_msg, parse_mode="HTML")
            except Exception:
                pass
        bot.send_message(message.chat.id, "✅ <b>Спасибо! Ваше сообщение передано поддержке.</b>", parse_mode="HTML")
        return

    allowed, access_mode = db.can_make_request(uid)
    if not allowed:
        bot.send_message(
            message.chat.id,
            "🔒 <b>Ваши 3 бесплатных запроса закончились!</b>\n\n"
            "Оформите подписку через <b>Telegram Stars (⭐️)</b> или <b>TON</b>, чтобы пользоваться чатом и генерацией картинок без ограничений.",
            parse_mode="HTML",
            reply_markup=get_tariffs_kb()
        )
        return

    cur_mode = user_modes.get(uid, "chat")
    if text.lower().startswith(("нарисуй", "сгенерируй", "создай картинку", "создай фото")):
        cur_mode = "image"

    if cur_mode == "chat":
        wait_msg = bot.send_message(message.chat.id, "🧠 <i>Думаю над ответом...</i>", parse_mode="HTML")
        try:
            answer = ask_ai_text(text)
            db.consume_request(uid, access_mode)
            for i in range(0, len(answer), 4000):
                chunk = answer[i:i + 4000]
                if i == 0:
                    bot.edit_message_text(chunk, message.chat.id, wait_msg.message_id)
                else:
                    bot.send_message(message.chat.id, chunk)
        except Exception as e:
            print(f"Ошибка чата: {e}")
            bot.edit_message_text(
                "⚠️ Сервис ИИ временно перегружен. Попробуйте повторить запрос через 10 секунд (попытка не списана).",
                message.chat.id,
                wait_msg.message_id
            )
    else:
        wait_msg = bot.send_message(message.chat.id, "🎨 <i>Рисую картинку, это займет 5–15 секунд...</i>", parse_mode="HTML")
        try:
            img_bytes = generate_ai_image(text)
            db.consume_request(uid, access_mode)
            bot.delete_message(message.chat.id, wait_msg.message_id)
            bot.send_photo(
                message.chat.id,
                img_bytes,
                caption=f"🎨 <b>Готово!</b>\nЗапрос: <i>{text}</i>",
                parse_mode="HTML"
            )
        except Exception as e:
            print(f"Ошибка картинки: {e}")
            bot.edit_message_text(
                "⚠️ Не удалось сгенерировать изображение. Попробуйте изменить описание (попытка не списана).",
                message.chat.id,
                wait_msg.message_id
            )

if __name__ == "__main__":
    db.init_db()
    setup_bot_commands()
    print("AI-бот с поддержкой нескольких админов запущен!")
    bot.infinity_polling(timeout=20, long_polling_timeout=10)
