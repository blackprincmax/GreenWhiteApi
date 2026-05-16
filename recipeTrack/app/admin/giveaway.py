from django import forms
from django.urls import path
from django.shortcuts import redirect
from django.contrib import admin, messages
from django.utils.html import format_html
from django.urls import reverse
from django.utils.http import urlencode

from ..enums import ReceiptStatus, WinnerCriteria
from ..models import Giveaway
from ..usecases.notify_giveaway_non_winner_participants import NotifyNonWinnersUseCase
from ..usecases.notify_giveaway_winner_participants import NotifyGiveawayWinnerParticipantsUseCase
from ..usecases.set_giveaway_winners_usecase import SetGiveawayWinnersUseCase


class GiveawayAdminForm(forms.ModelForm):
    class Meta:
        model = Giveaway
        fields = '__all__'

    REQUIRED_FIELDS = [
        'title',
        'prize_amount',
        'date_from',
        'date_to',
        'winner_count',
        'winner_criteria',
        'user_type',
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name in self.REQUIRED_FIELDS:
            if field_name in self.fields:
                self.fields[field_name].required = True

@admin.register(Giveaway)
class GiveawayAdmin(admin.ModelAdmin):
    form = GiveawayAdminForm
    list_display = ("title", "prize_amount", "winner_criteria", "user_type", "winner_count",
                    "date_from", "date_to", "display_winners", "send_notifications_button", "view_receipts_link", "created_at")
    list_filter = ("winner_criteria", "user_type", "date_from", "date_to")
    search_fields = ("title",)
    readonly_fields = ('display_winners', 'send_notifications_button')
    ordering = ("-created_at",)
    actions = None

    def display_winners(self, obj):
        if not obj.winner_data:
            return "-"
        rows = []
        for i, winner in enumerate(obj.winner_data, start=1):
            rows.append(
                format_html(
                    "<strong>Победитель {}</strong>:<br>{}<br>{} шт, {} сум<br>",
                    i,
                    winner.get("full_name", "-"),
                    winner.get("total_receipts", 0),
                    winner.get("total_amount", 0),
                )
            )
        return format_html("".join(rows))

    display_winners.short_description = "Победители"

    def send_notifications_button(self, obj):
        if not obj.pk:
            return "-"

        if obj.winner_data:
            return format_html('<span style="color: green;">Завершён ✅</span>')

        url = reverse("admin:send_giveaway_notifications", args=[obj.pk])
        return format_html('<a class="button" href="{}">Завершить</a>', url)

    send_notifications_button.short_description = "Завершение"

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                '<int:giveaway_id>/send_notifications/',
                 self.admin_site.admin_view(self.send_notifications),
                 name='send_giveaway_notifications'
            ),
        ]
        return custom_urls + urls

    def send_notifications(self, request, giveaway_id):
        giveaway = self.get_object(request, giveaway_id)
        if not giveaway.winner_data:
            result = SetGiveawayWinnersUseCase(giveaway).run()
            if result["status"] != "success":
                self.message_user(request, f"Ошибка: {result['reason']}", level=messages.WARNING)
                return redirect(reverse("admin:app_giveaway_change", args=[giveaway_id]))

        NotifyGiveawayWinnerParticipantsUseCase(giveaway).run()
        NotifyNonWinnersUseCase(giveaway).run()

        self.message_user(request, "Розыгрыш завершён. Уведомления отправлены участникам розыгрыша.", level=messages.SUCCESS)
        # return redirect(reverse('admin:app_giveaway_change', args=[giveaway_id]))
        return redirect(reverse('admin:app_giveaway_changelist'))

    def view_receipts_link(self, obj):
        base_url = reverse("admin:app_receipt_changelist")

        # Фильтры
        filters = {
            "created_at__gte": obj.date_from.strftime("%Y-%m-%d"),
            "created_at__lte": obj.date_to.strftime("%Y-%m-%d"),
            "status": ReceiptStatus.APPROVED.value,
        }

        if obj.user_type:
            filters["user__user_type"] = obj.user_type

        # Сортировка
        if obj.winner_criteria == WinnerCriteria.BY_COUNT.value:
            filters["o"] = "-6"  # сортировка по убыванию quantity
        elif obj.winner_criteria == WinnerCriteria.BY_TOTAL_AMOUNT.value:
            filters["o"] = "-7"  # сортировка по убыванию amount

        query_string = urlencode(filters)
        url = f"{base_url}?{query_string}"

        return format_html('<a class="button" href="{}" target="_blank">Смотреть</a>', url)

    view_receipts_link.short_description = "Рецепты / чеки"