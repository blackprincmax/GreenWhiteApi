from __future__ import annotations

from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = r"C:\Users\Jasurbek\Desktop\recipeTrack\db.sqlite3"


REGION_REPORT_ROWS = [
    {
        "number": 1,
        "display": "ТОШКЕНТ",
        "representative": "Абдиразакова Зиёда",
        "plan": 100,
        "aliases": ["Ташкент", "Tashkent", "ТОШКЕНТ"],
    },
    {
        "number": 2,
        "display": "ТОШКЕНТ ВИЛОЯТИ",
        "representative": "Ибрагимова Дилбархон",
        "plan": 30,
        "aliases": ["Таш.обл", "Tosh.vil", "ТОШКЕНТ ВИЛОЯТИ"],
    },
    {
        "number": 3,
        "display": "СИРДАРЁ",
        "representative": "Турабекова Ойбуви",
        "plan": 20,
        "aliases": ["Сирдаря", "Sirdaryo", "СИРДАРЁ"],
    },
    {
        "number": 4,
        "display": "ЖИЗЗАХ",
        "representative": "Усмонова Дилрабо",
        "plan": 20,
        "aliases": ["Джиззах", "Jizzax", "ЖИЗЗАХ"],
    },
    {
        "number": 5,
        "display": "САМАРКАНД",
        "representative": "Тагаева Бахора",
        "plan": 100,
        "aliases": ["Самарқанд", "Samarqand", "САМАРКАНД"],
    },
    {
        "number": 6,
        "display": "НАВОИЙ",
        "representative": "Каримова Феруза",
        "plan": 15,
        "aliases": ["Навоий", "Navoiy", "НАВОИЙ"],
    },
    {
        "number": 7,
        "display": "БУХОРО",
        "representative": "Каримова Феруза",
        "plan": 20,
        "aliases": ["Бухара", "Buxoro", "БУХОРО"],
    },
    {
        "number": 8,
        "display": "КАШКАДАРЁ",
        "representative": "Бутаева Хурсанд",
        "plan": 20,
        "aliases": ["Қашқадаря", "Qashqadaryo", "КАШКАДАРЁ"],
    },
    {
        "number": 9,
        "display": "СУРХОНДАРЁ",
        "representative": "ВАКАНТ",
        "plan": 15,
        "aliases": ["Сурхандаря", "Surxondaryo", "СУРХОНДАРЁ"],
    },
    {
        "number": 10,
        "display": "ХОРАЗМ",
        "representative": "ВАКАНТ",
        "plan": 15,
        "aliases": ["Хорезм", "Xorazm", "ХОРАЗМ"],
    },
    {
        "number": 11,
        "display": "КОРАКАЛПОГИСТОН",
        "representative": "Жумамуратова Шахсанем",
        "plan": 20,
        "aliases": ["Каракалпакская Республика", "Qoraqalpoq Respublikasi", "КОРАКАЛПОГИСТОН"],
    },
    {
        "number": 12,
        "display": "ФАРГОНА",
        "representative": "Хошимова Жумагул",
        "plan": 20,
        "aliases": ["Фергана", "Farg'ona", "ФАРГОНА"],
    },
    {
        "number": 13,
        "display": "АНДИЖОН",
        "representative": "Нематжонова Мухлиса",
        "plan": 30,
        "aliases": ["Андижан", "Andijon", "АНДИЖОН"],
    },
]
