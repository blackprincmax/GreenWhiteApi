import os
import django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'recipe_track.settings')
django.setup()
from django.utils import timezone

from aiogram import Router, types, F
from aiogram.filters import Command, CommandStart, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import ReplyKeyboardRemove

from app.enums import UserType

from ..keyboards import get_user_type_keyboard, get_phone_request_keyboard, get_language_keyboard, \
    get_user_menu, get_regions_keyboard, get_managers_keyboard
from ..states import Registration, RecipeTrack
from ..services import get_registered_user, get_active_invite_link, save_user, get_all_regions, get_region_by_name, \
    get_organization_by_name, create_new_organization, get_all_managers, get_manager_by_name
from ..keyboards import get_goal_keyboard

registration_router = Router()


@registration_router.message(CommandStart(deep_link=True))
@registration_router.message(Command(commands=["start", "register"]))
async def start_registration(message: types.Message, command: CommandObject, state: FSMContext):
    token = command.args
    telegram_id = message.from_user.id

    existing_user = await get_registered_user(telegram_id)
    if existing_user:
        # Проверка на активность организации
        if not existing_user.organization or not existing_user.organization.is_active:
            if existing_user.language == "ru":
                await message.answer("Ваша организация неактивна. Обратитесь к агенту.", reply_markup=ReplyKeyboardRemove())
            else:
                await message.answer("Tashkilotingiz faol emas. Agent bilan bog'laning.", reply_markup=ReplyKeyboardRemove())
            return
        
        # Check for cycle expiration (only for doctors)
        is_cycle_expired = False
        if existing_user.user_type == UserType.DOCTOR.value and existing_user.cycle_start_date:
            days_passed = (timezone.now() - existing_user.cycle_start_date).days
            if days_passed >= (existing_user.day_limit or 120):
                is_cycle_expired = True
        
        # If user exists and cycle is NOT expired, show welcome back
        if not is_cycle_expired:
            role_menu = get_user_menu(existing_user.user_type, existing_user.language)

            if existing_user.language == "ru":
                await message.answer(f"Добро пожаловать, {existing_user.full_name}!", reply_markup=role_menu)
            else:
                await message.answer(f"Xush kelibsiz, {existing_user.full_name}!", reply_markup=role_menu)

            await state.clear()
            await state.update_data(user_type=existing_user.user_type, lang=existing_user.language)
            if existing_user.user_type == UserType.PHARMACIST.value:
                await state.set_state(RecipeTrack.request_cheque)
            else:
                await state.set_state(RecipeTrack.request_recipe)
            return
        
        # If cycle is expired, proceed to goal selection
        if is_cycle_expired:
            if existing_user.language == "ru":
                await message.answer("Ваш цикл истек. Пожалуйста, выберите новую цель:", reply_markup=get_goal_keyboard(existing_user.language))
            else:
                await message.answer("Sizning davringiz tugadi. Iltimos, yangi maqsadni tanlang:", reply_markup=get_goal_keyboard(existing_user.language))
            
            await state.set_state(Registration.choosing_goal)
            await state.update_data(
                telegram_id=existing_user.telegram_id,
                full_name=existing_user.full_name,
                phone=existing_user.phone,
                user_type=existing_user.user_type,
                organization_id=existing_user.organization_id,
                lang=existing_user.language
            )
            return


    if token:
        invite = await get_active_invite_link(token)
        if invite:
            await state.update_data(invite_token=token, organization_id=invite.organization_id)

    await message.answer("Пожалуйста, выберите язык:\nIltimos, tilni tanlang:", reply_markup=get_language_keyboard())
    await state.set_state(Registration.choosing_language)


@registration_router.message(Registration.choosing_language)
async def language_selected(message: types.Message, state: FSMContext):
    lang_map = {
        "Русский 🇷🇺": "ru",
        "O'zbek 🇺🇿": "uz"
    }

    lang = lang_map.get(message.text)
    if not lang:
        await message.answer("Пожалуйста, выберите язык с помощью кнопок.\nIltimos, tugmalar yordamida tilni tanlang.")
        return
    
    user_type = UserType.DOCTOR.value
    await state.update_data(lang=lang, user_type=user_type)

    if lang == "ru":
        await message.answer("Добро пожаловать!")
    else:
        await message.answer("Xush kelibsiz!")

    if lang == "ru":
        await message.answer("Пожалуйста, отправьте ваш номер телефона, используя кнопку ниже:",
                             reply_markup=get_phone_request_keyboard(lang))
    else:
        await message.answer("Iltimos, quyidagi tugma orqali telefon raqamingizni yuboring:",
                             reply_markup=get_phone_request_keyboard(lang))
    await state.set_state(Registration.entering_phone)


@registration_router.message(F.content_type == types.ContentType.CONTACT, Registration.entering_phone)
async def phone_received(message: types.Message, state: FSMContext):
    data = await state.get_data()
    lang = data['lang']
    contact = message.contact
    if not contact or not contact.phone_number:
        if lang == "ru":
            await message.answer("Не удалось получить номер телефона. Пожалуйста, попробуйте снова.")
        else:
            await message.answer("Telefon raqamingizni olishning imkoni bo‘lmadi. Iltimos, qayta urinib ko‘ring.")
        return

    await state.update_data(
        phone=contact.phone_number,
        telegram_id = message.from_user.id
    )
    if lang == "ru":
        await message.answer("Введите ваше ФИО:", reply_markup=ReplyKeyboardRemove())
    else:
        await message.answer("Toʻliq ism familiyangizni kiriting:", reply_markup=ReplyKeyboardRemove())
    await state.set_state(Registration.entering_full_name)


@registration_router.message(Registration.entering_full_name)
async def full_name_entered(message: types.Message, state: FSMContext):
    await state.update_data(full_name=message.text)
    data = await state.get_data()
    lang = data['lang']

    invite_token = data.get("invite_token")
    if invite_token:
        user = await save_user(data)
        role_menu = get_user_menu(user.user_type, user.language)

        if lang == "ru":
            await message.answer(f"Спасибо! Вы успешно зарегистрированы.", reply_markup=role_menu)
        else:
            await message.answer(f"Rahmat! Siz muvaffaqiyatli ro‘yxatdan o‘tdingiz.",
                                 reply_markup=role_menu)
        await state.clear()
        await state.update_data(user_type=user.user_type, lang=user.language)
        if user.user_type == UserType.PHARMACIST.value:
            await state.set_state(RecipeTrack.request_cheque)
        else:
            await state.set_state(RecipeTrack.request_recipe)
        return

    regions = await get_all_regions()
    if lang == "uz":
        msg = "Hududingizni tanlang:"
    else:
        msg = "Выберите ваш регион:"

    await message.answer(msg, reply_markup=get_regions_keyboard(regions, lang))
    await state.set_state(Registration.choosing_region)


@registration_router.message(Registration.choosing_region)
async def region_selected(message: types.Message, state: FSMContext):
    data = await state.get_data()
    lang = data['lang']
    region = await get_region_by_name(message.text.strip(), lang)

    if not region:
        if lang == "ru":
            await message.answer("Пожалуйста, выберите регион из предложенных кнопок.")
        else:
            await message.answer("Iltimos, taklif etilgan tugmalardan birini bosib, hududingizni tanlang.")
        return

    await state.update_data(region_id=region.id)
    if lang == "ru":
        await message.answer("Введите название вашей организации:", reply_markup=ReplyKeyboardRemove())
    else:
        await message.answer("Tashkilotingiz nomini kiriting:", reply_markup=ReplyKeyboardRemove())
    await state.set_state(Registration.entering_organization)


@registration_router.message(Registration.entering_organization)
async def organization_entered(message: types.Message, state: FSMContext):
    await state.update_data(organization=message.text)
    data = await state.get_data()
    lang = data['lang']
    organization_name = message.text.strip()
    organization = await get_organization_by_name(organization_name)
    if not organization:
        organization = await create_new_organization(data)

    await state.update_data(organization_id=organization.id)

    if data.get("user_type") == UserType.DOCTOR.value:
        if lang == "ru":
            await message.answer("Выберите свою цель:", reply_markup=get_goal_keyboard(lang))
        else:
            await message.answer("Maqsadingizni tanlang:", reply_markup=get_goal_keyboard(lang))
        await state.set_state(Registration.choosing_goal)
        return

    data = await state.get_data()
    user = await save_user(data)
    role_menu = get_user_menu(user.user_type, user.language)
    if lang == "ru":
        await message.answer(f"Спасибо! Вы успешно зарегистрированы.", reply_markup=role_menu)
    else:
        await message.answer(f"Rahmat! Siz muvaffaqiyatli ro‘yxatdan o‘tdingiz.",
                             reply_markup=role_menu)
    await state.clear()
    await state.update_data(user_type=user.user_type, lang=user.language)
    if user.user_type == UserType.PHARMACIST.value:
        await state.set_state(RecipeTrack.request_cheque)
    else:
        await state.set_state(RecipeTrack.request_recipe)

@registration_router.message(Registration.choosing_goal)
async def goal_selected(message: types.Message, state: FSMContext):
    data = await state.get_data()
    lang = data['lang']
    goal_text = message.text

    if "100" in goal_text and "30" in goal_text:
        recipe_limit = 100
        day_limit = 30
    elif "1000" in goal_text and "120" in goal_text:
        recipe_limit = 1000
        day_limit = 120
    else:
        if lang == "ru":
            await message.answer("Пожалуйста, выберите цель с помощью кнопок.")
        else:
            await message.answer("Iltimos, tugmalar yordamida maqsadni tanlang.")
        return

    await state.update_data(recipe_limit=recipe_limit, day_limit=day_limit)
    data = await state.get_data()
    
    user = await save_user(data)
    role_menu = get_user_menu(user.user_type, user.language)
    
    if lang == "ru":
        await message.answer(f"Спасибо! Вы успешно зарегистрированы. Ваша цель: {recipe_limit} чеков за {day_limit} дней.", reply_markup=role_menu)
    else:
        await message.answer(f"Rahmat! Siz muvaffaqiyatli ro‘yxatdan o‘tdingiz. Maqsadingiz: {day_limit} kunda {recipe_limit} ta chek.",
                             reply_markup=role_menu)
    
    await state.clear()
    await state.update_data(user_type=user.user_type, lang=user.language)
    await state.set_state(RecipeTrack.request_recipe)