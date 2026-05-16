import asyncio
from urllib.parse import urljoin

from app.enums import ReceiptType, Language
from app.services import send_message_to_user_with_photo
from django.conf import settings

class NotifyReceiptRejectedUseCase:
    def __init__(self, receipt):
        self.receipt = receipt

    def run(self):
        if not self.receipt.user or not self.receipt.photo:
            return

        photo_url = f"{settings.DOMAIN}{self.receipt.photo}"
        if self.receipt.user.language == Language.RU:
            if self.receipt.type == ReceiptType.CHECK:
                text = "чек"
            else:
                text = "рецепт"

            text = (
                f"❌ Ваш {text} был отклонён.\n"
                f"Комментарий модератора:\n"
                f"{self.receipt.comment or 'Комментарий не указан'}\n"
                f"Отправьте данный {text} заново"
            )
        else:
            if self.receipt.type == ReceiptType.CHECK:
                text = "chek"
            else:
                text = "retsept"

            text = (
                f"❌ Ushbu {text}ingiz rad etildi.\n"
                f"Moderator kommenti:\n"
                f"{self.receipt.comment or 'Kommentariy mavjud emas'}\n"
                f"Ushbu {text}ni qayta jo'nating"
            )

        asyncio.run(send_message_to_user_with_photo(self.receipt.user_id, photo_url, text))