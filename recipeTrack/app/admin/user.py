from django import forms
from django.contrib import admin
from ..models import User

from django.contrib.admin import SimpleListFilter

class ActiveOrganizationFilter(SimpleListFilter):
    title = 'Активная организация'
    parameter_name = 'active_organization'

    def lookups(self, request, model_admin):
        return [
            ('yes', 'Только с активными организациями'),
            ('no', 'Только с неактивными организациями'),
        ]

    def queryset(self, request, queryset):
        if self.value() == 'yes':
            return queryset.filter(organization__is_active=True)
        if self.value() == 'no':
            return queryset.filter(organization__is_active=False)
        return queryset

class UserAdminForm(forms.ModelForm):
    class Meta:
        model = User
        fields = '__all__'

    def clean_phone(self):
        phone = self.cleaned_data.get('phone')

        # Убираем +
        if phone and phone.startswith('+'):
            phone = phone[1:]

        # Проверка на уникальность (исключая текущий объект при редактировании)
        qs = User.objects.filter(phone=phone)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise forms.ValidationError("Пользователь с таким номером телефона уже существует.")

        return phone

@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    form = UserAdminForm
    list_display = ('id', 'full_name', 'telegram_id', 'phone', 'user_type', 'organization', 'get_manager', 'is_active', 'language')
    list_filter = ('user_type', 'is_active', 'language', 'organization__manager', ActiveOrganizationFilter)
    search_fields = ('full_name', 'phone', 'telegram_id')
    actions = None
    ordering = ("-created_at",)

    def get_manager(self, obj):
        return obj.organization.manager if obj.organization and obj.organization.manager else '-'

    get_manager.short_description = 'Менеджер'
    get_manager.admin_order_field = 'organization__manager'

    def get_changeform_initial_data(self, request):
        initial = super().get_changeform_initial_data(request)
        initial['language'] = 'ru'  # по умолчанию
        return initial

    def save_model(self, request, obj, form, change):
        if obj.phone and obj.phone.startswith('+'):
            obj.phone = obj.phone[1:]
        super().save_model(request, obj, form, change)
