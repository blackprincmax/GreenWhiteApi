from django.shortcuts import render, redirect
from django.contrib import messages
from app.models import WebUser
from django.utils import timezone

def custom_login_view(request):
    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")
        try:
            web_user = WebUser.objects.get(username=username)
            if web_user.check_password(password):
                web_user.last_login = timezone.now()
                web_user.save(update_fields=['last_login'])
                
                request.session['web_user_id'] = web_user.id
                return redirect('user_statistics')
            else:
                messages.error(request, "Неверный логин или пароль")
        except WebUser.DoesNotExist:
            messages.error(request, "Неверный логин или пароль")
            
    return render(request, "admin/statistics/login.html")

def custom_logout_view(request):
    if 'web_user_id' in request.session:
        del request.session['web_user_id']
    return redirect('region_login')
