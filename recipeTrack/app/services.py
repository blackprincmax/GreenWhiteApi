import os

from aiogram import Bot

from app.models import User


async def send_message_to_user(user_id: int, message: str):
    tg_bot = Bot(token=os.getenv("TELEGRAM_API_TOKEN"))
    user = User.objects.filter(id=user_id).first()
    if user.telegram_id:
        try:
            await tg_bot.send_message(chat_id=user.telegram_id, text=message)
        except Exception as e:
            print(f"Ошибка отправки Telegram-сообщения для {user.full_name}: {e}")


async def send_message_to_user_with_photo(user_id, photo_url, text):
    tg_bot = Bot(token=os.getenv("TELEGRAM_API_TOKEN"))
    user = User.objects.filter(id=user_id).first()

    if not user or not user.telegram_id:
        return

    try:
        await tg_bot.send_photo(
            chat_id=user.telegram_id,
            photo=photo_url,
            caption=text
        )
    except Exception as e:
        print(f"Ошибка отправки фото для {user.full_name}: {e}")