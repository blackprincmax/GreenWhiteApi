from django.contrib import admin
from app.models.web_user import WebUser

@admin.register(WebUser)
class WebUserAdmin(admin.ModelAdmin):
    list_display = ("name", "username", "created_at", "last_login")
    search_fields = ("name", "username")
    list_filter = ("created_at",)
    
    def save_model(self, request, obj, form, change):
        if obj.password and not obj.password.startswith('pbkdf2_sha256$'):
            obj.set_password(obj.password)
        super().save_model(request, obj, form, change)
