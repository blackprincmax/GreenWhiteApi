from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import redirect
from functools import wraps
from app.models import WebUser

def statistics_access_required(view_func):
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        # 1. Admin/Staff Check
        if request.user.is_authenticated and request.user.is_staff:
            request.is_regional_user = False
            return view_func(request, *args, **kwargs)
        
        # 2. WebUser Check
        web_user_id = request.session.get('web_user_id')
        if web_user_id:
            try:
                web_user = WebUser.objects.select_related('regionuser', 'regionuser__region').get(id=web_user_id)
                request.web_user = web_user
                request.is_regional_user = True
                return view_func(request, *args, **kwargs)
            except WebUser.DoesNotExist:
                pass
                
        return redirect('region_login')
    return _wrapped_view

from django.contrib.admin.views.decorators import staff_member_required
from django.template.response import TemplateResponse
from django.db.models import Count, Sum, Max, Q, F
from django.core.paginator import Paginator
from datetime import datetime
from django.utils import timezone
from app.models import Receipt, Region, Manager, User
from app.enums import ReceiptStatus
import openpyxl
from openpyxl.styles import Font, Alignment
from django.http import HttpResponse

def get_statistics_data(request):
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')
    region = request.GET.get('region')
    
    if getattr(request, 'is_regional_user', False):
        try:
            region = request.web_user.regionuser.region_id
        except Exception:
            region = None

    manager = request.GET.get('manager')
    receipt_count_filter = request.GET.get('receipt_count')
    search_query = request.GET.get('search_query')

    # Base users queryset
    users = User.objects.select_related("organization", "organization__region", "organization__manager").all()

    if region:
        users = users.filter(organization__region__id=region)

    if manager:
        users = users.filter(organization__manager__id=manager)

    if search_query:
        users = users.filter(full_name__icontains=search_query)

    # Filter for receipts in the selected date range
    receipt_filter = Q(receipt__status=ReceiptStatus.APPROVED.value)
    if start_date_str:
        start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
        receipt_filter &= Q(receipt__created_at__date__gte=start_date)

    if end_date_str:
        end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
        receipt_filter &= Q(receipt__created_at__date__lte=end_date)

    # Filter for approved receipts sent in the current cycle
    cycle_filter = Q(
        receipt__status=ReceiptStatus.APPROVED.value,
        receipt__created_at__gte=F('cycle_start_date')
    )

    user_stats = users.annotate(
        total_in_range=Count('receipt', filter=receipt_filter),
        sent_in_cycle=Count('receipt', filter=cycle_filter),
        last_activity=Max('receipt__created_at')
    ).filter(total_in_range__gt=0)
    
    # Apply receipt count filter
    if receipt_count_filter == 'gt5':
        user_stats = user_stats.filter(total_in_range__gt=5)
    elif receipt_count_filter == 'gt10':
        user_stats = user_stats.filter(total_in_range__gt=10)
    elif receipt_count_filter == 'gt100':
        user_stats = user_stats.filter(total_in_range__gt=100)
    elif receipt_count_filter == 'gt500':
        user_stats = user_stats.filter(total_in_range__gt=500)
    elif receipt_count_filter == 'lt10':
        user_stats = user_stats.filter(total_in_range__lt=10)

    processed_stats = []
    now = timezone.now()
    
    for user in user_stats:
        days_remaining = None
        recipe_limit = user.recipe_limit or 1000
        day_limit = user.day_limit or 120

        if user.cycle_start_date:
            days_passed = (now - user.cycle_start_date).days
            days_remaining = max(0, day_limit - days_passed)
        
        remaining_in_cycle = max(0, recipe_limit - user.sent_in_cycle) if user.cycle_start_date else None
        
        processed_stats.append({
            'user__id': user.id,
            'full_name': user.full_name,
            'phone': user.phone,
            'organization__name': user.organization.name if user.organization else '-',
            'organization__region__name_ru': user.organization.region.name_ru if user.organization and user.organization.region else '-',
            'sent_in_cycle': user.sent_in_cycle,
            'remaining_in_cycle': remaining_in_cycle,
            'days_remaining': days_remaining,
            'recipe_limit': recipe_limit,
            'day_limit': day_limit,
            'total_in_range': user.total_in_range,
            'last_activity': user.last_activity,
            'completed_goals_count': user.completed_goals_count,
            'last_goal_completion_date': user.last_goal_completion_date,
        })

    return {
        'processed_stats': processed_stats,
        'start_date_str': start_date_str,
        'end_date_str': end_date_str,
        'region_id': region,
        'manager_id': manager,
        'receipt_count_filter': receipt_count_filter,
        'search_query': search_query,
    }

@statistics_access_required
def statistics_view(request):
    data = get_statistics_data(request)
    processed_stats = data['processed_stats']
    page_number = request.GET.get('page')

    # Pagination
    paginator = Paginator(processed_stats, 50)
    page_obj = paginator.get_page(page_number)
    
    # Recalculate totals based on all filtered items (not just current page)
    total_receipts_count = sum(user['total_in_range'] for user in processed_stats)
    total_users_count = len(processed_stats)

    regions = Region.objects.all().order_by('name_ru')
    managers = Manager.objects.all().order_by('name')

    context = {
        "page_obj": page_obj,
        "receipt_count_filter": data['receipt_count_filter'],
        "start_date": data['start_date_str'] or '',
        "end_date": data['end_date_str'] or '',
        "region": data['region_id'] or '',
        "regions": regions,
        "manager": data['manager_id'] or '',
        "managers": managers,
        "search_query": data['search_query'] or '',
        "total_receipts_count": total_receipts_count,
        'total_users_count': total_users_count,
        "is_regional_user": getattr(request, 'is_regional_user', False),
        "title": "Статистика по врачам"
    }
    return TemplateResponse(request, "admin/statistics/custom_statistics.html", context)

@statistics_access_required
def export_statistics_to_excel(request):
    data = get_statistics_data(request)
    processed_stats = data['processed_stats']

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Статистика по врачам"

    # Define headers
    headers = [
        "№", "Город", "Имя доктора", "Название организации", "Номер телефона",
        "Цель (рецепты/дни)", "Отправлено (цикл)", "Осталось (рецептов)",
        "Осталось (дней)", "Итого", "Посл. активность",
        "Завершено целей", "Дата последнего завершения"
    ]

    # Style for headers
    header_font = Font(bold=True)
    header_alignment = Alignment(horizontal="center", vertical="center")

    for col_num, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_num)
        cell.value = header
        cell.font = header_font
        cell.alignment = header_alignment

    # Fill data
    for row_num, stat in enumerate(processed_stats, 2):
        ws.cell(row=row_num, column=1).value = row_num - 1
        ws.cell(row=row_num, column=2).value = stat['organization__region__name_ru']
        ws.cell(row=row_num, column=3).value = stat['full_name']
        ws.cell(row=row_num, column=4).value = stat['organization__name']
        ws.cell(row=row_num, column=5).value = stat['phone']
        ws.cell(row=row_num, column=6).value = f"{stat['recipe_limit']}/{stat['day_limit']}"
        ws.cell(row=row_num, column=7).value = stat['sent_in_cycle']
        ws.cell(row=row_num, column=8).value = stat['remaining_in_cycle'] if stat['remaining_in_cycle'] is not None else "-"
        ws.cell(row=row_num, column=9).value = stat['days_remaining'] if stat['days_remaining'] is not None else "-"
        ws.cell(row=row_num, column=10).value = stat['total_in_range']
        
        last_activity = stat['last_activity'].strftime("%Y-%m-%d %H:%M") if stat['last_activity'] else "-"
        ws.cell(row=row_num, column=11).value = last_activity
        
        ws.cell(row=row_num, column=12).value = stat['completed_goals_count']
        
        last_goal = stat['last_goal_completion_date'].strftime("%Y-%m-%d %H:%M") if stat['last_goal_completion_date'] else "-"
        ws.cell(row=row_num, column=13).value = last_goal

    # Set column widths
    for col in ws.columns:
        max_length = 0
        column = col[0].column_letter # Get the column name
        for cell in col:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = (max_length + 2)
        ws.column_dimensions[column].width = adjusted_width

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="statistics_{datetime.now().strftime("%Y-%m-%d_%H-%M")}.xlsx"'
    wb.save(response)

    return response

@statistics_access_required
def delete_user_view(request, user_id):
    from django.shortcuts import get_object_or_404, redirect
    from django.contrib import messages
    
    user = get_object_or_404(User, id=user_id)
    full_name = user.full_name
    user.delete()
    
    messages.success(request, f"Пользователь {full_name} успешно удален.")
    return redirect('user_statistics')
