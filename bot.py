import logging
import random
import sqlite3
import time

from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
)
from telegram.request import HTTPXRequest
from telegram.error import TelegramError

load_dotenv()
TOKEN = "8599178832:AAGNIncuxs4pjhgw2NWNvRzJ-5jsilvuuEw"

ADMIN_IDS = [8730414062, 8743641721]  # Укажи свои Telegram ID
custom_names = {}

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO
)
logger = logging.getLogger(__name__)

mango_cooldown = {}

# -------------------------------------------------------------------
#  БАЗА ДАННЫХ
# -------------------------------------------------------------------
def init_db():
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            balance INTEGER DEFAULT 0,
            coins INTEGER DEFAULT 0,
            boost_multiplier REAL DEFAULT 1.0,
            boost_expiry INTEGER DEFAULT 0,
            last_daily TEXT DEFAULT '',
            casino_refund INTEGER DEFAULT 0,
            cooldown_reduced INTEGER DEFAULT 0,
            daily_multiplier INTEGER DEFAULT 1,
            give_no_fee INTEGER DEFAULT 0,
            rank TEXT DEFAULT 'Обычный',
            casino_win_chance REAL DEFAULT 0.5
        )
    ''')
    c.execute('CREATE TABLE IF NOT EXISTS banned (user_id INTEGER PRIMARY KEY)')
    c.execute('CREATE TABLE IF NOT EXISTS chats (chat_id INTEGER PRIMARY KEY)')
    c.execute('CREATE TABLE IF NOT EXISTS promocodes (code TEXT PRIMARY KEY, reward INTEGER, uses_left INTEGER)')
    c.execute('CREATE TABLE IF NOT EXISTS used_promocodes (user_id INTEGER, code TEXT, PRIMARY KEY (user_id, code))')
    c.execute('CREATE TABLE IF NOT EXISTS vault (user_id INTEGER PRIMARY KEY, code TEXT, balance INTEGER DEFAULT 0, last_interest INTEGER DEFAULT 0)')
    c.execute('CREATE TABLE IF NOT EXISTS debts (user_id INTEGER PRIMARY KEY, amount INTEGER, due_time INTEGER)')
    c.execute('CREATE TABLE IF NOT EXISTS coin_debts (user_id INTEGER PRIMARY KEY, amount INTEGER, due_time INTEGER)')

    c.execute("PRAGMA table_info(users)")
    columns = [col[1] for col in c.fetchall()]
    needed = {
        'boost_multiplier': 'REAL DEFAULT 1.0', 'boost_expiry': 'INTEGER DEFAULT 0',
        'last_daily': 'TEXT DEFAULT ""', 'casino_refund': 'INTEGER DEFAULT 0',
        'cooldown_reduced': 'INTEGER DEFAULT 0', 'daily_multiplier': 'INTEGER DEFAULT 1',
        'give_no_fee': 'INTEGER DEFAULT 0', 'rank': 'TEXT DEFAULT "Обычный"',
        'coins': 'INTEGER DEFAULT 0', 'casino_win_chance': 'REAL DEFAULT 0.5'
    }
    for col, def_val in needed.items():
        if col not in columns:
            c.execute(f"ALTER TABLE users ADD COLUMN {col} {def_val}")
    conn.commit()
    conn.close()

def get_user_balance(user_id: int) -> int:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT balance FROM users WHERE user_id = ?', (user_id,))
    result = c.fetchone()
    if result is None:
        c.execute('INSERT INTO users (user_id, balance) VALUES (?, ?)', (user_id, 0))
        conn.commit()
        bal = 0
    else:
        bal = result[0]
    conn.close()
    return bal

def get_user_coins(user_id: int) -> int:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT coins FROM users WHERE user_id = ?', (user_id,))
    result = c.fetchone()
    if result is None:
        c.execute('INSERT INTO users (user_id, coins) VALUES (?, ?)', (user_id, 0))
        conn.commit()
        bal = 0
    else:
        bal = result[0] or 0
    conn.close()
    return bal

def update_balance(user_id: int, delta: int) -> int:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    current = get_user_balance(user_id)
    new_balance = current + delta
    c.execute('UPDATE users SET balance = ? WHERE user_id = ?', (new_balance, user_id))
    conn.commit()
    conn.close()
    return new_balance

def update_coins(user_id: int, delta: int) -> int:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    current = get_user_coins(user_id)
    new_coins = current + delta
    c.execute('UPDATE users SET coins = ? WHERE user_id = ?', (new_coins, user_id))
    conn.commit()
    conn.close()
    return new_coins

def set_balance(user_id: int, new_balance: int) -> int:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('UPDATE users SET balance = ? WHERE user_id = ?', (new_balance, user_id))
    conn.commit()
    conn.close()
    return new_balance

def set_coins(user_id: int, new_coins: int) -> int:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('UPDATE users SET coins = ? WHERE user_id = ?', (new_coins, user_id))
    conn.commit()
    conn.close()
    return new_coins

def get_top_users(limit: int = 10):
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT user_id, balance FROM users ORDER BY balance DESC LIMIT ?', (limit,))
    results = c.fetchall()
    conn.close()
    return results

def get_top_coins(limit: int = 10):
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT user_id, coins FROM users ORDER BY coins DESC LIMIT ?', (limit,))
    results = c.fetchall()
    conn.close()
    return results

def get_user_rank(user_id: int) -> str:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT rank FROM users WHERE user_id = ?', (user_id,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else 'Обычный'

def set_user_rank(user_id: int, rank: str):
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('UPDATE users SET rank = ? WHERE user_id = ?', (rank, user_id))
    conn.commit()
    conn.close()

def get_casino_win_chance(user_id: int) -> float:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT casino_win_chance FROM users WHERE user_id = ?', (user_id,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else 0.5

def set_casino_win_chance(user_id: int, chance: float):
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('UPDATE users SET casino_win_chance = ? WHERE user_id = ?', (chance, user_id))
    conn.commit()
    conn.close()

def is_banned(user_id: int) -> bool:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT 1 FROM banned WHERE user_id = ?', (user_id,))
    res = c.fetchone()
    conn.close()
    return res is not None

def ban_user(user_id: int):
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('INSERT OR IGNORE INTO banned (user_id) VALUES (?)', (user_id,))
    c.execute('UPDATE users SET balance = 0, coins = 0 WHERE user_id = ?', (user_id,))
    conn.commit()
    conn.close()

def unban_user(user_id: int):
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('DELETE FROM banned WHERE user_id = ?', (user_id,))
    conn.commit()
    conn.close()

def add_chat(chat_id: int):
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('INSERT OR IGNORE INTO chats (chat_id) VALUES (?)', (chat_id,))
    conn.commit()
    conn.close()

def get_all_chats():
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT chat_id FROM chats')
    chats = [row[0] for row in c.fetchall()]
    conn.close()
    return chats

def get_boost(user_id: int) -> float:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT boost_multiplier, boost_expiry FROM users WHERE user_id = ?', (user_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        return 1.0
    mult, expiry = row
    now = int(time.time())
    if expiry > 0 and now > expiry:
        c.execute('UPDATE users SET boost_multiplier = 1.0, boost_expiry = 0 WHERE user_id = ?', (user_id,))
        conn.commit()
        mult = 1.0
    conn.close()
    return mult

def set_boost(user_id: int, multiplier: float, duration_seconds: int):
    expiry = int(time.time()) + duration_seconds
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('UPDATE users SET boost_multiplier = ?, boost_expiry = ? WHERE user_id = ?', (multiplier, expiry, user_id))
    conn.commit()
    conn.close()

def can_get_daily(user_id: int) -> bool:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT last_daily FROM users WHERE user_id = ?', (user_id,))
    row = c.fetchone()
    if not row:
        c.execute('INSERT INTO users (user_id) VALUES (?)', (user_id,))
        conn.commit()
        row = ('',)
    last = row[0]
    today = time.strftime('%Y-%m-%d')
    if last != today:
        c.execute('UPDATE users SET last_daily = ? WHERE user_id = ?', (today, user_id))
        conn.commit()
        conn.close()
        return True
    conn.close()
    return False

def has_cooldown_reduced(user_id: int) -> bool:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT cooldown_reduced FROM users WHERE user_id = ?', (user_id,))
    row = c.fetchone()
    conn.close()
    return row and row[0] == 1

def set_cooldown_reduced(user_id: int):
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('UPDATE users SET cooldown_reduced = 1 WHERE user_id = ?', (user_id,))
    conn.commit()
    conn.close()

def get_daily_multiplier(user_id: int) -> int:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT daily_multiplier FROM users WHERE user_id = ?', (user_id,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else 1

def set_daily_multiplier(user_id: int, multiplier: int):
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('UPDATE users SET daily_multiplier = ? WHERE user_id = ?', (multiplier, user_id))
    conn.commit()
    conn.close()

def has_give_no_fee(user_id: int) -> bool:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT give_no_fee FROM users WHERE user_id = ?', (user_id,))
    row = c.fetchone()
    conn.close()
    return row and row[0] == 1

def set_give_no_fee(user_id: int):
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('UPDATE users SET give_no_fee = 1 WHERE user_id = ?', (user_id,))
    conn.commit()
    conn.close()

def has_casino_refund(user_id: int) -> bool:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT casino_refund FROM users WHERE user_id = ?', (user_id,))
    row = c.fetchone()
    conn.close()
    return row and row[0] == 1

def set_casino_refund(user_id: int, value: int):
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('UPDATE users SET casino_refund = ? WHERE user_id = ?', (value, user_id))
    conn.commit()
    conn.close()

def create_promocode(code: str, reward: int, uses: int) -> bool:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    try:
        c.execute('INSERT INTO promocodes (code, reward, uses_left) VALUES (?, ?, ?)', (code, reward, uses))
        conn.commit()
        conn.close()
        return True
    except sqlite3.IntegrityError:
        conn.close()
        return False

def remove_promocode(code: str) -> bool:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('DELETE FROM promocodes WHERE code = ?', (code,))
    deleted = c.rowcount > 0
    conn.commit()
    conn.close()
    return deleted

def get_promo_info(code: str):
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT reward, uses_left FROM promocodes WHERE code = ?', (code,))
    row = c.fetchone()
    conn.close()
    return row

def use_promocode(user_id: int, code: str) -> tuple:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT 1 FROM used_promocodes WHERE user_id = ? AND code = ?', (user_id, code))
    if c.fetchone():
        conn.close()
        return (False, 0, "❌ Вы уже использовали этот промокод.")
    c.execute('SELECT reward, uses_left FROM promocodes WHERE code = ?', (code,))
    row = c.fetchone()
    if not row:
        conn.close()
        return (False, 0, "❌ Промокод не найден.")
    reward, uses_left = row
    if uses_left <= 0:
        conn.close()
        return (False, 0, "❌ Лимит использований этого промокода исчерпан.")
    c.execute('UPDATE promocodes SET uses_left = uses_left - 1 WHERE code = ?', (code,))
    c.execute('INSERT INTO used_promocodes (user_id, code) VALUES (?, ?)', (user_id, code))
    conn.commit()
    conn.close()
    return (True, reward, None)

def set_vault_code(user_id: int, code: str) -> bool:
    if not code.isdigit() or len(code) != 3:
        return False
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('INSERT OR REPLACE INTO vault (user_id, code, balance, last_interest) VALUES (?, ?, ?, ?)',
              (user_id, code, 0, int(time.time())))
    conn.commit()
    conn.close()
    return True

def get_vault_data(user_id: int):
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT code, balance, last_interest FROM vault WHERE user_id = ?', (user_id,))
    row = c.fetchone()
    conn.close()
    return row

def add_vault_balance(user_id: int, amount: int, code: str = None) -> tuple:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    if code is None:
        c.execute('SELECT code, balance, last_interest FROM vault WHERE user_id = ?', (user_id,))
        row = c.fetchone()
        if not row:
            conn.close()
            return (False, "У вас нет банковского счёта. Сначала задайте код через /vaultcode <3 цифры>")
        code_db, balance, last_interest = row
    else:
        c.execute('SELECT balance, last_interest FROM vault WHERE user_id = ? AND code = ?', (user_id, code))
        row = c.fetchone()
        if not row:
            conn.close()
            return (False, "Неверный код или счёт не найден.")
        balance, last_interest = row
    now = int(time.time())
    hours_passed = (now - last_interest) // 3600
    if hours_passed > 0:
        for _ in range(hours_passed):
            balance = int(balance * 1.05)
        c.execute('UPDATE vault SET balance = ?, last_interest = ? WHERE user_id = ?',
                  (balance, now - (now - last_interest) % 3600, user_id))
    new_balance = balance + amount
    c.execute('UPDATE vault SET balance = ? WHERE user_id = ?', (new_balance, user_id))
    conn.commit()
    conn.close()
    return (True, new_balance)

def get_vault_balance(user_id: int) -> int:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT balance, last_interest FROM vault WHERE user_id = ?', (user_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        return 0
    balance, last_interest = row
    now = int(time.time())
    hours_passed = (now - last_interest) // 3600
    if hours_passed > 0:
        for _ in range(hours_passed):
            balance = int(balance * 1.05)
        c.execute('UPDATE vault SET balance = ?, last_interest = ? WHERE user_id = ?',
                  (balance, now - (now - last_interest) % 3600, user_id))
        conn.commit()
    conn.close()
    return balance

def withdraw_vault(user_id: int, amount: int, code: str) -> tuple:
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT balance, last_interest FROM vault WHERE user_id = ? AND code = ?', (user_id, code))
    row = c.fetchone()
    if not row:
        conn.close()
        return (False, "Неверный код или счёт не найден.")
    balance, last_interest = row
    now = int(time.time())
    hours_passed = (now - last_interest) // 3600
    if hours_passed > 0:
        for _ in range(hours_passed):
            balance = int(balance * 1.05)
        c.execute('UPDATE vault SET balance = ?, last_interest = ? WHERE user_id = ?',
                  (balance, now - (now - last_interest) % 3600, user_id))
    if balance < amount:
        conn.close()
        return (False, f"Недостаточно средств в банке. Доступно: {balance} 🥭")
    new_balance = balance - amount
    c.execute('UPDATE vault SET balance = ? WHERE user_id = ?', (new_balance, user_id))
    conn.commit()
    conn.close()
    return (True, new_balance)

def take_debt(user_id: int, amount: int) -> bool:
    if amount > 1000000000:
        return False
    due_time = int(time.time()) + 24 * 3600
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT 1 FROM debts WHERE user_id = ?', (user_id,))
    if c.fetchone():
        conn.close()
        return False
    c.execute('INSERT INTO debts (user_id, amount, due_time) VALUES (?, ?, ?)', (user_id, amount, due_time))
    conn.commit()
    conn.close()
    return True

def get_debt(user_id: int):
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT amount, due_time FROM debts WHERE user_id = ?', (user_id,))
    row = c.fetchone()
    conn.close()
    return row

def repay_debt(user_id: int) -> bool:
    debt = get_debt(user_id)
    if not debt:
        return False
    amount, due_time = debt
    to_pay = amount * 2
    current = get_user_balance(user_id)
    if current < to_pay:
        return False
    update_balance(user_id, -to_pay)
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('DELETE FROM debts WHERE user_id = ?', (user_id,))
    conn.commit()
    conn.close()
    return True

def check_overdue_debt(user_id: int):
    debt = get_debt(user_id)
    if not debt:
        return
    amount, due_time = debt
    if time.time() > due_time:
        set_balance(user_id, 0)
        conn = sqlite3.connect('mango_bot.db')
        c = conn.cursor()
        c.execute('DELETE FROM debts WHERE user_id = ?', (user_id,))
        conn.commit()
        conn.close()

def take_coin_debt(user_id: int, amount: int) -> bool:
    if amount > 10:   # максимальный долг койнов увеличен до 10
        return False
    due_time = int(time.time()) + 24 * 3600
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT 1 FROM coin_debts WHERE user_id = ?', (user_id,))
    if c.fetchone():
        conn.close()
        return False
    c.execute('INSERT INTO coin_debts (user_id, amount, due_time) VALUES (?, ?, ?)', (user_id, amount, due_time))
    conn.commit()
    conn.close()
    return True

def get_coin_debt(user_id: int):
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT amount, due_time FROM coin_debts WHERE user_id = ?', (user_id,))
    row = c.fetchone()
    conn.close()
    return row

def repay_coin_debt(user_id: int) -> bool:
    debt = get_coin_debt(user_id)
    if not debt:
        return False
    amount, due_time = debt
    to_pay = amount * 2
    current = get_user_coins(user_id)
    if current < to_pay:
        return False
    update_coins(user_id, -to_pay)
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('DELETE FROM coin_debts WHERE user_id = ?', (user_id,))
    conn.commit()
    conn.close()
    return True

def check_overdue_coin_debt(user_id: int):
    debt = get_coin_debt(user_id)
    if not debt:
        return
    amount, due_time = debt
    if time.time() > due_time:
        set_coins(user_id, 0)
        conn = sqlite3.connect('mango_bot.db')
        c = conn.cursor()
        c.execute('DELETE FROM coin_debts WHERE user_id = ?', (user_id,))
        conn.commit()
        conn.close()

# -------------------------------------------------------------------
#  КЕЙСЫ (CASES)
# -------------------------------------------------------------------
def get_cases_keyboard():
    keyboard = [
        [InlineKeyboardButton("💼 ОБЫЧНЫЙ КЕЙС (1 000🥭)", callback_data="case_normal")],
        [InlineKeyboardButton("✅ ХОРОШИЙ КЕЙС (10 000🥭)", callback_data="case_good")],
        [InlineKeyboardButton("😎 КРУТОЙ КЕЙС (100 000🥭)", callback_data="case_cool")],
        [InlineKeyboardButton("💎 АЛМАЗНЫЙ КЕЙС (1 000 000 000 000 000 000🥭)", callback_data="case_diamond")],
    ]
    return InlineKeyboardMarkup(keyboard)

async def cases_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    text = (
        "🎁 *КЕЙСЫ* 🎁\n\n"
        "💼 *ОБЫЧНЫЙ КЕЙС* (1 000🥭)\nШансы: 50% ничего, 15% 5 000🥭, 15% 1 000🥭, 19% 500🥭, 1% 50 000🥭\n\n"
        "✅ *ХОРОШИЙ КЕЙС* (10 000🥭)\nШансы: 40% ничего, 20% 1 000🥭, 10% 5 000🥭, 10% 10 000🥭, 5% 25 000🥭, 5% 50 000🥭, 10% 500🥭\n\n"
        "😎 *КРУТОЙ КЕЙС* (100 000🥭)\nШансы: 30% ничего, 20% 10 000🥭, 10% 50 000🥭, 15% 100 000🥭, 10% 1 000 000🥭, 10% 2 000 000🥭, 5% 33 000 000🥭\n\n"
        "💎 *АЛМАЗНЫЙ КЕЙС* (1 000 000 000 000 000 000🥭)\nШансы: 50% удвоит сумму, 50% проиграешь всё.\n\n"
        "Выбери кейс:"
    )
    await update.message.reply_text(text, reply_markup=get_cases_keyboard(), parse_mode="Markdown")

async def cases_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    if is_banned(user_id):
        await query.edit_message_text("⛔ Вы забанены.")
        return
    case = query.data.split('_')[1]  # normal, good, cool, diamond
    if case == "normal":
        cost = 1000
        rewards = [(0, 50), (5000, 15), (1000, 15), (500, 19), (50000, 1)]
    elif case == "good":
        cost = 10000
        rewards = [(0, 40), (1000, 20), (5000, 10), (10000, 10), (25000, 5), (50000, 5), (500, 10)]
    elif case == "cool":
        cost = 100000
        rewards = [(0, 30), (10000, 20), (50000, 10), (100000, 15), (1000000, 10), (2000000, 10), (33000000, 5)]
    elif case == "diamond":
        cost = 1000000000000000000
    else:
        await query.edit_message_text("❌ Неизвестный кейс.")
        return

    current_balance = get_user_balance(user_id)
    if current_balance < cost:
        await query.edit_message_text(f"❌ Недостаточно манго! Нужно {cost} 🥭, у вас {current_balance}.")
        return

    if case == "diamond":
        update_balance(user_id, -cost)
        if random.random() < 0.5:
            win = cost * 2
            update_balance(user_id, win)
            text = f"💎 *АЛМАЗНЫЙ КЕЙС* 💎\n🎉 УДАЧА! Твой выигрыш: {win} 🥭 (удвоение ставки)!"
        else:
            text = f"💎 *АЛМАЗНЫЙ КЕЙС* 💎\n😭 ПРОИГРЫШ! Ты потерял {cost} 🥭."
        new_bal = get_user_balance(user_id)
        text += f"\n💰 Новый баланс: {new_bal} 🥭"
        await query.edit_message_text(text, parse_mode="Markdown")
        return

    total_weight = sum(w for _, w in rewards)
    r = random.randint(1, total_weight)
    cumulative = 0
    selected_reward = 0
    for reward, weight in rewards:
        cumulative += weight
        if r <= cumulative:
            selected_reward = reward
            break

    update_balance(user_id, -cost)
    if selected_reward > 0:
        update_balance(user_id, selected_reward)
        text = f"🎉 *ВЫИГРЫШ!* Ты получил {selected_reward} 🥭!"
    else:
        text = "😢 *НИЧЕГО!* В этот раз не повезло."
    new_bal = get_user_balance(user_id)
    text += f"\n💰 Новый баланс: {new_bal} 🥭"
    await query.edit_message_text(text, parse_mode="Markdown")
# -------------------------------------------------------------------
#  КЛАВИАТУРЫ (остальные)
# -------------------------------------------------------------------
def get_casino_keyboard():
    keyboard = [
        [InlineKeyboardButton("🎲 100 🥭", callback_data="casino_100")],
        [InlineKeyboardButton("🎲 500 🥭", callback_data="casino_500")],
        [InlineKeyboardButton("🎲 1000 🥭", callback_data="casino_1000")],
        [InlineKeyboardButton("🎲 10000 🥭", callback_data="casino_10000")],
        [InlineKeyboardButton("🎲 100000 🥭", callback_data="casino_100000")],
        [InlineKeyboardButton("🎲 1 000 000 🥭", callback_data="casino_1000000")],
        [InlineKeyboardButton("🎲 10 000 000 🥭", callback_data="casino_10000000")],
        [InlineKeyboardButton("🔢 Своя сумма", callback_data="casino_custom")],
    ]
    return InlineKeyboardMarkup(keyboard)

def get_boosts_keyboard():
    keyboard = [
        [InlineKeyboardButton("🍅 СОК x1.1 (10 мин) — 100 000🥭", callback_data="boost_11_10min")],
        [InlineKeyboardButton("🍅 СОК x1.1 (1 час) — 1 000 000🥭", callback_data="boost_11_1h")],
        [InlineKeyboardButton("🍐 СОК x1.3 (10 мин) — 500 000🥭", callback_data="boost_13_10min")],
        [InlineKeyboardButton("🍐 СОК x1.3 (1 час) — 5 000 000🥭", callback_data="boost_13_1h")],
        [InlineKeyboardButton("🥭 СОК x1.5 (10 мин) — 1 000 000🥭", callback_data="boost_15_10min")],
        [InlineKeyboardButton("🥭 СОК x1.5 (1 час) — 10 000 000🥭", callback_data="boost_15_1h")],
        [InlineKeyboardButton("☀️ УЛЬТРА СОК x2 (10 мин) — 10 000 000🥭", callback_data="boost_20_10min")],
        [InlineKeyboardButton("☀️ УЛЬТРА СОК x2 (1 час) — 100 000 000🥭", callback_data="boost_20_1h")],
    ]
    return InlineKeyboardMarkup(keyboard)

def get_things_keyboard():
    keyboard = [
        [InlineKeyboardButton("⏱️ Уменьшить кулдаун /mango до 3 мин (15 000🥭)", callback_data="thing_cooldown")],
        [InlineKeyboardButton("🎁 Множитель /daily x3 навсегда (10 000🥭)", callback_data="thing_daily")],
        [InlineKeyboardButton("💸 Передача без комиссии (1 000 000🥭)", callback_data="thing_give")],
        [InlineKeyboardButton("🛡️ Страховка казино 50% (5 000 000🥭)", callback_data="thing_refund")],
        [InlineKeyboardButton("🍀 Удача в казино 60% (1000 🪙)", callback_data="thing_casino_chance")],
    ]
    return InlineKeyboardMarkup(keyboard)

def get_wheel_keyboard():
    keyboard = [
        [InlineKeyboardButton("🎡 10 000 🥭", callback_data="wheel_10000")],
        [InlineKeyboardButton("🎡 100 000 🥭", callback_data="wheel_100000")],
        [InlineKeyboardButton("🎡 1 000 000 🥭", callback_data="wheel_1000000")],
        [InlineKeyboardButton("🎡 10 000 000 🥭", callback_data="wheel_10000000")],
        [InlineKeyboardButton("🎡 100 000 000 🥭", callback_data="wheel_100000000")],
        [InlineKeyboardButton("🎡 1 000 000 000 🥭", callback_data="wheel_1000000000")],
        [InlineKeyboardButton("🎡 100 000 000 000 🥭", callback_data="wheel_100000000000")],
        [InlineKeyboardButton("🔢 Своя сумма", callback_data="wheel_custom")],
    ]
    return InlineKeyboardMarkup(keyboard)

def get_guess_keyboard(bet):
    keyboard = []
    row = []
    for i in range(1, 11):
        row.append(InlineKeyboardButton(str(i), callback_data=f"guess_{i}_{bet}"))
        if i % 5 == 0:
            keyboard.append(row)
            row = []
    return InlineKeyboardMarkup(keyboard)

def get_ranks_keyboard():
    ranks = [
        ("БЕДНЫЙ", 1, "mango"),
        ("КРУТОЙ", 100, "mango"),
        ("ОЧЕНЬ КРУТОЙ", 100000, "mango"),
        ("МАНГО БОСС", 100000000, "mango"),
        ("МАНГО КОРОЛЬ", 1000000000, "mango"),
        ("МАНГО КАРТЕЛЬ", 2000000000, "mango"),
        ("МАНГО БОГ", 1000000000000, "mango"),
        ("БОГ КОИНОВ", 100, "coin"),
    ]
    keyboard = []
    for name, price, currency in ranks:
        if currency == "mango":
            text = f"{name} — {price:,}🥭"
        else:
            text = f"{name} — {price}🪙"
        keyboard.append([InlineKeyboardButton(text, callback_data=f"rank_{name}_{currency}_{price}")])
    return InlineKeyboardMarkup(keyboard)

def get_coin_keyboard(bet):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🪨 ОРЁЛ", callback_data=f"coin_eagle_{bet}")],
        [InlineKeyboardButton("🪙 РЕШКА", callback_data=f"coin_tails_{bet}")],
    ])

# -------------------------------------------------------------------
#  ВСПОМОГАТЕЛЬНЫЕ
# -------------------------------------------------------------------
def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS

# -------------------------------------------------------------------
#  ОСНОВНЫЕ ОБРАБОТЧИКИ КОМАНД
# -------------------------------------------------------------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat_id = update.effective_chat.id
    add_chat(chat_id)
    await update.message.reply_text(
        f"🍍 Привет, {user.first_name}! Я Манго-Бот.\n\n"
        "🎁 /mango — получить случайные манго (10-333).\n"
        "🎰 /casino — сыграть в казино.\n"
        "🎮 /knb — камень-ножницы-бумага.\n"
        "🪙 /coin <ставка> — орёл/решка (выигрыш x2).\n"
        "💰 /balance — баланс (манго и койны).\n"
        "🏆 /top — топ по манго.\n"
        "🏆 /topcoins — топ по койнам.\n"
        "🎁 /daily — ежедневный бонус 500🥭.\n"
        "🛒 /boosts — магазин бустов.\n"
        "⚙️ /things — магазин улучшений.\n"
        "🎫 /promo <код> — активировать промокод.\n"
        "🏦 /vault — банк (только ЛС).\n"
        "💸 /dolg <сумма> — взять в долг манго (до 1 млрд).\n"
        "🪙 /dolgcoin — взять в долг койны (до 10, вернуть x2).\n"
        "🪙 /repaycoin — вернуть долг по койнам.\n"
        "🔄 /exchange <койны> — обмен 1 койн = 1000 манго.\n"
        "🍍 /give — передать манго (комиссия 20%).\n"
        "🎡 /wheel — колесо фортуны.\n"
        "🏆 /ranks — купить ранг.\n"
        "🔢 /guess <ставка> — угадай число.\n"
        "🎁 /cases — кейсы.\n\n"
        "Админ команды: /set, /setcoins, /send, /ban, /banid, /unban, /setname, /delname, /setpromo, /removepromo, /viewpromo, /stats"
    )

async def mango(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    check_overdue_debt(user_id)
    now = time.time()
    cooldown_seconds = 180 if has_cooldown_reduced(user_id) else 300
    if user_id in mango_cooldown:
        last_used = mango_cooldown[user_id]
        if now - last_used < cooldown_seconds:
            remaining = int(cooldown_seconds - (now - last_used))
            minutes = remaining // 60
            seconds = remaining % 60
            await update.message.reply_text(f"⏳ Подожди ещё {minutes} мин {seconds} сек до следующего /mango!")
            return
    amount = random.randint(10, 333)
    boost = get_boost(user_id)
    if boost != 1.0:
        amount = int(amount * boost)
    new_balance = update_balance(user_id, amount)
    mango_cooldown[user_id] = now
    boost_text = f" (x{boost} бонус!)" if boost != 1.0 else ""
    await update.message.reply_text(
        f"🥭 Ты получил {amount} манго{boost_text}!\n💰 Твой баланс: {new_balance} 🥭"
    )

async def balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    check_overdue_debt(user_id)
    check_overdue_coin_debt(user_id)
    reply_to = update.message.reply_to_message
    if reply_to:
        target_user = reply_to.from_user
        target_id = target_user.id
        target_name = target_user.username or target_user.first_name
        bal = get_user_balance(target_id)
        coins = get_user_coins(target_id)
        await update.message.reply_text(f"💰 Баланс {target_name}:\n🥭 Манго: {bal}\n🪙 Койны: {coins}")
    else:
        bal = get_user_balance(user_id)
        coins = get_user_coins(user_id)
        await update.message.reply_text(f"💰 Твой баланс:\n🥭 Манго: {bal}\n🪙 Койны: {coins}")

async def top_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    top_users = get_top_users(10)
    if not top_users:
        await update.message.reply_text("Пока ни у кого нет манго 🥲")
        return
    message = "🏆 ТОП ИГРОКОВ ПО МАНГО 🏆\n\n"
    for idx, (uid, user_balance) in enumerate(top_users, start=1):
        rank = get_user_rank(uid)
        if uid in custom_names:
            name = custom_names[uid]
        else:
            try:
                user = await context.bot.get_chat(uid)
                name = user.username or user.first_name or f"Пользователь {uid}"
            except TelegramError:
                name = f"Пользователь {uid}"
        message += f"{idx}. [{rank}] {name} — {user_balance} 🥭\n"
    await update.message.reply_text(message)

async def topcoins_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    top_users = get_top_coins(10)
    if not top_users:
        await update.message.reply_text("Пока ни у кого нет койнов 🥲")
        return
    message = "🏆 ТОП ИГРОКОВ ПО КОЙНАМ 🏆\n\n"
    for idx, (uid, user_coins) in enumerate(top_users, start=1):
        rank = get_user_rank(uid)
        if uid in custom_names:
            name = custom_names[uid]
        else:
            try:
                user = await context.bot.get_chat(uid)
                name = user.username or user.first_name or f"Пользователь {uid}"
            except TelegramError:
                name = f"Пользователь {uid}"
        message += f"{idx}. [{rank}] {name} — {user_coins} 🪙\n"
    await update.message.reply_text(message)

async def daily(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    check_overdue_debt(user_id)
    if not can_get_daily(user_id):
        await update.message.reply_text("🎁 Ты уже получал бонус сегодня! Приходи завтра.")
        return
    amount = 500 * get_daily_multiplier(user_id)
    boost = get_boost(user_id)
    if boost != 1.0:
        amount = int(amount * boost)
    new_balance = update_balance(user_id, amount)
    boost_text = f" (x{boost} бонус!)" if boost != 1.0 else ""
    await update.message.reply_text(
        f"🎁 Ежедневный бонус: {amount} 🥭{boost_text}!\n💰 Твой баланс: {new_balance} 🥭"
    )

async def boosts_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    await update.message.reply_text(
        "🛒 *Магазин соков (временные бусты)* 🛒\nУвеличивают получение манго из /mango, /casino и /daily.\nВыбери товар:",
        reply_markup=get_boosts_keyboard(), parse_mode="Markdown"
    )

async def boosts_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    if is_banned(user_id):
        await query.edit_message_text("⛔ Вы забанены.")
        return
    data = query.data
    parts = data.split('_')
    if len(parts) != 3:
        await query.edit_message_text("❌ Ошибка.")
        return
    mult_str = parts[1]
    duration_str = parts[2]
    if mult_str == '11':
        multiplier = 1.1
        price_10min = 100000
        price_1h = 1000000
    elif mult_str == '13':
        multiplier = 1.3
        price_10min = 500000
        price_1h = 5000000
    elif mult_str == '15':
        multiplier = 1.5
        price_10min = 1000000
        price_1h = 10000000
    elif mult_str == '20':
        multiplier = 2.0
        price_10min = 10000000
        price_1h = 100000000
    else:
        await query.edit_message_text("❌ Неизвестный буст.")
        return
    if duration_str == '10min':
        duration_sec = 10 * 60
        cost = price_10min
        time_text = "10 минут"
    else:
        duration_sec = 60 * 60
        cost = price_1h
        time_text = "1 час"
    current_balance = get_user_balance(user_id)
    if current_balance < cost:
        await query.edit_message_text(f"❌ Недостаточно манго! Нужно {cost} 🥭, у вас {current_balance}.")
        return
    update_balance(user_id, -cost)
    set_boost(user_id, multiplier, duration_sec)
    await query.edit_message_text(
        f"✅ Ты купил буст x{multiplier} на {time_text}!\n"
        f"Теперь ты будешь получать больше манго из /mango, /casino и /daily."
    )

async def casino_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    await update.message.reply_text(
        "🎲 *КАЗИНО* 🎲\nВыбери ставку или введи свою сумму.",
        reply_markup=get_casino_keyboard(), parse_mode="Markdown"
    )

async def casino_button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    if is_banned(user_id):
        await query.edit_message_text("⛔ Вы забанены.")
        return
    data = query.data
    if data == "casino_custom":
        await query.edit_message_text(
            "💰 Напиши сумму (целое число, от 1 до твоего баланса).\n'отмена' — выход."
        )
        context.user_data['waiting_for_custom_bet'] = True
        return
    try:
        bet = int(data.split("_")[1])
    except (IndexError, ValueError):
        await query.edit_message_text("❌ Ошибка, попробуй /casino заново.")
        return
    await process_casino_bet(update, query, user_id, bet)

async def process_casino_bet(update, query, user_id, bet):
    current = get_user_balance(user_id)
    if current < bet:
        await query.edit_message_text(f"❌ Недостаточно средств! Твой баланс: {current} 🥭")
        return
    check_overdue_debt(user_id)
    win_chance = get_casino_win_chance(user_id)
    if random.random() < win_chance:
        win = bet * 2
        boost = get_boost(user_id)
        if boost != 1.0:
            win = int(win * boost)
        new_balance = update_balance(user_id, win)
        boost_text = f" (x{boost} бонус!)" if boost != 1.0 else ""
        text = f"🍀 *ВЫИГРЫШ!* 🍀\nСтавка: {bet} 🥭\nТы получаешь {win} 🥭{boost_text}!\n💰 Новый баланс: {new_balance} 🥭"
    else:
        refund = 0
        if has_casino_refund(user_id):
            refund = bet // 2
            loss = bet - refund
        else:
            loss = bet
        new_balance = update_balance(user_id, -loss)
        refund_text = f"\n🛡️ Страховка вернула {refund} 🥭" if refund > 0 else ""
        text = f"😭 *ПРОИГРЫШ* 😭\nСтавка: {bet} 🥭\nТеряешь {loss} 🥭{refund_text}.\n💰 Новый баланс: {new_balance} 🥭"
    await query.edit_message_text(text, parse_mode="Markdown")

async def handle_custom_bet(update, context):
    if not context.user_data.get('waiting_for_custom_bet'):
        return
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        context.user_data.pop('waiting_for_custom_bet', None)
        return
    text = update.message.text.strip()
    if text.lower() == 'отмена':
        context.user_data.pop('waiting_for_custom_bet', None)
        await update.message.reply_text("🫣 Отмена.")
        return
    if not text.isdigit():
        await update.message.reply_text("❌ Введи целое число (например, 250).")
        return
    bet = int(text)
    if bet <= 0:
        await update.message.reply_text("❌ Сумма должна быть больше 0.")
        return
    current = get_user_balance(user_id)
    if bet > current:
        await update.message.reply_text(f"❌ У тебя только {current} 🥭. Попробуй меньше.")
        return
    context.user_data.pop('waiting_for_custom_bet', None)
    class FakeQuery:
        async def edit_message_text(self, text, parse_mode=None):
            await update.message.reply_text(text, parse_mode=parse_mode)
    await process_casino_bet(update, FakeQuery(), user_id, bet)

async def knb_command(update, context):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    args = context.args
    if not args:
        await update.message.reply_text("❌ Использование: `/knb <ставка>`\nПример: `/knb 500`", parse_mode="Markdown")
        return
    try:
        bet = int(args[0])
        if bet <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Ставка должна быть положительным числом.")
        return
    current = get_user_balance(user_id)
    if current < bet:
        await update.message.reply_text(f"❌ Недостаточно средств! Твой баланс: {current} 🥭")
        return
    context.user_data['knb_bet'] = bet
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🪨 КАМЕНЬ", callback_data="knb_rock")],
        [InlineKeyboardButton("✂️ НОЖНИЦЫ", callback_data="knb_scissors")],
        [InlineKeyboardButton("🧻 БУМАГА", callback_data="knb_paper")],
    ])
    await update.message.reply_text(
        f"🎮 *КАМЕНЬ-НОЖНИЦЫ-БУМАГА* 🎮\nСтавка: {bet} 🥭\nВыбери свой вариант:",
        reply_markup=keyboard, parse_mode="Markdown"
    )

async def knb_callback(update, context):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    if is_banned(user_id):
        await query.edit_message_text("⛔ Вы забанены.")
        return
    bet = context.user_data.get('knb_bet')
    if not bet:
        await query.edit_message_text("❌ Ошибка: ставка не найдена. Попробуй /knb заново.")
        return
    current = get_user_balance(user_id)
    if current < bet:
        await query.edit_message_text(f"❌ Недостаточно средств! Твой баланс: {current} 🥭")
        context.user_data.pop('knb_bet', None)
        return
    user_choice = query.data.split('_')[1]
    choices_map = {'rock': '🪨 КАМЕНЬ', 'scissors': '✂️ НОЖНИЦЫ', 'paper': '🧻 БУМАГА'}
    user_choice_name = choices_map[user_choice]
    bot_choice = random.choice(['rock', 'scissors', 'paper'])
    bot_choice_name = choices_map[bot_choice]

    if user_choice == bot_choice:
        delta = 0
        result_text = "🤝 НИЧЬЯ! Ставка возвращена."
    elif (user_choice == 'rock' and bot_choice == 'scissors') or \
         (user_choice == 'scissors' and bot_choice == 'paper') or \
         (user_choice == 'paper' and bot_choice == 'rock'):
        win_amount = bet * 2
        boost = get_boost(user_id)
        if boost != 1.0:
            win_amount = int(win_amount * boost)
        delta = win_amount
        result_text = f"🎉 *ПОБЕДА!* 🎉\nЧистый выигрыш: {win_amount} 🥭 (x{boost if boost != 1.0 else 1})"
    else:
        delta = -bet
        result_text = "😭 *ПРОИГРЫШ* 😭"

    new_balance = update_balance(user_id, delta)
    await query.edit_message_text(
        f"{result_text}\n\nТвой выбор: {user_choice_name}\nВыбор бота: {bot_choice_name}\n"
        f"Ставка: {bet} 🥭\n💰 Новый баланс: {new_balance} 🥭",
        parse_mode="Markdown"
    )
    context.user_data.pop('knb_bet', None)

async def coin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    check_overdue_coin_debt(user_id)
    args = context.args
    if args and args[0].isdigit():
        bet = int(args[0])
        if bet <= 0:
            await update.message.reply_text("❌ Ставка должна быть положительным целым числом.")
            return
    else:
        await update.message.reply_text("❌ Использование: `/coin <ставка>`\nПример: `/coin 3`")
        return
    current_coins = get_user_coins(user_id)
    if current_coins < bet:
        await update.message.reply_text(f"❌ У тебя только {current_coins} 🪙 койнов. Нужно {bet}.")
        return
    context.user_data['coin_bet'] = bet
    await update.message.reply_text(
        f"🪙 *ОРЁЛ ИЛИ РЕШКА* 🪙\nСтавка: {bet} койн(а).\nВыбери сторону (при выигрыше получишь {bet*2} койнов):",
        reply_markup=get_coin_keyboard(bet),
        parse_mode="Markdown"
    )

async def coin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    if is_banned(user_id):
        await query.edit_message_text("⛔ Вы забанены.")
        return
    data = query.data
    parts = data.split('_')
    if len(parts) != 3:
        await query.edit_message_text("❌ Ошибка.")
        return
    choice = parts[1]
    bet = int(parts[2])
    current_coins = get_user_coins(user_id)
    if current_coins < bet:
        await query.edit_message_text(f"❌ У тебя недостаточно койнов! Нужно {bet}.")
        return
    result = random.choice(['eagle', 'tails'])
    if choice == result:
        update_coins(user_id, -bet)
        update_coins(user_id, bet * 2)
        text = f"🪙 *{ 'ОРЁЛ' if result == 'eagle' else 'РЕШКА'}!* 🎉\nТы выиграл {bet*2} койнов (чистыми +{bet})!"
    else:
        update_coins(user_id, -bet)
        text = f"🪙 *{ 'ОРЁЛ' if result == 'eagle' else 'РЕШКА'}!* 😭\nТы проиграл {bet} койнов."
    new_coins = get_user_coins(user_id)
    text += f"\n💰 Теперь у тебя {new_coins} 🪙 койнов."
    await query.edit_message_text(text, parse_mode="Markdown")
    context.user_data.pop('coin_bet', None)

async def exchange_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    args = context.args
    if not args:
        await update.message.reply_text("❌ Использование: `/exchange <количество койнов>`\n1 койн = 1000 манго")
        return
    try:
        coins_to_exchange = int(args[0])
        if coins_to_exchange <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Количество должно быть положительным целым числом.")
        return
    current_coins = get_user_coins(user_id)
    if current_coins < coins_to_exchange:
        await update.message.reply_text(f"❌ У тебя только {current_coins} 🪙 койнов.")
        return
    mango_gain = coins_to_exchange * 1000
    update_coins(user_id, -coins_to_exchange)
    update_balance(user_id, mango_gain)
    await update.message.reply_text(f"✅ Обменяно {coins_to_exchange} 🪙 койнов на {mango_gain} 🥭 манго!")

async def dolgcoin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    args = context.args
    if not args:
        await update.message.reply_text("❌ Использование: `/dolgcoin <количество>`\nМаксимум 10 койнов. Вернуть нужно x2 через 24 часа.")
        return
    try:
        amount = int(args[0])
        if amount <= 0 or amount > 10:
            await update.message.reply_text("❌ Можно взять в долг от 1 до 10 койнов.")
            return
    except ValueError:
        await update.message.reply_text("❌ Количество должно быть числом.")
        return
    if get_coin_debt(user_id):
        await update.message.reply_text("❌ У вас уже есть активный долг по койнам. Сначала верните его через `/repaycoin`.")
        return
    update_coins(user_id, amount)
    take_coin_debt(user_id, amount)
    await update.message.reply_text(
        f"✅ Вы взяли в долг {amount} 🪙 койнов. Через 24 часа вы должны вернуть {amount * 2} койнов.\n"
        f"Используйте `/repaycoin` для досрочного погашения. При просрочке ваши койны обнулятся."
    )

async def repaycoin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    debt = get_coin_debt(user_id)
    if not debt:
        await update.message.reply_text("❌ У вас нет активного долга по койнам.")
        return
    amount, due_time = debt
    to_pay = amount * 2
    current = get_user_coins(user_id)
    if current < to_pay:
        await update.message.reply_text(f"❌ Недостаточно койнов для погашения долга. Нужно {to_pay} 🪙, у вас {current}.")
        return
    if repay_coin_debt(user_id):
        await update.message.reply_text(f"✅ Вы вернули долг в размере {to_pay} 🪙 койнов. Спасибо!")
    else:
        await update.message.reply_text("❌ Ошибка при погашении долга.")

async def give(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    check_overdue_debt(user_id)
    reply_to = update.message.reply_to_message
    args = context.args
    if reply_to and len(args) == 1:
        try:
            amount = int(args[0])
        except ValueError:
            await update.message.reply_text("❌ Сумма должна быть числом.")
            return
        target_user = reply_to.from_user
        target_id = target_user.id
        target_username = target_user.username or target_user.first_name
    elif not reply_to and len(args) == 2:
        target_username = args[0]
        if not target_username.startswith('@'):
            target_username = '@' + target_username
        try:
            amount = int(args[1])
        except ValueError:
            await update.message.reply_text("❌ Сумма должна быть числом.")
            return
        try:
            chat_member = await context.bot.get_chat_member(update.effective_chat.id, target_username)
            target_user = chat_member.user
            target_id = target_user.id
        except TelegramError:
            await update.message.reply_text(f"❌ Не найден {target_username} в этом чате.")
            return
    else:
        await update.message.reply_text(
            "❌ Использование:\n1. Ответь на сообщение и напиши `/give 100`\n2. `/give @username 100`",
            parse_mode="Markdown"
        )
        return
    if amount <= 0:
        await update.message.reply_text("❌ Сумма должна быть положительной.")
        return
    if target_id == user_id:
        await update.message.reply_text("❌ Нельзя передать самому себе!")
        return
    if has_give_no_fee(user_id):
        total_cost = amount
        receiver_gets = amount
    else:
        total_cost = int(amount * 1.2)
        receiver_gets = amount
    current = get_user_balance(user_id)
    if current < total_cost:
        await update.message.reply_text(f"❌ Недостаточно! Для передачи {amount} 🥭 нужно {total_cost} 🥭 (включая комиссию).\nТвой баланс: {current} 🥭")
        return
    update_balance(user_id, -total_cost)
    update_balance(target_id, receiver_gets)
    fee_text = f" (комиссия 20%: {total_cost - amount} 🥭)" if not has_give_no_fee(user_id) else " (без комиссии)"
    await update.message.reply_text(f"✅ Передано {receiver_gets} 🥭 пользователю {target_username}{fee_text}!")

async def things_menu(update, context):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    text = "⚙️ *Магазин постоянных улучшений* ⚙️\n\nВыбери улучшение:"
    await update.message.reply_text(text, reply_markup=get_things_keyboard(), parse_mode="Markdown")

async def things_callback(update, context):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    if is_banned(user_id):
        await query.edit_message_text("⛔ Вы забанены.")
        return
    data = query.data
    if data == "thing_cooldown":
        if has_cooldown_reduced(user_id):
            await query.edit_message_text("⏱️ У вас уже есть это улучшение!")
            return
        cost = 15000
        bal = get_user_balance(user_id)
        if bal < cost:
            await query.edit_message_text(f"❌ Недостаточно манго! Нужно {cost} 🥭, у вас {bal}.")
            return
        update_balance(user_id, -cost)
        set_cooldown_reduced(user_id)
        await query.edit_message_text("✅ Теперь кулдаун /mango уменьшен до 3 минут навсегда!")
    elif data == "thing_daily":
        if get_daily_multiplier(user_id) >= 3:
            await query.edit_message_text("🎁 У вас уже есть множитель x3!")
            return
        cost = 10000
        bal = get_user_balance(user_id)
        if bal < cost:
            await query.edit_message_text(f"❌ Недостаточно манго! Нужно {cost} 🥭, у вас {bal}.")
            return
        update_balance(user_id, -cost)
        set_daily_multiplier(user_id, 3)
        await query.edit_message_text("✅ Теперь ваш ежедневный бонус увеличен в 3 раза навсегда!")
    elif data == "thing_give":
        if has_give_no_fee(user_id):
            await query.edit_message_text("💸 У вас уже есть передача без комиссии!")
            return
        cost = 1000000
        bal = get_user_balance(user_id)
        if bal < cost:
            await query.edit_message_text(f"❌ Недостаточно манго! Нужно {cost} 🥭, у вас {bal}.")
            return
        update_balance(user_id, -cost)
        set_give_no_fee(user_id)
        await query.edit_message_text("✅ Теперь вы можете передавать манго без комиссии!")
    elif data == "thing_refund":
        if has_casino_refund(user_id):
            await query.edit_message_text("🛡️ У вас уже есть страховка казино!")
            return
        cost = 5000000
        bal = get_user_balance(user_id)
        if bal < cost:
            await query.edit_message_text(f"❌ Недостаточно манго! Нужно {cost} 🥭, у вас {bal}.")
            return
        update_balance(user_id, -cost)
        set_casino_refund(user_id, 1)
        await query.edit_message_text("✅ Вы купили страховку казино! Теперь при проигрыше возвращается 50% ставки.")
    elif data == "thing_casino_chance":
        if get_casino_win_chance(user_id) >= 0.6:
            await query.edit_message_text("🍀 У вас уже есть удача 60%!")
            return
        cost = 1000
        current_coins = get_user_coins(user_id)
        if current_coins < cost:
            await query.edit_message_text(f"❌ Недостаточно койнов! Нужно {cost} 🪙, у вас {current_coins}.")
            return
        update_coins(user_id, -cost)
        set_casino_win_chance(user_id, 0.6)
        await query.edit_message_text("✅ Теперь ваш шанс выигрыша в казино увеличен до 60% навсегда!")
    else:
        await query.edit_message_text("❌ Неизвестное улучшение.")

async def setpromo_command(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Нет прав администратора.")
        return
    args = context.args
    if len(args) != 3:
        await update.message.reply_text("❌ Использование: `/setpromo <название> <награда> <лимит использований>`\nПример: `/setpromo secret 5000 100`", parse_mode="Markdown")
        return
    code = args[0]
    try:
        reward = int(args[1])
        uses = int(args[2])
        if reward <= 0 or uses <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Награда и лимит должны быть положительными целыми числами.")
        return
    if create_promocode(code, reward, uses):
        await update.message.reply_text(f"✅ Промокод `{code}` создан! Награда: {reward} 🥭, использований: {uses}.", parse_mode="Markdown")
    else:
        await update.message.reply_text("❌ Промокод с таким названием уже существует.")

async def removepromo_command(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Нет прав администратора.")
        return
    args = context.args
    if not args:
        await update.message.reply_text("❌ Использование: `/removepromo <название>`")
        return
    code = args[0]
    if remove_promocode(code):
        await update.message.reply_text(f"✅ Промокод `{code}` удалён.")
    else:
        await update.message.reply_text(f"❌ Промокод `{code}` не найден.")

async def viewpromo_command(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Нет прав администратора.")
        return
    args = context.args
    if not args:
        await update.message.reply_text("❌ Использование: `/viewpromo <название>`")
        return
    code = args[0]
    info = get_promo_info(code)
    if not info:
        await update.message.reply_text(f"❌ Промокод `{code}` не найден.")
        return
    reward, uses_left = info
    await update.message.reply_text(f"📊 Промокод `{code}`:\n🎁 Награда: {reward} 🥭\n♻️ Осталось использований: {uses_left}")

async def promo_command(update, context):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    args = context.args
    if not args:
        await update.message.reply_text("❌ Использование: `/promo <название>`\nПример: `/promo secret`", parse_mode="Markdown")
        return
    code = args[0]
    success, reward, error = use_promocode(user_id, code)
    if not success:
        await update.message.reply_text(error)
        return
    update_balance(user_id, reward)
    new_bal = get_user_balance(user_id)
    await update.message.reply_text(
        f"🎉 Промокод `{code}` активирован! Ты получил {reward} 🥭.\n💰 Твой новый баланс: {new_bal} 🥭",
        parse_mode="Markdown"
    )

async def vaultcode_command(update, context):
    user_id = update.effective_user.id
    if update.effective_chat.type != 'private':
        await update.message.reply_text("🔒 Эта команда работает только в личных сообщениях с ботом.")
        return
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    args = context.args
    if not args or len(args[0]) != 3 or not args[0].isdigit():
        await update.message.reply_text("❌ Использование: `/vaultcode <3 цифры>`\nПример: `/vaultcode 819`")
        return
    code = args[0]
    if set_vault_code(user_id, code):
        await update.message.reply_text("✅ Код для банка установлен! Теперь вы можете пользоваться `/vault` для внесения и снятия денег.")
    else:
        await update.message.reply_text("❌ Не удалось установить код. Возможно, он не трёхзначный.")

async def vault_command(update, context):
    user_id = update.effective_user.id
    if update.effective_chat.type != 'private':
        await update.message.reply_text("🔒 Эта команда работает только в личных сообщениях с ботом.")
        return
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    args = context.args
    if not args:
        bal = get_vault_balance(user_id)
        await update.message.reply_text(f"🏦 Ваш банковский баланс: {bal} 🥭\nКаждый час начисляется +5%.")
        return
    if len(args) == 1:
        try:
            amount = int(args[0])
        except ValueError:
            await update.message.reply_text("❌ Сумма должна быть числом.")
            return
        if amount > 0:
            current = get_user_balance(user_id)
            if current < amount:
                await update.message.reply_text(f"❌ Недостаточно средств на руках. У вас {current} 🥭.")
                return
            vault = get_vault_data(user_id)
            if not vault:
                await update.message.reply_text("❌ Сначала задайте код банка через /vaultcode <3 цифры>")
                return
            success, new_bal = add_vault_balance(user_id, amount)
            if not success:
                await update.message.reply_text(new_bal)
                return
            update_balance(user_id, -amount)
            await update.message.reply_text(f"✅ Вы положили {amount} 🥭 в банк. Теперь на счету: {new_bal} 🥭")
        elif amount < 0:
            await update.message.reply_text("Для снятия используйте `/vault withdraw <сумма> <код>`")
        else:
            await update.message.reply_text("❌ Сумма должна быть ненулевой.")
    elif len(args) == 3 and args[0].lower() == 'withdraw':
        try:
            amount = int(args[1])
            code = args[2]
        except ValueError:
            await update.message.reply_text("❌ Неверный формат. Пример: `/vault withdraw 5000 819`")
            return
        if amount <= 0:
            await update.message.reply_text("❌ Сумма должна быть положительной.")
            return
        success, result = withdraw_vault(user_id, amount, code)
        if success:
            update_balance(user_id, amount)
            await update.message.reply_text(f"✅ Вы сняли {amount} 🥭 из банка. Остаток в банке: {result} 🥭")
        else:
            await update.message.reply_text(result)
    else:
        await update.message.reply_text("❌ Использование:\n/vault — показать баланс банка\n/vault <сумма> — положить деньги\n/vault withdraw <сумма> <код> — снять деньги")

async def dolg_command(update, context):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    args = context.args
    if not args:
        await update.message.reply_text("❌ Использование: `/dolg <сумма>`\nВы берёте в долг и должны вернуть двойную сумму через 24 часа.\nМаксимум 1 000 000 000 🥭.")
        return
    try:
        amount = int(args[0])
        if amount <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Сумма должна быть положительным целым числом.")
        return
    if amount > 1000000000:
        await update.message.reply_text("❌ Максимальная сумма долга — 1 000 000 000 🥭.")
        return
    if get_debt(user_id):
        await update.message.reply_text("❌ У вас уже есть активный долг. Сначала верните его с помощью `/repay`.")
        return
    update_balance(user_id, amount)
    take_debt(user_id, amount)
    await update.message.reply_text(
        f"✅ Вы взяли в долг {amount} 🥭. Через 24 часа вы должны вернуть {amount * 2} 🥭.\n"
        f"Используйте `/repay` для досрочного погашения. При просрочке ваш баланс будет обнулён."
    )

async def repay_command(update, context):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    debt = get_debt(user_id)
    if not debt:
        await update.message.reply_text("❌ У вас нет активного долга.")
        return
    amount, due_time = debt
    to_pay = amount * 2
    current = get_user_balance(user_id)
    if current < to_pay:
        await update.message.reply_text(f"❌ Недостаточно средств для погашения долга. Нужно {to_pay} 🥭, у вас {current}.")
        return
    if repay_debt(user_id):
        await update.message.reply_text(f"✅ Вы вернули долг в размере {to_pay} 🥭. Спасибо!")
    else:
        await update.message.reply_text("❌ Ошибка при погашении долга.")

async def wheel_command(update, context):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    await update.message.reply_text(
        "🎡 *КОЛЕСО ФОРТУНЫ* 🎡\nВыбери ставку. После выбора бот покажет результат.\n"
        "Шансы: 35% проигрыш, 20% возврат 50%, 15% выигрыш +200%, 10% +500%, 5% +2000%, 2% банкротство, 8% бесплатный билет, 5% страховка.",
        reply_markup=get_wheel_keyboard(), parse_mode="Markdown"
    )

async def wheel_callback(update, context):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    if is_banned(user_id):
        await query.edit_message_text("⛔ Вы забанены.")
        return
    data = query.data
    if data == "wheel_custom":
        await query.edit_message_text(
            "💰 Напиши сумму (целое число, от 1 до твоего баланса).\n'отмена' — выход."
        )
        context.user_data['waiting_for_wheel_bet'] = True
        return
    try:
        bet = int(data.split('_')[1])
    except (IndexError, ValueError):
        await query.edit_message_text("❌ Ошибка.")
        return
    await process_wheel_bet(update, query, user_id, bet)

async def process_wheel_bet(update, query, user_id, bet):
    current = get_user_balance(user_id)
    if current < bet:
        await query.edit_message_text(f"❌ Недостаточно манго! Нужно {bet} 🥭, у вас {current}.")
        return
    check_overdue_debt(user_id)
    r = random.random()
    if r < 0.02:
        delta = -current
        new_balance = update_balance(user_id, delta)
        result_text = "💀 БАНКРОТСТВО! Ты потерял всё!"
    elif r < 0.37:
        delta = -bet
        new_balance = update_balance(user_id, delta)
        result_text = f"❌ ПРОИГРЫШ! Ты теряешь {bet} 🥭."
    elif r < 0.57:
        refund = bet // 2
        delta = -refund
        new_balance = update_balance(user_id, delta)
        result_text = f"😢 ПОЛУПРОИГРЫШ! Ты возвращаешь {bet - refund} 🥭 (остаётся {refund})."
    elif r < 0.72:
        win = bet * 3
        delta = win
        new_balance = update_balance(user_id, delta)
        result_text = f"🍀 ВЫИГРЫШ! Ты получаешь {win} 🥭 (вместе со ставкой)."
    elif r < 0.82:
        win = bet * 6
        delta = win
        new_balance = update_balance(user_id, delta)
        result_text = f"🌟 КРУТОЙ ВЫИГРЫШ! Ты получаешь {win} 🥭 (вместе со ставкой)."
    elif r < 0.87:
        win = bet * 21
        delta = win
        new_balance = update_balance(user_id, delta)
        result_text = f"🔥 ДЖЕКПОТ! Ты получаешь {win} 🥭 (вместе со ставкой)."
    elif r < 0.95:
        delta = 0
        new_balance = get_user_balance(user_id)
        result_text = "🎁 БЕСПЛАТНЫЙ БИЛЕТ! Твоя ставка возвращена, крути ещё раз бесплатно."
    else:
        delta = 0
        new_balance = get_user_balance(user_id)
        result_text = "🛡️ СТРАХОВКА! Ты ничего не теряешь."
    await query.edit_message_text(
        f"🎡 Колесо фортуны остановилось!\n\n{result_text}\n💰 Новый баланс: {new_balance} 🥭\n\nЧтобы крутить ещё раз, снова вызови /wheel.",
        parse_mode="Markdown"
    )

async def handle_wheel_custom_bet(update, context):
    if not context.user_data.get('waiting_for_wheel_bet'):
        return
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        context.user_data.pop('waiting_for_wheel_bet', None)
        return
    text = update.message.text.strip()
    if text.lower() == 'отмена':
        context.user_data.pop('waiting_for_wheel_bet', None)
        await update.message.reply_text("🫣 Отмена.")
        return
    if not text.isdigit():
        await update.message.reply_text("❌ Введи целое число.")
        return
    bet = int(text)
    if bet <= 0:
        await update.message.reply_text("❌ Сумма должна быть больше 0.")
        return
    current = get_user_balance(user_id)
    if bet > current:
        await update.message.reply_text(f"❌ У тебя только {current} 🥭. Попробуй меньше.")
        return
    context.user_data.pop('waiting_for_wheel_bet', None)
    class FakeQuery:
        async def edit_message_text(self, text, parse_mode=None):
            await update.message.reply_text(text, parse_mode=parse_mode)
    await process_wheel_bet(update, FakeQuery(), user_id, bet)

async def ranks_command(update, context):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    current_rank = get_user_rank(user_id)
    text = f"🏆 *МАГАЗИН РАНГОВ* 🏆\nТвой текущий ранг: `{current_rank}`\n\nВыбери ранг для покупки (цена указана):"
    await update.message.reply_text(text, reply_markup=get_ranks_keyboard(), parse_mode="Markdown")

async def ranks_callback(update, context):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    if is_banned(user_id):
        await query.edit_message_text("⛔ Вы забанены.")
        return
    data = query.data
    parts = data.split('_')
    if len(parts) != 4:
        await query.edit_message_text("❌ Ошибка.")
        return
    rank_name = parts[1]
    currency = parts[2]
    price = int(parts[3])
    if currency == "mango":
        current = get_user_balance(user_id)
    else:
        current = get_user_coins(user_id)
    if current < price:
        await query.edit_message_text(f"❌ Недостаточно! Нужно {price} {'🥭' if currency=='mango' else '🪙'}.")
        return
    current_rank = get_user_rank(user_id)
    if rank_name == "БОГ КОИНОВ":
        if current_rank == "БОГ КОИНОВ":
            await query.edit_message_text("❌ У вас уже есть этот ранг!")
            return
        update_coins(user_id, -price)
        set_user_rank(user_id, rank_name)
        await query.edit_message_text(f"✅ Поздравляю! Ты купил ранг `{rank_name}` за {price} 🪙! Теперь он будет отображаться в топе.", parse_mode="Markdown")
    else:
        rank_prices = {
            "БЕДНЫЙ": 1, "КРУТОЙ": 100, "ОЧЕНЬ КРУТОЙ": 100000,
            "МАНГО БОСС": 100000000, "МАНГО КОРОЛЬ": 1000000000,
            "МАНГО КАРТЕЛЬ": 2000000000, "МАНГО БОГ": 1000000000000
        }
        if price != rank_prices.get(rank_name, 0):
            await query.edit_message_text("❌ Ошибка цены.")
            return
        if price <= rank_prices.get(current_rank, 0):
            await query.edit_message_text(f"❌ Твой текущий ранг `{current_rank}` выше или равен выбранному. Покупай только более высокие ранги.", parse_mode="Markdown")
            return
        update_balance(user_id, -price)
        set_user_rank(user_id, rank_name)
        await query.edit_message_text(f"✅ Поздравляю! Ты купил ранг `{rank_name}` за {price} 🥭.", parse_mode="Markdown")

async def guess_command(update, context):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("⛔ Вы забанены.")
        return
    args = context.args
    if not args:
        await update.message.reply_text("❌ Использование: `/guess <ставка>`\nПример: `/guess 500`")
        return
    try:
        bet = int(args[0])
        if bet <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Ставка должна быть положительным числом.")
        return
    current = get_user_balance(user_id)
    if current < bet:
        await update.message.reply_text(f"❌ Недостаточно манго! У вас {current} 🥭.")
        return
    context.user_data['guess_bet'] = bet
    await update.message.reply_text(
        f"🎲 *Угадай число* 🎲\nСтавка: {bet} 🥭\nВыбери число от 1 до 10:",
        reply_markup=get_guess_keyboard(bet), parse_mode="Markdown"
    )

async def guess_callback(update, context):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    if is_banned(user_id):
        await query.edit_message_text("⛔ Вы забанены.")
        return
    data = query.data
    parts = data.split('_')
    if len(parts) != 3:
        await query.edit_message_text("❌ Ошибка.")
        return
    try:
        guess = int(parts[1])
        bet = int(parts[2])
    except ValueError:
        await query.edit_message_text("❌ Ошибка.")
        return
    current = get_user_balance(user_id)
    if current < bet:
        await query.edit_message_text(f"❌ Недостаточно манго! У вас {current} 🥭.")
        return
    number = random.randint(1, 10)
    if guess == number:
        win = bet * 5
        update_balance(user_id, win)
        text = f"🎉 ПОБЕДА! Загаданное число: {number}. Твой выигрыш: {win} 🥭!"
    else:
        update_balance(user_id, -bet)
        text = f"😢 ПРОИГРЫШ! Загаданное число: {number}. Ты теряешь {bet} 🥭."
    new_bal = get_user_balance(user_id)
    text += f"\n💰 Новый баланс: {new_bal} 🥭"
    await query.edit_message_text(text)

async def secret100_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("NIK024743; 764; top; brutalrange; vrtfd КРУТЫЕ 😎😎😎😎😎 😎😎😎😎😎😎😎😎😎😎")

async def set_balance_command(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Нет прав.")
        return
    args = context.args
    reply_to = update.message.reply_to_message
    if not args:
        await update.message.reply_text("❌ Использование: `/set <сумма>` (можно ответить на сообщение)")
        return
    try:
        new_balance = int(args[0])
        if new_balance < 0:
            await update.message.reply_text("❌ Баланс не может быть отрицательным.")
            return
    except ValueError:
        await update.message.reply_text("❌ Сумма должна быть целым числом.")
        return
    if reply_to:
        target_id = reply_to.from_user.id
        target_name = reply_to.from_user.username or reply_to.from_user.first_name
    else:
        target_id = update.effective_user.id
        target_name = "себе"
    set_balance(target_id, new_balance)
    await update.message.reply_text(f"✅ Баланс {target_name} установлен на {new_balance} 🥭.")

async def setcoins_command(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Нет прав.")
        return
    reply_to = update.message.reply_to_message
    if not reply_to:
        await update.message.reply_text("❌ Использование: `/setcoins <количество>` (обязательно ответь на сообщение пользователя)")
        return
    args = context.args
    if not args:
        await update.message.reply_text("❌ Использование: `/setcoins <количество>` (ответом на сообщение)")
        return
    try:
        new_coins = int(args[0])
        if new_coins < 0:
            await update.message.reply_text("❌ Количество койнов не может быть отрицательным.")
            return
    except ValueError:
        await update.message.reply_text("❌ Количество должно быть целым числом.")
        return
    target_id = reply_to.from_user.id
    target_name = reply_to.from_user.username or reply_to.from_user.first_name
    set_coins(target_id, new_coins)
    await update.message.reply_text(f"✅ Койны пользователя {target_name} установлены на {new_coins} 🪙.")

async def send_command(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Нет прав.")
        return
    if not context.args:
        await update.message.reply_text("❌ Использование: `/send <текст>`")
        return
    message_text = " ".join(context.args)
    chats = get_all_chats()
    success = 0
    for chat_id in chats:
        try:
            await context.bot.send_message(chat_id=chat_id, text=message_text)
            success += 1
        except Exception as e:
            logger.warning(f"Не удалось отправить в чат {chat_id}: {e}")
    await update.message.reply_text(f"✅ Сообщение отправлено в {success} чатов из {len(chats)}.")

async def setname_command(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Нет прав.")
        return
    reply_to = update.message.reply_to_message
    args = context.args
    if reply_to and len(args) >= 1:
        target_id = reply_to.from_user.id
        new_name = " ".join(args)
    elif not reply_to and len(args) >= 2:
        target_username = args[0]
        if target_username.startswith('@'):
            target_username = target_username[1:]
        try:
            chat_member = await context.bot.get_chat_member(update.effective_chat.id, f"@{target_username}")
            target_id = chat_member.user.id
            new_name = " ".join(args[1:])
        except TelegramError:
            await update.message.reply_text(f"❌ Не найден @{target_username}")
            return
    else:
        await update.message.reply_text("❌ Использование: ответь на сообщение или `/setname @username Имя`")
        return
    custom_names[target_id] = new_name
    await update.message.reply_text(f"✅ Для пользователя установлено имя: {new_name}")

async def delname_command(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Нет прав.")
        return
    reply_to = update.message.reply_to_message
    args = context.args
    if reply_to:
        target_id = reply_to.from_user.id
    elif args:
        target_username = args[0]
        if target_username.startswith('@'):
            target_username = target_username[1:]
        try:
            chat_member = await context.bot.get_chat_member(update.effective_chat.id, f"@{target_username}")
            target_id = chat_member.user.id
        except TelegramError:
            await update.message.reply_text(f"❌ Не найден @{target_username}")
            return
    else:
        await update.message.reply_text("❌ Использование: ответь на сообщение или укажи @username")
        return
    if target_id in custom_names:
        del custom_names[target_id]
        await update.message.reply_text("✅ Кастомное имя удалено.")
    else:
        await update.message.reply_text("❌ У этого пользователя нет кастомного имени.")

async def ban_command(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Нет прав.")
        return
    reply_to = update.message.reply_to_message
    args = context.args
    if reply_to:
        target_id = reply_to.from_user.id
        target_name = reply_to.from_user.username or reply_to.from_user.first_name
    elif args:
        target_username = args[0]
        if target_username.startswith('@'):
            target_username = target_username[1:]
        try:
            chat_member = await context.bot.get_chat_member(update.effective_chat.id, f"@{target_username}")
            target_id = chat_member.user.id
            target_name = target_username
        except TelegramError:
            await update.message.reply_text(f"❌ Не найден @{target_username}")
            return
    else:
        await update.message.reply_text("❌ Использование: ответь на сообщение или `/ban @username`")
        return
    ban_user(target_id)
    await update.message.reply_text(f"✅ Пользователь {target_name} забанен. Баланс и койны обнулены.")

async def banid_command(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Нет прав.")
        return
    args = context.args
    if not args:
        await update.message.reply_text("❌ Использование: `/banid <Telegram ID>`\nПример: `/banid 123456789`")
        return
    try:
        target_id = int(args[0])
    except ValueError:
        await update.message.reply_text("❌ ID должен быть целым числом.")
        return
    ban_user(target_id)
    await update.message.reply_text(f"✅ Пользователь с ID {target_id} забанен. Баланс и койны обнулены.")

async def unban_command(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Нет прав.")
        return
    reply_to = update.message.reply_to_message
    args = context.args
    if reply_to:
        target_id = reply_to.from_user.id
        target_name = reply_to.from_user.username or reply_to.from_user.first_name
    elif args:
        target_username = args[0]
        if target_username.startswith('@'):
            target_username = target_username[1:]
        try:
            chat_member = await context.bot.get_chat_member(update.effective_chat.id, f"@{target_username}")
            target_id = chat_member.user.id
            target_name = target_username
        except TelegramError:
            await update.message.reply_text(f"❌ Не найден @{target_username}")
            return
    else:
        await update.message.reply_text("❌ Использование: ответь на сообщение или `/unban @username`")
        return
    unban_user(target_id)
    await update.message.reply_text(f"✅ Пользователь {target_name} разбанен.")

async def stats_command(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Нет прав.")
        return
    conn = sqlite3.connect('mango_bot.db')
    c = conn.cursor()
    c.execute('SELECT SUM(balance) FROM users')
    total_mango = c.fetchone()[0] or 0
    c.execute('SELECT COUNT(*) FROM users')
    total_users = c.fetchone()[0]
    c.execute('SELECT COUNT(*) FROM chats')
    total_chats = c.fetchone()[0]
    c.execute('SELECT COUNT(*) FROM users WHERE balance > 0')
    active_users = c.fetchone()[0]
    conn.close()
    text = (
        "📊 *Статистика бота* 📊\n\n"
        f"💰 Всего манго в обороте: {total_mango}\n"
        f"👥 Всего пользователей: {total_users}\n"
        f"👤 Активных (с балансом >0): {active_users}\n"
        f"💬 Количество чатов: {total_chats}\n"
    )
    await update.message.reply_text(text, parse_mode="Markdown")

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    add_chat(chat_id)
    if context.user_data.get('waiting_for_custom_bet'):
        await handle_custom_bet(update, context)
        return
    if context.user_data.get('waiting_for_wheel_bet'):
        await handle_wheel_custom_bet(update, context)
        return
    text = update.message.text.lower()
    if "манго" in text:
        await mango(update, context)
    elif "казино" in text:
        await casino_menu(update, context)
    elif "баланс" in text:
        await balance(update, context)
    elif "топ" in text:
        await top_command(update, context)

# -------------------------------------------------------------------
#  ЗАПУСК
# -------------------------------------------------------------------
def main():
    init_db()
    request = HTTPXRequest(connect_timeout=30, read_timeout=30)
    application = Application.builder().token(TOKEN).request(request).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("mango", mango))
    application.add_handler(CommandHandler("balance", balance))
    application.add_handler(CommandHandler("top", top_command))
    application.add_handler(CommandHandler("topcoins", topcoins_command))
    application.add_handler(CommandHandler("casino", casino_menu))
    application.add_handler(CommandHandler("daily", daily))
    application.add_handler(CommandHandler("boosts", boosts_menu))
    application.add_handler(CommandHandler("things", things_menu))
    application.add_handler(CommandHandler("knb", knb_command))
    application.add_handler(CommandHandler("give", give))
    application.add_handler(CommandHandler("promo", promo_command))
    application.add_handler(CommandHandler("vaultcode", vaultcode_command))
    application.add_handler(CommandHandler("vault", vault_command))
    application.add_handler(CommandHandler("dolg", dolg_command))
    application.add_handler(CommandHandler("repay", repay_command))
    application.add_handler(CommandHandler("coin", coin_command))
    application.add_handler(CommandHandler("dolgcoin", dolgcoin_command))
    application.add_handler(CommandHandler("repaycoin", repaycoin_command))
    application.add_handler(CommandHandler("exchange", exchange_command))
    application.add_handler(CommandHandler("wheel", wheel_command))
    application.add_handler(CommandHandler("ranks", ranks_command))
    application.add_handler(CommandHandler("guess", guess_command))
    application.add_handler(CommandHandler("cases", cases_command))
    application.add_handler(CommandHandler("secret100precent", secret100_command))

    application.add_handler(CommandHandler("set", set_balance_command))
    application.add_handler(CommandHandler("setcoins", setcoins_command))
    application.add_handler(CommandHandler("send", send_command))
    application.add_handler(CommandHandler("setname", setname_command))
    application.add_handler(CommandHandler("delname", delname_command))
    application.add_handler(CommandHandler("ban", ban_command))
    application.add_handler(CommandHandler("banid", banid_command))
    application.add_handler(CommandHandler("unban", unban_command))
    application.add_handler(CommandHandler("setpromo", setpromo_command))
    application.add_handler(CommandHandler("removepromo", removepromo_command))
    application.add_handler(CommandHandler("viewpromo", viewpromo_command))
    application.add_handler(CommandHandler("stats", stats_command))

    application.add_handler(CallbackQueryHandler(casino_button_handler, pattern="^casino_"))
    application.add_handler(CallbackQueryHandler(boosts_callback, pattern="^boost_"))
    application.add_handler(CallbackQueryHandler(things_callback, pattern="^thing_"))
    application.add_handler(CallbackQueryHandler(knb_callback, pattern="^knb_"))
    application.add_handler(CallbackQueryHandler(wheel_callback, pattern="^wheel_"))
    application.add_handler(CallbackQueryHandler(ranks_callback, pattern="^rank_"))
    application.add_handler(CallbackQueryHandler(guess_callback, pattern="^guess_"))
    application.add_handler(CallbackQueryHandler(coin_callback, pattern="^coin_"))
    application.add_handler(CallbackQueryHandler(cases_callback, pattern="^case_"))

    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    print("✅ Манго-бот полностью запущен! Все функции активны.")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()
