import telebot
import sqlite3
import logging
import time

# Токен бота (предоставлен пользователем)
TOKEN = '8325751915:AAEtBHP1pB0lngmZtVNtrFkXJj01uWcvnjg'

# Имя канала для подписки (без @)
CHANNEL_USERNAME = 'news_mines'

# ID владельца бота (для админских функций)
OWNER_ID = '@kyniks'

# Настройка логирования
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Инициализация бота
bot = telebot.TeleBot(TOKEN)

# Подключение к базе данных SQLite
conn = sqlite3.connect('referral_bot.db', check_same_thread=False)
cursor = conn.cursor()

# Создание таблиц, если их нет
cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        balance INTEGER DEFAULT 0,
        subscribed_bonus INTEGER DEFAULT 0,
        referrer_id INTEGER,
        joined_date DATETIME DEFAULT CURRENT_TIMESTAMP
    )
''')

cursor.execute('''
    CREATE TABLE IF NOT EXISTS referrals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        referrer_id INTEGER,
        referred_id INTEGER,
        bonus INTEGER DEFAULT 3,
        awarded_date DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(referrer_id, referred_id)
    )
''')
conn.commit()

# Функция для получения username бота (для реферальной ссылки)
def get_bot_username():
    bot_info = bot.get_me()
    return bot_info.username

# Функция для проверки подписки пользователя на канал
def is_subscribed(user_id):
    try:
        member = bot.get_chat_member(f'@{CHANNEL_USERNAME}', user_id)
        return member.status in ['member', 'administrator', 'creator']
    except Exception as e:
        logger.error(f"Ошибка при проверке подписки пользователя {user_id}: {e}")
        return None

# Функция добавления нового пользователя в БД (если не существует)
def add_user_if_not_exists(user_id, username=None, referrer_id=None):
    try:
        cursor.execute('SELECT user_id FROM users WHERE user_id = ?', (user_id,))
        if cursor.fetchone() is None:
            # Новый пользователь
            cursor.execute('''
                INSERT INTO users (user_id, username, referrer_id)
                VALUES (?, ?, ?)
            ''', (user_id, username, referrer_id))
            conn.commit()

            # Если есть реферер, добавляем запись в referrals и начисляем бонус
            if referrer_id and referrer_id != user_id:
                # Проверяем, что реферер существует
                cursor.execute('SELECT user_id FROM users WHERE user_id = ?', (referrer_id,))
                if cursor.fetchone():
                    # Используем INSERT OR IGNORE для избежания дубликатов
                    cursor.execute('''
                        INSERT OR IGNORE INTO referrals (referrer_id, referred_id, bonus)
                        VALUES (?, ?, ?)
                    ''', (referrer_id, user_id, 3))
                    if cursor.rowcount > 0:
                        cursor.execute('''
                            UPDATE users SET balance = balance + 3 WHERE user_id = ?
                        ''', (referrer_id,))
                        conn.commit()
                        logger.info(f"Реферер {referrer_id} получил 3 GMP за реферала {user_id}")
        else:
            # Пользователь уже есть, обновляем username (на случай, если он сменил ник)
            cursor.execute('UPDATE users SET username = ? WHERE user_id = ?', (username, user_id))
            conn.commit()
    except sqlite3.Error as e:
        logger.error(f"Ошибка БД в add_user_if_not_exists: {e}")
        conn.rollback()

# Команда /start
@bot.message_handler(commands=['start'])
def start_message(message):
    user_id = message.from_user.id
    username = message.from_user.username
    text = message.text

    # Парсим реферальный параметр, если есть
    referrer_id = None
    if len(text.split()) > 1:
        try:
            referrer_id = int(text.split()[1])
        except ValueError:
            pass

    # Добавляем пользователя в БД (с возможным реферером)
    add_user_if_not_exists(user_id, username, referrer_id)

    # Приветствие и основное меню
    bot_name = get_bot_username()

    welcome_text = (
        f"👋 Привет, {message.from_user.first_name}!\n\n"
        f"💰 Зарабатывай GMP здесь:\n"
        f"• Подпишись на канал @{CHANNEL_USERNAME} – получи 2 GMP\n"
        f"• Приглашай друзей – за каждого друга 3 GMP\n\n"
        f"👇 Используй кнопки ниже:"
    )

    # Создаём клавиатуру
    markup = telebot.types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    btn1 = telebot.types.KeyboardButton("✅ Проверить подписку")
    btn2 = telebot.types.KeyboardButton("💰 Мой баланс")
    btn3 = telebot.types.KeyboardButton("🔗 Реферальная ссылка")
    btn4 = telebot.types.KeyboardButton("❓ Помощь")
    markup.add(btn1, btn2, btn3, btn4)

    bot.send_message(message.chat.id, welcome_text, reply_markup=markup)

# Команда /balance (кнопка)
@bot.message_handler(func=lambda message: message.text == "💰 Мой баланс" or message.text == "/balance")
def balance_command(message):
    user_id = message.from_user.id
    try:
        cursor.execute('SELECT balance FROM users WHERE user_id = ?', (user_id,))
        row = cursor.fetchone()
        if row:
            balance = row[0]
            bot.send_message(message.chat.id, f"💳 Ваш баланс: <b>{balance} GMP</b>", parse_mode='HTML')
        else:
            # Если пользователя нет в БД (на случай сбоя), добавляем
            add_user_if_not_exists(user_id, message.from_user.username)
            bot.send_message(message.chat.id, "💳 Ваш баланс: <b>0 GMP</b>", parse_mode='HTML')
    except sqlite3.Error as e:
        logger.error(f"Ошибка БД в balance_command: {e}")
        bot.send_message(message.chat.id, "❌ Произошла ошибка при получении баланса. Попробуйте позже.")

# Реферальная ссылка
@bot.message_handler(func=lambda message: message.text == "🔗 Реферальная ссылка" or message.text == "/referral")
def referral_link(message):
    user_id = message.from_user.id
    bot_name = get_bot_username()
    link = f"https://t.me/{bot_name}?start={user_id}"
    text = (
        f"🔗 Ваша реферальная ссылка:\n<code>{link}</code>\n\n"
        f"📤 Отправьте её друзьям. Когда друг перейдёт и запустит бота, вы получите 3 GMP."
    )
    bot.send_message(message.chat.id, text, parse_mode='HTML')

# Проверка подписки
@bot.message_handler(func=lambda message: message.text == "✅ Проверить подписку" or message.text == "/subscribe")
def check_subscription(message):
    user_id = message.from_user.id
    username = message.from_user.username

    # Убедимся, что пользователь есть в БД (добавим, если нет)
    add_user_if_not_exists(user_id, username)

    status = is_subscribed(user_id)

    if status is None:
        bot.send_message(message.chat.id, "❌ Не удалось проверить подписку. Возможно, бот не является администратором канала.")
        return

    if status:
        # Атомарное начисление бонуса: обновляем только если ещё не получал
        try:
            cursor.execute('''
                UPDATE users 
                SET balance = balance + 2, subscribed_bonus = 1 
                WHERE user_id = ? AND subscribed_bonus = 0
            ''', (user_id,))
            conn.commit()
            if cursor.rowcount > 0:
                bot.send_message(message.chat.id, "✅ Вы подписаны! Вам начислено <b>2 GMP</b>!", parse_mode='HTML')
            else:
                bot.send_message(message.chat.id, "✅ Вы уже получали бонус за подписку ранее.")
        except sqlite3.Error as e:
            logger.error(f"Ошибка БД при начислении бонуса за подписку: {e}")
            bot.send_message(message.chat.id, "❌ Произошла ошибка. Попробуйте позже.")
    else:
        bot.send_message(message.chat.id, f"❌ Вы не подписаны на канал @{CHANNEL_USERNAME}. Подпишитесь и нажмите снова.")

# Помощь
@bot.message_handler(func=lambda message: message.text == "❓ Помощь" or message.text == "/help")
def help_command(message):
    help_text = (
        "🤖 <b>Как зарабатывать GMP?</b>\n\n"
        f"1️⃣ Подпишитесь на канал @{CHANNEL_USERNAME} и нажмите «Проверить подписку» — получите 2 GMP.\n"
        "2️⃣ Приглашайте друзей по своей реферальной ссылке. За каждого друга, который запустит бота, вы получите 3 GMP.\n"
        "3️⃣ Следите за балансом в разделе «Мой баланс».\n\n"
        "По всем вопросам обращайтесь к владельцу: @kyniks"
    )
    bot.send_message(message.chat.id, help_text, parse_mode='HTML')

# Обработка всех остальных сообщений
@bot.message_handler(func=lambda message: True)
def echo_all(message):
    bot.reply_to(message, "Извините, я не понимаю эту команду. Используйте кнопки или /help.")

# Запуск бота
if __name__ == '__main__':
    logger.info("Бот запущен...")
    # Проверим доступ к каналу
    try:
        bot.get_chat(f'@{CHANNEL_USERNAME}')
        logger.info(f"Бот имеет доступ к каналу @{CHANNEL_USERNAME}")
    except Exception as e:
        logger.warning(f"Бот не имеет доступа к каналу @{CHANNEL_USERNAME}: {e}. Проверка подписки может не работать.")
    
    # Бесконечный опрос с обработкой ошибок
    while True:
        try:
            bot.infinity_polling(timeout=10, long_polling_timeout=5)
        except Exception as e:
            logger.error(f"Ошибка в polling: {e}")
            time.sleep(5)