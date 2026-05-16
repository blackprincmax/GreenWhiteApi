from django.contrib import admin
from ..models import Organization

@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'region', 'manager', 'type', 'is_active', 'created_at')
    list_filter = ('type', 'region', 'manager', 'is_active')
    search_fields = ('name', 'manager__name')
    actions = None
    ordering = ("-created_at",)
