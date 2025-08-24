import asyncio
import json
import os
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram import F
from telethon import TelegramClient
from telethon.tl.functions.channels import InviteToChannelRequest, GetParticipantsRequest
from telethon.tl.types import ChannelParticipantsSearch
from telethon.errors import FloodWaitError, UserPrivacyRestrictedError, ChannelPrivateError, SessionPasswordNeededError
from collections import OrderedDict
import time

API_TOKEN = ""
CODES_FILE = ""
ACCOUNTS_FILE = ""
SESSIONS_DIR = ""

os.makedirs(SESSIONS_DIR, exist_ok=True)

bot = Bot(token=API_TOKEN)
dp = Dispatcher()

class AuthStates(StatesGroup):
    waiting_for_password = State()

class AddUsersStates(StatesGroup):
    waiting_account = State()
    waiting_channel = State()
    waiting_group = State()
    waiting_count = State()
    waiting_message_limit = State()

class AddAccountStates(StatesGroup):
    waiting_api_id = State()
    waiting_api_hash = State()
    waiting_phone = State()
    waiting_code = State()
    waiting_password = State()

def load_codes():
    with open(CODES_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_codes(data):
    with open(CODES_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def load_accounts():
    if os.path.exists(ACCOUNTS_FILE):
        with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"accounts": []}

def save_accounts(data):
    with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def get_user_accounts(user_id):
    accounts = load_accounts().get("accounts", [])
    return [acc for acc in accounts if acc.get("user_id") == user_id]

async def add_users_from_group(session_name, api_id, api_hash, channel_link, group_link, user_count, message_limit):
    session_path = os.path.join(SESSIONS_DIR, f"{session_name}.session")
    client = TelegramClient(session_path, api_id, api_hash)
    
    try:
        await client.start()
        me = await client.get_me()
        print(f"Авторизовано як {me.first_name} ({me.phone})")

        channel = await client.get_entity(channel_link)
        group = await client.get_entity(group_link)
        
        existing_participants = []
        try:
            participants = await client(GetParticipantsRequest(
                channel=channel,
                filter=ChannelParticipantsSearch(''),
                offset=0,
                limit=100,
                hash=0
            ))
            existing_participants = [user.id for user in participants.users]
        except Exception as e:
            print(f"Помилка отримання учасників каналу: {str(e)}")
        
        messages = await client.get_messages(group, limit=message_limit)
        
        unique_authors = OrderedDict()
        
        for message in messages:
            if (message.sender_id and 
                message.sender_id not in unique_authors and 
                message.sender_id not in existing_participants):
                try:
                    user = await client.get_entity(message.sender_id)
                    if not user.bot:
                        unique_authors[message.sender_id] = user
                except Exception as e:
                    print(f"Помилка отримання користувача {message.sender_id}: {str(e)}")
        
        print(f"Знайдено унікальних авторів для додавання: {len(unique_authors)}")
        
        added_count = 0
        failed_count = 0
        
        for user_id, user in unique_authors.items():
            if added_count >= user_count:
                break
                
            try:
                await client(InviteToChannelRequest(channel, [user]))
                await asyncio.sleep(2) 
                try:
                    participants_after = await client(GetParticipantsRequest(
                        channel=channel,
                        filter=ChannelParticipantsSearch(''),
                        offset=0,
                        limit=100,
                        hash=0
                    ))
                    
                    new_participants = [user.id for user in participants_after.users 
                                       if user.id not in existing_participants]
                    
                    if user_id in new_participants:
                        print(f"Успішно додано: {user.first_name} (ID: {user.id})")
                        added_count += 1
                    else:
                        print(f"Користувач {user.first_name} (ID: {user.id}) не з'явився в каналі")
                        failed_count += 1
                        
                except Exception as e:
                    print(f"Помилка перевірки додавання {user.first_name}: {str(e)}")
                    failed_count += 1
                await asyncio.sleep(10 + failed_count * 2)
                
            except FloodWaitError as e:
                print(f"Забагато запитів. Чекаємо {e.seconds} секунд...")
                await asyncio.sleep(e.seconds)
                continue
                
            except UserPrivacyRestrictedError:
                print(f"Користувач {user.first_name} має обмеження приватності")
                failed_count += 1
                
            except ChannelPrivateError:
                print("Помилка доступу до каналу. Перевірте права адміністратора.")
                break
                
            except Exception as e:
                print(f"Помилка додавання {user.first_name} (ID: {user.id}): {str(e)}")
                failed_count += 1
                await asyncio.sleep(5)
        
        return added_count
        
    except Exception as e:
        print(f"Сталася помилка: {str(e)}")
        return 0
    finally:
        await client.disconnect()

@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    data = load_codes()
    codes = data.get("codes", [])

    for item in codes:
        if item.get("used") and item.get("user_id") == user_id:
            keyboard = InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="Розпочати накрутку 👥", callback_data="option_1"),
                     InlineKeyboardButton(text="Додати акаунт ➕", callback_data="option_2"),
                     InlineKeyboardButton(text="Список акаунтів 📄", callback_data="option_3")]
                ]
            )
            await message.answer_animation("https://i.pinimg.com/originals/0e/98/44/0e9844465b3cdce0a0611850a07b7457.gif")
            await message.answer("Вітаю! Доступні дії:", reply_markup=keyboard)
            return

    await message.answer("Вітаю! Введіть пароль авторизації")
    await state.set_state(AuthStates.waiting_for_password)

@dp.message(AuthStates.waiting_for_password)
async def process_password(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    password = message.text.strip()
    data = load_codes()
    codes = data.get("codes", [])

    for item in codes:
        if item.get("password") == password:
            if item.get("used") and item.get("user_id") == user_id:
                await message.answer("Ви вже авторизовані.")
                return
            if item.get("used"):
                await message.answer("Цей пароль вже використовується іншим користувачем.")
                return
            item["used"] = True
            item["user_id"] = user_id
            save_codes(data)
            
            keyboard = InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="Розпочати накрутку", callback_data="option_1"),
                     InlineKeyboardButton(text="Додати акаунт", callback_data="option_2"),
                     InlineKeyboardButton(text="Список акаунтів", callback_data="option_3")]
                ]
            )
            
            await message.answer("Авторизація успішна! Доступ дозволено.", reply_markup=keyboard)
            await state.clear()
            return

    await message.answer("Невірний пароль. Спробуйте ще раз:")

@dp.callback_query(F.data == "option_1")
async def start_adding_users(callback: types.CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    accounts = get_user_accounts(user_id)
    
    if not accounts:
        await callback.message.answer("У вас немає доданих акаунтів. Спочатку додайте акаунт через меню 'Додати акаунт'")
        return
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[])
    for account in accounts:
        keyboard.inline_keyboard.append([
            InlineKeyboardButton(
                text=f"{account['session_name']} ({account['phone']})", 
                callback_data=f"select_account_{account['session_name']}"
            )
        ])
    
    await callback.message.answer("Оберіть акаунт для накрутки:", reply_markup=keyboard)
    await state.set_state(AddUsersStates.waiting_account)

@dp.callback_query(F.data.startswith("select_account_"))
async def select_account(callback: types.CallbackQuery, state: FSMContext):
    session_name = callback.data.replace("select_account_", "")
    await state.update_data(selected_account=session_name)
    await callback.message.answer("Введіть посилання на канал (куди додавати):")
    await state.set_state(AddUsersStates.waiting_channel)

@dp.message(AddUsersStates.waiting_channel)
async def process_channel(message: types.Message, state: FSMContext):
    await state.update_data(channel=message.text)
    await message.answer("Введіть посилання на групу (звідки брати користувачів):")
    await state.set_state(AddUsersStates.waiting_group)

@dp.message(AddUsersStates.waiting_group)
async def process_group(message: types.Message, state: FSMContext):
    await state.update_data(group=message.text)
    await message.answer("Введіть кількість користувачів для додавання:")
    await state.set_state(AddUsersStates.waiting_count)

@dp.message(AddUsersStates.waiting_count)
async def process_count(message: types.Message, state: FSMContext):
    try:
        user_count = int(message.text)
        await state.update_data(user_count=user_count)
        await message.answer("Введіть ліміт повідомлень для сканування (рекомендується 100-500):")
        await state.set_state(AddUsersStates.waiting_message_limit)
    except ValueError:
        await message.answer("Будь ласка, введіть число:")

@dp.message(AddUsersStates.waiting_message_limit)
async def process_message_limit(message: types.Message, state: FSMContext):
    try:
        message_limit = int(message.text)
        data = await state.get_data()
        channel = data.get('channel')
        group = data.get('group')
        user_count = data.get('user_count')
        session_name = data.get('selected_account')
        
        user_id = message.from_user.id
        accounts = get_user_accounts(user_id)
        selected_account = next((acc for acc in accounts if acc['session_name'] == session_name), None)
        
        if not selected_account:
            await message.answer("Помилка: акаунт не знайдено або у вас немає доступу до нього")
            await state.clear()
            return
        
        await message.answer("Починаємо додавання користувачів...")
        
        added_count = await add_users_from_group(
            session_name=session_name,
            api_id=selected_account['api_id'],
            api_hash=selected_account['api_hash'],
            channel_link=channel,
            group_link=group,
            user_count=user_count,
            message_limit=message_limit
        )
        
        await message.answer(f"Успішно додано користувачів: {added_count}")
        await state.clear()
        
    except ValueError:
        await message.answer("Будь ласка, введіть число:")

@dp.callback_query(F.data == "option_2")
async def add_account_start(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("Введіть API_ID (отримайте на my.telegram.org):")
    await state.set_state(AddAccountStates.waiting_api_id)

@dp.message(AddAccountStates.waiting_api_id)
async def process_api_id(message: types.Message, state: FSMContext):
    try:
        api_id = int(message.text)
        await state.update_data(api_id=api_id)
        await message.answer("Введіть API_HASH:")
        await state.set_state(AddAccountStates.waiting_api_hash)
    except ValueError:
        await message.answer("Будь ласка, введіть число:")

@dp.message(AddAccountStates.waiting_api_hash)
async def process_api_hash(message: types.Message, state: FSMContext):
    api_hash = message.text
    await state.update_data(api_hash=api_hash)
    await message.answer("Введіть номер телефону (у форматі +380123456789):")
    await state.set_state(AddAccountStates.waiting_phone)

@dp.message(AddAccountStates.waiting_phone)
async def process_phone(message: types.Message, state: FSMContext):
    phone = message.text
    await state.update_data(phone=phone)
    
    data = await state.get_data()
    api_id = data.get('api_id')
    api_hash = data.get('api_hash')
    
    session_name = f"account_{int(time.time())}_{message.from_user.id}"
    session_path = os.path.join(SESSIONS_DIR, f"{session_name}.session")
    
    client = TelegramClient(session_path, api_id, api_hash)
    
    try:
        await client.connect()
        sent_code = await client.send_code_request(phone)
        await state.update_data(
            session_name=session_name, 
            client=client,
            phone_code_hash=sent_code.phone_code_hash
        )
        await message.answer("Введіть код підтвердження з Telegram:")
        await state.set_state(AddAccountStates.waiting_code)
    except Exception as e:
        await message.answer(f"Помилка: {str(e)}")
        await state.clear()

@dp.message(AddAccountStates.waiting_code)
async def process_code(message: types.Message, state: FSMContext):
    code = message.text.replace('-', '')
    data = await state.get_data()
    client = data.get('client')
    phone = data.get('phone')
    session_name = data.get('session_name')
    api_id = data.get('api_id')
    api_hash = data.get('api_hash')
    phone_code_hash = data.get('phone_code_hash')
    
    try:
        await client.sign_in(
            phone=phone, 
            code=code,
            phone_code_hash=phone_code_hash
        )
        
        accounts = load_accounts()
        accounts["accounts"].append({
            "session_name": session_name,
            "phone": phone,
            "api_id": api_id,
            "api_hash": api_hash,
            "user_id": message.from_user.id
        })
        save_accounts(accounts)
        
        await message.answer("Акаунт успішно додано!")
        await client.disconnect()
        await state.clear()
    except SessionPasswordNeededError:
        await message.answer("Цей акаунт має двофакторну автентифікацію. Введіть пароль:")
        await state.set_state(AddAccountStates.waiting_password)
    except Exception as e:
        await message.answer(f"Помилка авторизації: {str(e)}. Спробуйте ще раз.")
        await state.clear()

@dp.message(AddAccountStates.waiting_password)
async def process_2fa_password(message: types.Message, state: FSMContext):
    password = message.text
    data = await state.get_data()
    client = data.get('client')
    phone = data.get('phone')
    session_name = data.get('session_name')
    api_id = data.get('api_id')
    api_hash = data.get('api_hash')
    
    try:
        await client.sign_in(password=password)
        
        accounts = load_accounts()
        accounts["accounts"].append({
            "session_name": session_name,
            "phone": phone,
            "api_id": api_id,
            "api_hash": api_hash,
            "user_id": message.from_user.id
        })
        save_accounts(accounts)
        
        await message.answer("Акаунт успішно додано!")
        await client.disconnect()
        await state.clear()
    except Exception as e:
        await message.answer(f"Помилка авторизації: {str(e)}. Спробуйте ще раз.")
        await state.clear()

@dp.callback_query(F.data == "option_3")
async def list_accounts(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    accounts = get_user_accounts(user_id)
    
    if not accounts:
        await callback.message.answer("У вас немає доданих акаунтів.")
        return
    
    response = "Ваші додані акаунти:\n\n"
    for i, account in enumerate(accounts, 1):
        response += f"{i}. {account['session_name']} ({account['phone']})\n"
    
    await callback.message.answer(response)

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())