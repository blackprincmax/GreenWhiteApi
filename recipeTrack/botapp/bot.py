import os
import asyncio
import django
from dotenv import load_dotenv

from aiogram import Bot, Dispatcher, F
from aiogram.types import Message
from aiogram.fsm.strategy import FSMStrategy
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.state import default_state
from aiogram.filters import StateFilter

from botapp.handlers.receipt import receipt_router
from botapp.handlers.registration import registration_router

# Настройка Django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "recipe_track.settings")
os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
django.setup()

# Загрузка токена
load_dotenv()
API_TOKEN = os.getenv("TELEGRAM_API_TOKEN")

# Создание бота и диспетчера
bot = Bot(token=API_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage, fsm_strategy=FSMStrategy.CHAT)

# Подключение маршрутов
dp.include_router(registration_router)
dp.include_router(receipt_router)

@dp.message(StateFilter(default_state), ~F.text.startswith("/"), F.text != "📄 Отправить рецепт", F.text != '📄 Retseptni yuborish', F.text != '🧾 Отправить чек', F.text != '📄 Chekni yuborish')
async def handle_empty_state(message: Message):
    await message.answer("Для начала работы с ботом, пожалуйста, отправьте команду /start.\n\nBot bilan ishlashni boshlash uchun /start buyrug'ini yuboring")

# Основной запуск
async def main():
    print("Bot is starting...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())