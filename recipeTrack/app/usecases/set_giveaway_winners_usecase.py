from django.db.models import Sum
from django.utils import timezone
from app.models import Receipt
from app.enums import WinnerCriteria, GiveawayUserType, ReceiptStatus, ReceiptType


class SetGiveawayWinnersUseCase:
    def __init__(self, giveaway):
        self.giveaway = giveaway

    def run(self):
        if self.giveaway.winner_data:
            return {
                "status": "skipped",
                "reason": "Победители уже выбраны",
                "giveaway": self.giveaway
            }

        today = timezone.now().date()
        if self.giveaway.date_to > today:
            date_to = today
        else:
            date_to = self.giveaway.date_to

        receipts = Receipt.objects.filter(
            created_at__date__range=(self.giveaway.date_from, date_to),
            status=ReceiptStatus.APPROVED,
        )

        if self.giveaway.user_type == GiveawayUserType.DOCTOR:
            receipts = receipts.filter(type=ReceiptType.PRESCRIPTION)
        elif self.giveaway.user_type == GiveawayUserType.PHARMACIST:
            receipts = receipts.filter(type=ReceiptType.CHECK)

        if self.giveaway.winner_criteria == WinnerCriteria.BY_COUNT:
            receipts = receipts.filter(quantity__isnull=False)
            sort_key = 'total_receipts'
        elif self.giveaway.winner_criteria == WinnerCriteria.BY_TOTAL_AMOUNT:
            receipts = receipts.filter(amount__isnull=False)
            sort_key = 'total_amount'
        else:
            return {
                "status": "skipped",
                "reason": f"Неизвестный критерий выбора победителей: {self.giveaway.winner_criteria}",
                "giveaway": self.giveaway
            }

        aggregated = receipts.values('user_id', 'user__full_name').annotate(
            total_receipts=Sum('quantity'),
            total_amount=Sum('amount')
        )

        sorted_users = sorted(
            aggregated,
            key=lambda u: u.get(sort_key) or 0,
            reverse=True
        )

        winners = [{
            "user_id": entry["user_id"],
            "full_name": entry["user__full_name"],
            "total_receipts": entry["total_receipts"] or 0,
            "total_amount": float(entry["total_amount"] or 0)
        } for entry in sorted_users[:self.giveaway.winner_count]]

        self.giveaway.winner_data = winners
        self.giveaway.save(update_fields=['winner_data'])

        return {
            "status": "success",
            "winners": winners,
            "giveaway": self.giveaway
        }