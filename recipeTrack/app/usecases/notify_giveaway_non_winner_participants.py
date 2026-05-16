from app.enums import WinnerCriteria, GiveawayUserType, ReceiptStatus, ReceiptType
from app.models import Receipt
from app.services import send_message_to_user
import asyncio

from .set_giveaway_winners_usecase import SetGiveawayWinnersUseCase


class NotifyNonWinnersUseCase:
    def __init__(self, giveaway):
        self.giveaway = giveaway

    def run(self):
        if not self.giveaway.winner_data:
            result = SetGiveawayWinnersUseCase(self.giveaway).run()

        winner_ids = {winner["user_id"] for winner in self.giveaway.winner_data}

        # Фильтрация всех участников розыгрыша
        receipts = Receipt.objects.filter(
            created_at__date__range=(self.giveaway.date_from, self.giveaway.date_to),
            status = ReceiptStatus.APPROVED,
        )

        # Уточнение типа (рецепты или чеки)
        if self.giveaway.user_type == GiveawayUserType.DOCTOR:
            receipts = receipts.filter(type=ReceiptType.PRESCRIPTION)
        elif self.giveaway.user_type == GiveawayUserType.PHARMACIST:
            receipts = receipts.filter(type=ReceiptType.CHECK)

        # Уточнение критерия
        if self.giveaway.winner_criteria == WinnerCriteria.BY_COUNT:
            receipts = receipts.filter(quantity__isnull=False)
        elif self.giveaway.winner_criteria == WinnerCriteria.BY_TOTAL_AMOUNT:
            receipts = receipts.filter(amount__isnull=False)

        # Все user_id, кто участвовал
        all_participant_ids = receipts.values_list("user_id", flat=True).distinct()

        # Идентификаторы не победителей
        non_winner_ids = set(all_participant_ids) - winner_ids

        # Получаем максимальное значение победителя (для мотивации в тексте)
        top_winner = max(
            (winner.get("total_receipts") if self.giveaway.winner_criteria == WinnerCriteria.BY_COUNT else winner.get(
                "total_amount", 0))
            for winner in self.giveaway.winner_data
        )

        # Текстовые шаблоны
        if self.giveaway.user_type == GiveawayUserType.DOCTOR:
            if self.giveaway.winner_criteria == WinnerCriteria.BY_COUNT:
                winner_text = "количество рецептов"
            else:
                winner_text = "сумму рецептов"
        elif self.giveaway.user_type == GiveawayUserType.PHARMACIST:
            if self.giveaway.winner_criteria == WinnerCriteria.BY_COUNT:
                winner_text = "количество чеков"
            else:
                winner_text = "сумму чеков"
        else:
            winner_text = "результат"

        # Рассылка
        for user_id in non_winner_ids:
            message = (
                f"Спасибо за участие в розыгрыше «{self.giveaway.title}»!\n"
                f"К сожалению, в этот раз вы не стали победителем.\n"
                f"В этом месяце победитель набрал {top_winner} ({winner_text}).\n\n"
                f"Но не отчаивайтесь — шансы в следующем розыгрыше всё ещё ваши! 💪"
            )
            asyncio.run(send_message_to_user(user_id, message))