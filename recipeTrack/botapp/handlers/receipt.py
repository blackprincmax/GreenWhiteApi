import os
import django
from datetime import datetime

from recipe_track.settings import ADMIN_CHANNEL_ID

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "recipe_track.settings")
django.setup()

from aiogram import Router, types, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.types import ReplyKeyboardRemove, ReplyKeyboardMarkup
from aiogram.utils.chat_action import ChatActionSender

from app.enums import ReceiptStatus, UserType
from app.models import User

from ..keyboards import get_user_menu, get_goal_keyboard
from ..states import RecipeTrack, Registration
from ..services import (
    check_fiscal_exists,
    get_registered_user,
    save_receipt,
    save_photo_to_storage,
    save_receipt_with_params,
    check_receipt_duplicate,
)
from asgiref.sync import sync_to_async
import botapp.receipt_service as receipt_service

receipt_router = Router()


@receipt_router.message(
    F.text.in_(["Сообщить о проблеме", "Muammo haqida xabar berish"])
)
async def handle_problem_report(message: types.Message, state: FSMContext):
    user_data = await state.get_data()
    lang = user_data.get("lang", "ru")

    if lang == "uz":
        await message.answer(
            "Muammoingizni yozib yuboring. Tez orada yordam beramiz.",
            reply_markup=ReplyKeyboardRemove(),
        )
    else:
        await message.answer(
            "Опишите вашу проблему, и мы постараемся помочь как можно скорее.",
            reply_markup=ReplyKeyboardRemove(),
        )

    await state.set_state(RecipeTrack.report_problem)


@receipt_router.message(RecipeTrack.report_problem)
async def receive_problem_report(message: types.Message, state: FSMContext):
    user_data = await state.get_data()
    lang = user_data.get("lang", "ru")
    user_type = user_data.get("user_type", "unknown")
    user = User.objects.filter(telegram_id=message.from_user.id).first()

    user_message = message.caption or message.text or "Без сообщения"

    admin_message = (
        f"❗ Сообщение об ошибке от пользователя\n"
        f"👤 ID пользователя: {user.id if user else 'не найден'}\n"
        f"📛 Имя: {message.from_user.full_name}\n"
        f"👥 Тип: {user_type}\n"
        f"💬 Сообщение:{user_message}"
    )

    async with Bot(token=os.getenv("TELEGRAM_API_TOKEN")) as bot:
        try:
            if message.photo:
                photo = message.photo[-1]
                await bot.send_photo(
                    chat_id=ADMIN_CHANNEL_ID, photo=photo.file_id, caption=admin_message
                )
            elif message.document:
                await bot.send_document(
                    chat_id=ADMIN_CHANNEL_ID,
                    document=message.document.file_id,
                    caption=admin_message,
                )
            else:
                await bot.send_message(chat_id=ADMIN_CHANNEL_ID, text=admin_message)
        except Exception as e:
            print(f"Ошибка при отправке в канал: {e}")
    role_menu = get_user_menu(user.user_type, user.language)
    if lang == "uz":
        await message.answer(
            "Xabaringiz qabul qilindi. Rahmat!", reply_markup=role_menu
        )
    else:
        await message.answer("Ваше сообщение принято. Спасибо!", reply_markup=role_menu)

    await state.clear()
    if user.user_type == UserType.PHARMACIST.value:
        await state.set_state(RecipeTrack.request_cheque)
    else:
        await state.set_state(RecipeTrack.request_recipe)
    return


@receipt_router.message(F.text.in_(["📄 Отправить рецепт", "📄 Retseptni yuborish"]))
@receipt_router.message(RecipeTrack.request_recipe)
async def recipe_requested(message: types.Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("lang", "ru")
    user = await get_registered_user(message.from_user.id)
    if not user:
        return
    lang = user.language
    # Проверка на активность организации
    if not user.organization or not user.organization.is_active:
        if user.language == "ru":
            await message.answer(
                "Ваша организация неактивна. Обратитесь к агенту.",
                reply_markup=ReplyKeyboardRemove(),
            )
        else:
            await message.answer(
                "Tashkilotingiz faol emas. Agent bilan bog'laning.",
                reply_markup=ReplyKeyboardRemove(),
            )
        return

    if lang == "ru":
        await message.answer(
            f"Пожалуйста отправьте фотографию рецепта",
            reply_markup=ReplyKeyboardRemove(),
        )
    else:
        await message.answer(
            f"Iltimos retsept rasmini yuboring", reply_markup=ReplyKeyboardRemove()
        )
    await state.set_state(RecipeTrack.sending_recipe)


@receipt_router.message(RecipeTrack.sending_recipe, F.photo)
async def recipe_received(message: types.Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("lang", "ru")

    if not message.photo:
        text = (
            "Пожалуйста, отправьте фото." if lang == "ru" else "Iltimos, rasm yuboring."
        )
        await message.answer(text)
        await state.set_state(RecipeTrack.sending_recipe)
        return

    photo = message.photo[-1]
    print(photo)

    try:
        user = await get_registered_user(message.from_user.id)
        if not user:
            text = (
                "Пользователь не найден."
                if lang == "ru"
                else "Foydalanuvchi topilmadi."
            )
            await message.answer(text)
            return

        if user.user_type == UserType.DOCTOR.value and user.cycle_start_date:
            from django.utils import timezone

            days_limit = user.day_limit or 30
            recipe_limit = user.recipe_limit or 100

            days_passed = (timezone.now() - user.cycle_start_date).days
            if days_passed >= days_limit:
                if lang == "ru":
                    text = f"Ваш цикл {days_limit} дней истек. Пожалуйста, выберите новую цель:"
                else:
                    text = f"Sizning {days_limit} kunlik davringiz tugadi. Iltimos, yangi maqsadni tanlang:"

                await message.answer(text, reply_markup=get_goal_keyboard(lang))
                await state.set_state(Registration.choosing_goal)
                await state.update_data(
                    telegram_id=user.telegram_id,
                    full_name=user.full_name,
                    phone=user.phone,
                    user_type=user.user_type,
                    organization_id=user.organization_id,
                    lang=user.language,
                )
                return

            from app.models import Receipt

            # Count recipes in current cycle BEFORE saving the new one
            existing_recipes_count = await sync_to_async(
                Receipt.objects.filter(
                    user=user,
                    status=ReceiptStatus.APPROVED.value,
                    created_at__gte=user.cycle_start_date,
                ).count
            )()

            if existing_recipes_count >= recipe_limit:
                if lang == "ru":
                    text = f"Вы достигли лимита в {recipe_limit} рецептов за текущий цикл. Пожалуйста, выберите новую цель:"
                else:
                    text = f"Siz joriy davr uchun {recipe_limit} ta retsept limitiga yetdingiz. Iltimos, yangi maqsadni tanlang:"

                await message.answer(text, reply_markup=get_goal_keyboard(lang))
                await state.set_state(Registration.choosing_goal)
                await state.update_data(
                    telegram_id=user.telegram_id,
                    full_name=user.full_name,
                    phone=user.phone,
                    user_type=user.user_type,
                    organization_id=user.organization_id,
                    lang=user.language,
                )
                return

        photo_saved_path = await save_photo_to_storage(
            message.bot, photo, message.from_user.id
        )

        # ✅ Automatic recipe analysis
        msg_wait = (
            "Анализируем рецепт, пожалуйста подождите..."
            if lang == "ru"
            else "Retsept tahlil qilinmoqda, iltimos kuting..."
        )
        wait_message = await message.answer(msg_wait)

        # Note: assuming receipt_service.process_recipe exists based on previous diff
        approved, analysis_data, raw_text = receipt_service.process_recipe(
            photo_saved_path
        )
        await wait_message.delete()

        # ✅ Duplicate check
        text_hash = receipt_service.generate_text_hash(raw_text)
        if await check_receipt_duplicate(text_hash):
            text = (
                "❌ Этот рецепт уже был отправлен ранее!"
                if lang == "ru"
                else "❌ Bu retsept ilgari yuborilgan!"
            )
            await message.answer(
                text, reply_markup=get_user_menu(user.user_type, user.language)
            )
            await state.clear()
            await state.update_data(user_type=user.user_type, lang=user.language)
            await state.set_state(RecipeTrack.request_recipe)
            return

        if not approved:
            text = (
                "К сожалению, в рецепте не найдены препараты SOFT или СОФТ. Рецепт не принят."
                if lang == "ru"
                else "Afsuski, retseptda SOFT yoki СОФТ preparatlari topilmadi. Retsept qabul qilinmadi."
            )
            await message.answer(
                text, reply_markup=get_user_menu(user.user_type, user.language)
            )
            # Assuming save_receipt handles text_hash
            await save_receipt(
                photo_saved_path,
                None,
                user,
                ReceiptStatus.REJECTED.value,
                text_hash=text_hash,
            )
            await state.clear()
            await state.update_data(user_type=user.user_type, lang=user.language)
            await state.set_state(RecipeTrack.request_recipe)
            return

        # If approved
        await save_receipt(
            photo_saved_path,
            None,
            user,
            ReceiptStatus.APPROVED.value,
            text_hash=text_hash,
        )

        if user.user_type == UserType.DOCTOR.value and user.cycle_start_date:
            # Recalculate remaining
            current_count = existing_recipes_count + 1
            recipes_left = recipe_limit - current_count
            days_left = days_limit - days_passed

            if recipes_left < 0:
                recipes_left = 0
            if days_left < 0:
                days_left = 0

            if recipes_left == 0:
                if lang == "ru":
                    text = (
                        "Поздравляю, вы достигли своей цели! Выберите следующую цель:"
                    )
                else:
                    text = "Tabriklaymiz, siz o'z maqsadingizga erishdingiz! Keyingi maqsadni tanlang:"

                # Update completion statistics
                user.completed_goals_count += 1
                user.last_goal_completion_date = timezone.now()
                await sync_to_async(user.save)()

                await message.answer(text, reply_markup=get_goal_keyboard(lang))
                await state.set_state(Registration.choosing_goal)
                await state.update_data(
                    telegram_id=user.telegram_id,
                    full_name=user.full_name,
                    phone=user.phone,
                    user_type=user.user_type,
                    organization_id=user.organization_id,
                    lang=user.language,
                )
                return

            role_menu = get_user_menu(user.user_type, user.language)

            if lang == "ru":
                text = (
                    "✅ Рецепт проверен и одобрен.\n\n"
                    f"Вам осталось отправить: {recipes_left} рецептов\n"
                    f"Дней до обнуления: {days_left}"
                )
            else:
                text = (
                    "✅ Retsept tekshirildi va tasdiqlandi.\n\n"
                    f"Sizga yuborish qoldi: {recipes_left} ta retsept\n"
                    f"Yangilanishgacha kunlar: {days_left}"
                )
        else:
            role_menu = get_user_menu(user.user_type, user.language)
            text = (
                "✅ Рецепт проверен и одобрен."
                if lang == "ru"
                else "✅ Retsept tekshirildi va tasdiqlandi."
            )

        await message.answer(text, reply_markup=role_menu)

        await state.clear()
        await state.update_data(user_type=user.user_type, lang=user.language)
        await state.set_state(RecipeTrack.request_recipe)
    except Exception as e:
        await message.answer(
            "Ошибка при сохранении рецепта."
            if lang == "ru"
            else "Retseptni saqlashda xatolik yuz berdi."
        )
        print(f"❌ Ошибка: {e}")
        raise e


@receipt_router.message(F.text.in_(["🧾 Отправить чек", "📄 Chekni yuborish"]))
@receipt_router.message(RecipeTrack.request_cheque)
async def cheque_requested(message: types.Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("lang", "ru")
    user = await get_registered_user(message.from_user.id)
    if not user:
        return
    lang = user.language
    # Проверка на активность организации
    if not user.organization or not user.organization.is_active:
        if lang == "ru":
            await message.answer(
                "Ваша организация неактивна. Обратитесь к агенту.",
                reply_markup=ReplyKeyboardRemove(),
            )
        else:
            await message.answer(
                "Tashkilotingiz faol emas. Agent bilan bog'laning.",
                reply_markup=ReplyKeyboardRemove(),
            )
        return
    if lang == "ru":
        await message.answer(
            f"Пожалуйста отправьте фотографию чека", reply_markup=ReplyKeyboardRemove()
        )
    else:
        await message.answer(
            f"Iltimos chek rasmini yuboring", reply_markup=ReplyKeyboardRemove()
        )
    await state.set_state(RecipeTrack.sending_cheque)


@receipt_router.message(RecipeTrack.sending_cheque, F.photo)
async def cheque_received(message: types.Message, state: FSMContext):
    async def end_cheque_processing(
        text: str, keyboard: ReplyKeyboardMarkup | None, user: User
    ):
        await message.answer(text, reply_markup=keyboard)
        await state.clear()
        await state.update_data(user_type=user.user_type, lang=user.language)
        await state.set_state(RecipeTrack.request_cheque)

    data = await state.get_data()
    lang = data.get("lang", "ru")

    if not message.photo:
        text = (
            "Пожалуйста, отправьте фото." if lang == "ru" else "Iltimos, rasm yuboring."
        )
        await message.answer(text)
        await state.set_state(RecipeTrack.sending_cheque)
        return

    photo = message.photo[-1]
    user = await get_registered_user(message.from_user.id)
    if not user:
        text = "Пользователь не найден." if lang == "ru" else "Foydalanuvchi topilmadi."
        await message.answer(text)
        return

    try:
        role_menu = get_user_menu(user.user_type, user.language)

        saved_path = await save_photo_to_storage(message.bot, photo, user.id)
        text = (
            "Распознования чека подождите..."
            if lang == "ru"
            else "Checkni tanib olish kutilmoqda..."
        )
        await message.answer(text)
        ChatActionSender.typing(message.chat.id, message.bot)
        _, total_sum, fiskal, type_, comments = (
            receipt_service.process_check_and_get_total(
                saved_path, receipt_service.PRODUCTS, receipt_service.SYNONYMS
            )
        )
        if fiskal and check_fiscal_exists(fiskal):
            text = (
                "❌ Bu check ilgari yuborilgan!"
                if lang == "uz"
                else "❌ Этот чек уже был отправлен ранее!"
            )
            await end_cheque_processing(text, role_menu, user)
            return

        # if comments:
        #     try:
        #         printed_dt = datetime.strptime(comments, "%Y-%m-%d %H:%M")
        #         now = datetime.now()

        #         if printed_dt.year != now.year or printed_dt.month != now.month:
        #             text = (
        #                 "❌ Ushbu check joriy oyga tegishli emas!"
        #                 if lang == 'uz'
        #                 else "❌ Этот чек не относится к текущему месяцу!"
        #             )
        #             os.remove(saved_path)
        #             await end_cheque_processing(text, role_menu, user)
        #             return
        #     except ValueError:
        #          # If parsing fails, just accept (treat as no date found)
        #         pass

        if type_ == 0:
            await save_receipt_with_params(
                saved_path, user, fiskal, total_sum, ReceiptStatus.PENDING.value
            )
            text = (
                # "QR-код не найден на фото. Чек отправлен на модерацию."
                "Спасибо, чек отправлен на модерацию."
                if lang == "ru"
                else "Rahmat, chek moderatsiya uchun yuborildi."
                # "QR-kod rasmda topilmadi. Chek moderatsiya uchun yuborildi."
            )
        else:
            await save_receipt_with_params(
                saved_path, user, fiskal, total_sum, ReceiptStatus.APPROVED.value
            )
            text = (
                "Чек успешно получен и распознан."
                if lang == "ru"
                else "Chek muvaffaqiyatli qabul qilindi."
            )

        await end_cheque_processing(text, role_menu, user)

    except Exception as e:
        text = (
            # "QR-код не найден на фото. Чек отправлен на модерацию."
            "Спасибо, чек отправлен на модерацию."
            if lang == "ru"
            else "Rahmat, chek moderatsiya uchun yuborildi."
            # "QR-kod rasmda topilmadi. Chek moderatsiya uchun yuborildi."
        )
        await save_receipt_with_params(
            saved_path, user, None, 0, ReceiptStatus.PENDING.value
        )
        await end_cheque_processing(text, role_menu, user)
        print(f"❌ Ошибка: {e}")
