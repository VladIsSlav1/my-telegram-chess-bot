import telebot
from telebot import types
import requests
from datetime import datetime
import sqlite3

TOKEN = "8513730297:AAFm1BK9HWvjZqzYtg9ZkUb2fYiXIprbAbc"
bot = telebot.TeleBot(TOKEN)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
}

CHESS_DAILY = "https://api.chess.com/pub/puzzle"
CHESS_RANDOM = "https://api.chess.com/pub/puzzle/random"

conn = sqlite3.connect("chess.db", check_same_thread=False)
cur = conn.cursor()
cur.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    solved_count INTEGER DEFAULT 0
)
""")
conn.commit()

CURRENT_PUZZLES = {}

def get_correct_moves_from_pgn(pgn_text):
    lines = pgn_text.strip().split("\n")

    for line in lines:
        line_strip = line.strip()

        parts = line_strip.split(".")
        if len(parts) > 1 and parts[0].isdigit():
            return line_strip
    return None

def normal(text: str) -> str:
    return "".join(text.lower().split())

def save_solved(user_id, username):
    cur.execute("SELECT solved_count FROM users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()

    if row:
        cur.execute("UPDATE users SET solved_count = solved_count + 1 WHERE user_id = ?", (user_id,))
    else:
        cur.execute("INSERT INTO users(user_id, username, solved_count) VALUES (?, ?, 1)", (user_id, username))

    conn.commit()


def send_chess_puzzle(chat_id, url):
    try:
        r = requests.get(url, headers=HEADERS)
        data = r.json()

        title = data.get("title", "Chess Puzzle")
        publish_raw = data.get("publish_time")
        if publish_raw:
            publish_time = datetime.utcfromtimestamp(publish_raw).strftime("%Y-%m-%d %H:%M:%S UTC")
        else:
            publish_time = "Нет данных"
        fen = data.get("fen", "Нет FEN")
        pgn = data.get("pgn", "Нет PGN")
        puzzle_url = data.get("url", "https://www.chess.com")
        image_url = data.get("image") or data.get("heroImage")

        correct_moves = get_correct_moves_from_pgn(pgn)

        CURRENT_PUZZLES[chat_id] = {
            "correct_moves": correct_moves,
            "title": title
        }

        msg = (
            f"♟ <b>{title}</b>\n\n"
            f"🔗 <a href='{puzzle_url}'>Открыть на Chess.com</a>\n\n"
            f"🗓 Опубликовано: {publish_time}\n\n"
            f"✍ Напиши правильные ходы, чтобы решить задачку:"
        )

        bot.send_photo(chat_id, image_url, caption=msg, parse_mode="html")

    except Exception as e:
        bot.send_message(chat_id, f"❌ Ошибка загрузки задачки:\n{e}")

@bot.message_handler(commands=['start'])
def start_message(message):
    markup = types.ReplyKeyboardMarkup()
    btn1 = types.KeyboardButton('/task')
    btn2 = types.KeyboardButton('/task_random')
    btn3 = types.KeyboardButton('/top')
    markup.add(btn1, btn2, btn3)

    bot.send_message(
        message.chat.id,
        f'Здравствуйте, <b>{message.from_user.first_name}!</b> 👋\n\n'
        'Я <b>Шахматный</b> Telegram-бот.\n'
        'Выберите задачку в меню 👇\n',
        parse_mode='html',
        reply_markup=markup
    )


@bot.message_handler(commands=['help'])
def help_message(message):
    bot.send_message(
        message.chat.id,
        "<b>Помощь:</b>\n"
        "- /start — перезапуск\n"
        "- /task — ежедневная задачка\n"
        "- /task_random — случайная\n"
        "- Просто отправь ходы, чтобы решить задачку\n"
        "- /top — топ игроков",
        parse_mode='html'
    )


@bot.message_handler(commands=['task'])
def task_message(message):
    bot.send_message(message.chat.id, "♟ Загружаю ежедневную задачку...")
    send_chess_puzzle(message.chat.id, CHESS_DAILY)


@bot.message_handler(commands=['task_random'])
def task_random_message(message):
    bot.send_message(message.chat.id, "🎲 Выбираю случайную задачку...")
    send_chess_puzzle(message.chat.id, CHESS_RANDOM)


@bot.message_handler(commands=['top'])
def top_message(message):
    cur.execute("SELECT username, solved_count FROM users ORDER BY solved_count DESC LIMIT 5")
    rows = cur.fetchall()

    if not rows:
        bot.send_message(message.chat.id, "Пока никто не решил ни одной задачки.")
        return

    text = "🏆 <b>Топ 5 игроков:</b>\n\n"
    for i, row in enumerate(rows, 1):
        user, count = row
        text += f"{i}. <b>{user}</b> — {count} решено\n"

    bot.send_message(message.chat.id, text, parse_mode="html")


@bot.message_handler(content_types=['text'])
def check_moves(message):
    chat_id = message.chat.id
    user_text = message.text.strip()

    if chat_id not in CURRENT_PUZZLES:
        return

    puzzle = CURRENT_PUZZLES[chat_id]
    correct = puzzle["correct_moves"]

    if correct is None:
        bot.send_message(chat_id, "⚠ У этой задачки нет ходов для проверки.")
        return

    clean_user = normal(user_text)
    clean_correct = normal(correct)

    if clean_user == clean_correct:
        bot.send_message(chat_id, "✔ <b>Правильно!</b> Отличное решение! ♟", parse_mode="html")

        save_solved(message.from_user.id, message.from_user.username or "user")
        del CURRENT_PUZZLES[chat_id]

    else:
        markup = types.InlineKeyboardMarkup()
        btn = types.InlineKeyboardButton("Показать правильные ходы", callback_data="show_answer")
        markup.add(btn)

        bot.send_message(
            chat_id,
            "❌ <b>Неверно.</b> Попробуй ещё раз!\n"
            "Или посмотри правильный ответ 👇",
            parse_mode="html",
            reply_markup=markup
        )


@bot.callback_query_handler(func=lambda call: call.data == "show_answer")
def callback_show_answer(call):
    chat_id = call.message.chat.id
    correct = CURRENT_PUZZLES.get(chat_id, {}).get("correct_moves", "Нет данных")

    bot.send_message(chat_id, f"✔ <b>Правильные ходы:</b>\n{correct}", parse_mode="html")

print("Бот включен...")
bot.polling(non_stop=True)