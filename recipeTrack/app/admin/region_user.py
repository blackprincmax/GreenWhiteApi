from django.contrib import admin
from app.models.region_user import RegionUser

@admin.register(RegionUser)
class RegionUserAdmin(admin.ModelAdmin):
    list_display = ("web_user", "region")
    search_fields = ("web_user__name", "web_user__username", "region__name_ru", "region__name_uz")
    list_filter = ("region",)
    autocomplete_fields = ["web_user", "region"]
    
