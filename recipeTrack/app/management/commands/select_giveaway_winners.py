from django.core.management.base import BaseCommand
from django.utils import timezone

from app.models import Giveaway

from app.usecases.set_giveaway_winners_usecase import SetGiveawayWinnersUseCase


class Command(BaseCommand):
    help = "Определяет победителей розыгрыша, срок действия которых завершён"

    def handle(self, *args, **options):
        today = timezone.now().date()

        giveaways = Giveaway.objects.filter(
            date_to__lt=today,
            winner_data__isnull=True
        )

        if not giveaways.exists():
            self.stdout.write(self.style.WARNING("Нет завершённых розыгрышей без проставленых победителей."))
            return

        for giveaway in giveaways:
            self.stdout.write(f"Обработка розыгрыша: {giveaway.title}")

            result = SetGiveawayWinnersUseCase(giveaway).run()

            if result["status"] == "success":
                self.stdout.write(self.style.SUCCESS(f"✅ Победители выбраны: {result['winners']}"))
            elif result["status"] == "skipped":
                self.stdout.write(self.style.WARNING(f"⚠️ Пропущено: {result['reason']}"))