from app.enums import WinnerCriteria
from app.services import send_message_to_user
import asyncio

from .set_giveaway_winners_usecase import SetGiveawayWinnersUseCase


class NotifyGiveawayWinnerParticipantsUseCase:
    def __init__(self, giveaway):
        self.giveaway = giveaway

    def run(self):
        if not self.giveaway.winner_data:
            result = SetGiveawayWinnersUseCase(self.giveaway).run()

        for winner in self.giveaway.winner_data:
            user_id = winner.get("user_id")
            full_name = winner.get("full_name", "Участник")
            total = winner.get(
                "total_receipts") if self.giveaway.winner_criteria == WinnerCriteria.BY_COUNT else winner.get(
                "total_amount")

            if user_id is None:
                continue

            message = (
                f"🎉 Поздравляем, {full_name}!\n"
                f"Вы стали победителем розыгрыша «{self.giveaway.title}»!\n"
                f"Ваш результат: {total}\n"
                f"В качестве приза вы получаете: {self.giveaway.prize_amount} сум\n"
                f"В ближайшее время ваш агент свяжется с вами для передачи приза 🎁"
            )

            asyncio.run(send_message_to_user(user_id, message))