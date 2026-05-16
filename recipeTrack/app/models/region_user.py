from django.db import models
from .region import Region
from .web_user import WebUser

class RegionUser(models.Model):
    web_user = models.OneToOneField(WebUser, on_delete=models.CASCADE, verbose_name="Web-пользователь")
    region = models.ForeignKey(Region, on_delete=models.CASCADE, verbose_name="Регион")

    class Meta:
        verbose_name = "Региональный администратор"
        verbose_name_plural = "Региональные администраторы"

    def __str__(self):
        return f"{self.web_user.name} - {self.region.name_ru}"
