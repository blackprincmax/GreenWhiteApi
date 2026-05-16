from django.contrib import admin
from django.urls.base import reverse
from django.utils.html import format_html
from django.utils.http import urlencode

from ..models import Manager, Organization, User


@admin.register(Manager)
class ManagerAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'active_organizations_count', 'users_count')
    search_fields = ('name',)
    readonly_fields = ('created_at', 'updated_at')
    actions = None
    ordering = ("-created_at",)

    def active_organizations_count(self, obj):
        count = Organization.objects.filter(manager=obj, is_active=True).count()
        url = (
                reverse("admin:app_organization_changelist")
                + f"?manager__id__exact={obj.id}&is_active__exact=1"
        )
        return format_html('<a href="{}">{}</a>', url, count)

    active_organizations_count.short_description = "Активные организации"

    # Количество пользователей через организации
    def users_count(self, obj):
        org_ids = Organization.objects.filter(manager=obj, is_active=True).values_list('id', flat=True)
        if not org_ids:
            return "0"
        count = User.objects.filter(organization__in=org_ids, is_active=True).count()

        url = (
                reverse("admin:app_user_changelist") + "?" +
                urlencode({"organization__id__in": ",".join(map(str, org_ids))})
        )
        return format_html('<a href="{}">{}</a>', url, count)

    users_count.short_description = "Активные пользователи"

