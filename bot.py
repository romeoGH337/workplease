# bot.py
import os
import re
import time
import logging
from urllib.parse import urlencode, urlparse, parse_qs
import requests
from bs4 import BeautifulSoup
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
    ConversationHandler,
)

# === НАСТРОЙКИ ===
TOKEN = "8180631848:AAHEmgLPC91kIktbkv6p3GPydWV7BTuqT7k"
CHECK_INTERVAL = 60  # секунд между проверками новых объявлений

# Состояния для ConversationHandler
ADD_LINK, SET_PRICE_RANGE, SET_KEYWORD, PARSE_NOW = range(4)

# === ХРАНИЛИЩЕ ДАННЫХ ПОЛЬЗОВАТЕЛЯ ===
user_data = {}

# === ЛОГИРОВАНИЕ ===
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)


# === ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ===

def extract_product_info(soup):
    """Извлекает список объявлений из страницы Kufar"""
    items = []
    for card in soup.select("section[data-name='list'] a[href^='https://kufar.by/item/']"):
        try:
            title = card.select_one("h3").get_text(strip=True) if card.select_one("h3") else "Без названия"
            price_tag = card.select_one("p[font-weight='700']")
            price = price_tag.get_text(strip=True) if price_tag else "Цена не указана"
            link = card["href"].split("?")[0]
            desc = " ".join([p.get_text(strip=True) for p in card.select("p")])
            items.append({"title": title, "price": price, "link": link, "desc": desc})
        except Exception as e:
            logger.warning(f"Ошибка при парсинге карточки: {e}")
    return items


def parse_kufar(url, min_price=None, max_price=None, keyword=None):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    }
    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        items = extract_product_info(soup)

        # Фильтрация по цене
        filtered_items = []
        for item in items:
            try:
                price_clean = re.sub(r"[^\d]", "", item["price"])
                price_num = int(price_clean) if price_clean else 0
                in_price_range = True
                if min_price is not None and price_num < min_price:
                    in_price_range = False
                if max_price is not None and price_num > max_price:
                    in_price_range = False
                if not in_price_range:
                    continue
            except:
                pass  # если не удалось распарсить цену — пропускаем фильтр

            # Фильтрация по ключевому слову
            text_to_search = (item["title"] + " " + item["desc"]).lower()
            if keyword and keyword.lower() not in text_to_search:
                continue

            filtered_items.append(item)

        return filtered_items
    except Exception as e:
        logger.error(f"Ошибка при парсинге {url}: {e}")
        return []


# === КОМАНДЫ И ОБРАБОТЧИКИ ===

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id not in user_data:
        user_data[user_id] = {"links": [], "min_price": None, "max_price": None, "keyword": None}

    keyboard = [
        [KeyboardButton("🔗 Добавить ссылку"), KeyboardButton("💰 Указать цену")],
        [KeyboardButton("🔍 Задать ключевое слово"), KeyboardButton("▶️ Запустить парсинг")],
        [KeyboardButton("📊 Статус")],
    ]
    reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
    await update.message.reply_text(
        "Привет! Я бот для парсинга Kufar.by 🛠️\n\n"
        "Выбери действие ниже 👇", reply_markup=reply_markup
    )


async def add_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Отправьте ссылку с Kufar.by для отслеживания 🔗")
    return ADD_LINK


async def save_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    url = update.message.text.strip()
    if not url.startswith("https://kufar.by/"):
        await update.message.reply_text("❌ Это не ссылка Kufar.by! Попробуйте снова.")
        return ADD_LINK

    user_id = update.effective_user.id
    user_data[user_id]["links"].append(url)
    await update.message.reply_text(f"✅ Ссылка добавлена!\n\nМожно добавить ещё или нажмите «Назад» в меню.")
    return ConversationHandler.END


async def set_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Введите диапазон цен в формате:\n\n"
        "`мин макс` (например: 100 5000)\n\n"
        "Если хотите только минимальную — напишите `100 -`\n"
        "Только максимальную — `- 10000`",
        parse_mode="Markdown"
    )
    return SET_PRICE_RANGE


async def save_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    user_id = update.effective_user.id

    try:
        parts = text.split()
        if len(parts) == 2:
            min_str, max_str = parts
            min_price = int(min_str) if min_str != "-" else None
            max_price = int(max_str) if max_str != "-" else None
        else:
            raise ValueError

        user_data[user_id]["min_price"] = min_price
        user_data[user_id]["max_price"] = max_price
        await update.message.reply_text("✅ Диапазон цен сохранён!")
    except:
        await update.message.reply_text("❌ Неверный формат! Попробуйте снова.")
        return SET_PRICE_RANGE

    return ConversationHandler.END


async def set_keyword(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Введите ключевое слово для поиска в названии или описании 🔍")
    return SET_KEYWORD


async def save_keyword(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user_data[user_id]["keyword"] = update.message.text.strip()
    await update.message.reply_text("✅ Ключевое слово сохранено!")
    return ConversationHandler.END


async def show_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    data = user_data[user_id]
    links = "\n".join(data["links"]) if data["links"] else "Нет"
    min_p = data["min_price"] if data["min_price"] is not None else "—"
    max_p = data["max_price"] if data["max_price"] is not None else "—"
    keyword = data["keyword"] if data["keyword"] else "—"

    msg = (
        f"📋 Ваши настройки:\n\n"
        f"🔗 Ссылки:\n{links}\n\n"
        f"💰 Цена: от {min_p} до {max_p}\n"
        f"🔍 Ключевое слово: {keyword}"
    )
    await update.message.reply_text(msg)


async def parse_now(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    data = user_data[user_id]

    if not data["links"]:
        await update.message.reply_text("❌ Сначала добавьте хотя бы одну ссылку!")
        return

    await update.message.reply_text("🔍 Начинаю парсинг... Это может занять минуту.")

    total_found = 0
    for url in data["links"]:
        items = parse_kufar(
            url,
            min_price=data["min_price"],
            max_price=data["max_price"],
            keyword=data["keyword"]
        )
        total_found += len(items)
        for item in items[:5]:  # отправляем максимум 5 первых
            await update.message.reply_text(
                f"📌 {item['title']}\n"
                f"💵 {item['price']}\n"
                f"🔗 {item['link']}"
            )
        time.sleep(1)  # чтобы не забанили

    if total_found == 0:
        await update.message.reply_text("📭 Ничего не найдено по вашим фильтрам.")
    else:
        await update.message.reply_text(f"✅ Найдено {total_found} объявлений (показано до 5 на ссылку).")


# === ПИНГ-ОБРАБОТЧИК ДЛЯ RENDER ===
async def ping(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🏓 Pong! Бот жив.")

# === ОСНОВНАЯ ФУНКЦИЯ ===
def main():
    application = Application.builder().token(TOKEN).build()

    # Conversation handlers
    conv_link = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("^🔗 Добавить ссылку$"), add_link)],
        states={ADD_LINK: [MessageHandler(filters.TEXT & ~filters.COMMAND, save_link)]},
        fallbacks=[CommandHandler("start", start)],
    )

    conv_price = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("^💰 Указать цену$"), set_price)],
        states={SET_PRICE_RANGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, save_price)]},
        fallbacks=[CommandHandler("start", start)],
    )

    conv_keyword = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("^🔍 Задать ключевое слово$"), set_keyword)],
        states={SET
