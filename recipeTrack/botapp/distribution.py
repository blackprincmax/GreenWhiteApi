from aiogram import Bot
import logging
import django

from aiogram.enums.parse_mode import ParseMode
import asyncio
from asgiref.sync import sync_to_async
from app.enums import ReceiptStatus, UserType
from dotenv import load_dotenv
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "recipe_track.settings")
os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
django.setup()

from app.models import User, Receipt


load_dotenv()
API_TOKEN = os.getenv("TELEGRAM_API_TOKEN")

bot = Bot(token=API_TOKEN)
users = User.objects.filter(user_type=UserType.DOCTOR.value).all()


async def broadcast_message():
    for user in users:
        recipe_limit = user.recipe_limit or 100
        existing_recipes_count = await sync_to_async(
            Receipt.objects.filter(
                user=user,
                status=ReceiptStatus.APPROVED.value,
                created_at__gte=user.cycle_start_date,
            ).count
        )()
        text = (
            f"Мы исправили ошибки. Теперь бот считает только подтвержденные рецепты ✅"
            f"Ваш текущий прогресс по цели: <b>{existing_recipes_count}</b> / {recipe_limit}"
        )
        try:
            await bot.send_message(
                chat_id=user.telegram_id,
                text=text,
                parse_mode=ParseMode.HTML,
            )
            logging.info(f"Отправлено сообщение пользователю {user.telegram_id}")
            await asyncio.sleep(0.1)
        except Exception as e:
            logging.error(
                f"Не удалось отправить сообщение пользователю {user.telegram_id}: {e}"
            )
    # message = await bot.send_photo(chat_id='76777495',
    #                      photo=FSInputFile('2026-01-24 14.38.39.jpg'),
    #                      caption=text,
    #                      parse_mode=ParseMode.HTML)
    # print(message.model_dump_json())
    await bot.close()


async def cmd_broadcast():
    await broadcast_message()


asyncio.run(cmd_broadcast())
