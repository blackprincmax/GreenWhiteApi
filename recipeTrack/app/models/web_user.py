from django.db import models
from django.contrib.auth.hashers import make_password, check_password

class WebUser(models.Model):
    name = models.CharField(max_length=255, verbose_name="Имя")
    username = models.CharField(max_length=150, unique=True, verbose_name="Логин")
    password = models.CharField(max_length=128, verbose_name="Пароль")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Дата создания")
    last_login = models.DateTimeField(null=True, blank=True, verbose_name="Дата последнего логина")

    def set_password(self, raw_password):
        self.password = make_password(raw_password)

    def check_password(self, raw_password):
        return check_password(raw_password, self.password)

    class Meta:
        verbose_name = "Web-пользователь"
        verbose_name_plural = "Web-пользователи"

    def __str__(self):
        return self.name
