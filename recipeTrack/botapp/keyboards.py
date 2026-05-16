from aiogram.types import ReplyKeyboardMarkup, KeyboardButton

from app.enums import UserType


def get_language_keyboard():
    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Русский 🇷🇺"), KeyboardButton(text="O'zbek 🇺🇿")]
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
    return keyboard


def get_user_type_keyboard(lang: str) -> ReplyKeyboardMarkup:
    from app.enums import UserType

    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text=UserType.DOCTOR.label(lang)),
                KeyboardButton(text=UserType.PHARMACIST.label(lang)),
            ]
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def get_phone_request_keyboard(lang) -> ReplyKeyboardMarkup:
    text = "Отправить номер телефона"
    if lang == "uz":
        text = "Telefon raqamini yuborish"

    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=text, request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def get_regions_keyboard(regions: list, lang) -> ReplyKeyboardMarkup:
    keyboard = []

    for region in regions:
        if lang == "uz":
            keyboard.append([KeyboardButton(text=region.name_uz)])
        else:
            keyboard.append([KeyboardButton(text=region.name_ru)])

    return ReplyKeyboardMarkup(
        keyboard=keyboard, resize_keyboard=True, one_time_keyboard=True
    )


def get_managers_keyboard(managers: list) -> ReplyKeyboardMarkup:
    keyboard = []

    for manager in managers:
        keyboard.append([KeyboardButton(text=manager.name)])

    return ReplyKeyboardMarkup(
        keyboard=keyboard, resize_keyboard=True, one_time_keyboard=True
    )


def get_user_menu(user_type: str, lang: str = "ru") -> ReplyKeyboardMarkup:
    if user_type == UserType.DOCTOR.value:
        label = "📄 Отправить рецепт" if lang == "ru" else "📄 Retseptni yuborish"
    elif user_type == UserType.PHARMACIST.value:
        label = "🧾 Отправить чек" if lang == "ru" else "📄 Chekni yuborish"
    else:
        label = "🔙 Назад" if lang == "ru" else "🔙 Orqaga"

    problem_label = (
        "Сообщить о проблеме" if lang == "ru" else "Muammo haqida xabar berish"
    )

    return ReplyKeyboardMarkup(
        resize_keyboard=True,
        keyboard=[
            [KeyboardButton(text=label), KeyboardButton(text=problem_label)],
        ],
    )


def get_goal_keyboard(lang: str) -> ReplyKeyboardMarkup:
    if lang == "uz":
        goals = [
            "30 kunda 100 ta chek",
        ]
    else:
        goals = [
            "100 чеков за 30 дней",
        ]

    keyboard = [[KeyboardButton(text=goal)] for goal in goals]
    return ReplyKeyboardMarkup(
        keyboard=keyboard, resize_keyboard=True, one_time_keyboard=True
    )
