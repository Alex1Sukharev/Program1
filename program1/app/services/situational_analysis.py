"""
Модуль ситуационного анализа (DSS/ИСПУР)
Реализует правила R1-R6 и приоритизацию закупок
"""
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
from sqlalchemy import func, and_, or_

from ..models import (
    ServiceTicket, ServiceWork, Contract, Item, InventoryMovement,
    PurchaseOrder, PurchaseOrderItem, User, Role, Warehouse
)
from .. import db
from .kpi import ticket_sla_flags, _minutes
from .forecast import current_stock, exp_smoothing_forecast, daily_usage_series
from flask import current_app

# Пороговые значения по умолчанию
THRESHOLDS = {
    "sla_remaining_normal": 8,  # часов
    "sla_remaining_risk": 4,    # часов
    "engineer_load_normal": 70,  # процентов
    "engineer_load_risk": 90,    # процентов
    "team_load_normal": 70,
    "team_load_risk": 90,
    "coverage_normal": 10,  # дней
    "coverage_risk": 5,     # дней
    "repeat_rate_normal": 5,   # процентов
    "repeat_rate_risk": 10,    # процентов
    "margin_decrease_critical": 0.10,  # 10% от плана
}

# Веса приоритетов для расчета нагрузки
PRIORITY_WEIGHTS = {
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
    "URGENT": 4,
}

# Настройки по умолчанию
CAPACITY_UNITS_ENGINEER = 10  # условная ёмкость инженера
LOAD_WINDOW_DAYS = 3  # окно для расчета перегрузки команды
REPEAT_WINDOW_DAYS = 7  # окно для расчета повторных обращений
FORECAST_HORIZON_DAYS = 14  # горизонт прогноза для дефицита

# Margin plan (из конфига, по умолчанию 30%)
MARGIN_PLAN_PCT = 30.0  # можно вынести в config.py


@dataclass
class SituationResult:
    """Результат срабатывания правила"""
    rule_id: str
    object_id: int  # ticket_id или item_id
    object_type: str  # "ticket" или "item"
    situation_class: str
    severity: str  # "Риск" или "Критично"
    recommendations: List[str]
    explanation: str  # показатель, значение, порог


def get_item_cost(item_id: int) -> float:
    """Получить стоимость позиции: последняя цена из PurchaseOrderItem"""
    last_poi = PurchaseOrderItem.query.filter_by(item_id=item_id)\
        .join(PurchaseOrder)\
        .order_by(PurchaseOrder.order_date.desc())\
        .first()
    if last_poi and last_poi.price:
        return float(last_poi.price)
    # Fallback: средняя цена
    avg_price = db.session.query(func.avg(PurchaseOrderItem.price))\
        .filter_by(item_id=item_id)\
        .scalar()
    if avg_price:
        return float(avg_price)
    return 1000.0  # fallback значение


def get_item_on_order(item_id: int) -> float:
    """Получить количество в заказе (OnOrder_i)"""
    # Сумма по PurchaseOrderItem, где PO.status не RECEIVED и не CANCELLED
    active_statuses = ["DRAFT", "SENT"]
    qty_on_order = db.session.query(func.sum(PurchaseOrderItem.qty))\
        .join(PurchaseOrder)\
        .filter(
            PurchaseOrderItem.item_id == item_id,
            PurchaseOrder.status.in_(active_statuses)
        )\
        .scalar()
    return float(qty_on_order or 0)


def calculate_engineer_load(engineer_id: int, window_days: int = 14) -> float:
    """Рассчитать загрузку инженера в единицах нагрузки"""
    cutoff = datetime.utcnow() - timedelta(days=window_days)
    
    tickets = ServiceTicket.query.filter(
        ServiceTicket.assigned_to == engineer_id,
        ServiceTicket.status != "DONE",
        ServiceTicket.status != "CANCELED",
        ServiceTicket.created_at >= cutoff
    ).all()
    
    load_units = 0.0
    for ticket in tickets:
        weight = PRIORITY_WEIGHTS.get(ticket.priority, 2)
        load_units += weight
    
    return load_units


def calculate_engineer_load_pct(engineer_id: int, capacity: float = CAPACITY_UNITS_ENGINEER, window_days: int = 14) -> float:
    """Рассчитать загрузку инженера в процентах"""
    load_units = calculate_engineer_load(engineer_id, window_days)
    load_pct = min(100.0, (load_units / capacity) * 100.0)
    return load_pct


def calculate_team_load_pct(capacity: float = CAPACITY_UNITS_ENGINEER, window_days: int = 14) -> float:
    """Рассчитать загрузку команды в процентах"""
    eng_role = Role.query.filter_by(name="Engineer").first()
    if not eng_role:
        return 0.0
    
    engineers = User.query.filter_by(role_id=eng_role.id).all()
    if not engineers:
        return 0.0
    
    total_load_units = 0.0
    for engineer in engineers:
        total_load_units += calculate_engineer_load(engineer.id, window_days)
    
    team_capacity = capacity * len(engineers)
    team_load_pct = min(100.0, (total_load_units / team_capacity) * 100.0) if team_capacity > 0 else 0.0
    return team_load_pct


def calculate_repeat_rate_pct(window_days: int = REPEAT_WINDOW_DAYS) -> float:
    """Рассчитать процент повторных обращений"""
    cutoff = datetime.utcnow() - timedelta(days=window_days)
    
    # Все заявки за период
    all_tickets = ServiceTicket.query.filter(
        ServiceTicket.created_at >= cutoff
    ).all()
    
    if not all_tickets:
        return 0.0
    
    # Группируем по оборудованию или клиенту
    # Повторное обращение = несколько заявок по одному оборудованию или клиенту
    equipment_tickets = {}
    client_tickets = {}
    
    for ticket in all_tickets:
        if ticket.equipment_id:
            if ticket.equipment_id not in equipment_tickets:
                equipment_tickets[ticket.equipment_id] = []
            equipment_tickets[ticket.equipment_id].append(ticket)
        
        if ticket.client_id:
            if ticket.client_id not in client_tickets:
                client_tickets[ticket.client_id] = []
            client_tickets[ticket.client_id].append(ticket)
    
    # Считаем повторные обращения (более 1 заявки на оборудование/клиента)
    repeat_count = 0
    for eq_id, tickets in equipment_tickets.items():
        if len(tickets) > 1:
            repeat_count += len(tickets) - 1  # дополнительных обращений
    
    # Также учитываем по клиентам (но не дублируем с оборудованием)
    for client_id, tickets in client_tickets.items():
        if len(tickets) > 1:
            # Проверяем, не посчитали ли уже по оборудованию
            equipment_ids = {t.equipment_id for t in tickets if t.equipment_id}
            if not equipment_ids:  # если нет оборудования, считаем по клиенту
                repeat_count += len(tickets) - 1
    
    repeat_rate_pct = (repeat_count / len(all_tickets)) * 100.0 if all_tickets else 0.0
    return repeat_rate_pct


def calculate_contract_margin(contract_id: int, date_from: datetime, date_to: datetime) -> Optional[float]:
    """Рассчитать текущую маржу по договору: Revenue - Direct_costs"""
    # Revenue: для прототипа используем упрощенную оценку
    # Можно использовать тариф из контракта или фиксированную оценку
    contract = Contract.query.get(contract_id)
    if not contract:
        return None
    
    # Direct costs: списание расходников + трудозатраты
    # Списание расходников по заявкам договора
    tickets = ServiceTicket.query.filter(
        ServiceTicket.contract_id == contract_id,
        ServiceTicket.created_at >= date_from,
        ServiceTicket.created_at <= date_to
    ).all()
    
    material_costs = 0.0
    for ticket in tickets:
        # Списания по заявке
        movements = InventoryMovement.query.filter_by(
            ticket_id=ticket.id,
            movement_type="OUT"
        ).all()
        for mov in movements:
            cost = get_item_cost(mov.item_id)
            material_costs += float(mov.qty) * cost
    
    # Трудозатраты (стоимость часа работы инженера, для прототипа используем константу)
    LABOR_COST_PER_MINUTE = 50.0  # можно вынести в конфиг
    labor_costs = 0.0
    for ticket in tickets:
        works = ServiceWork.query.filter_by(ticket_id=ticket.id).all()
        for work in works:
            labor_minutes = work.labor_minutes or 0
            labor_costs += labor_minutes * LABOR_COST_PER_MINUTE
    
    direct_costs = material_costs + labor_costs
    
    # Revenue: упрощенная оценка (можно улучшить)
    # Для прототипа: фиксированная базовая стоимость за заявку
    BASE_REVENUE_PER_TICKET = 5000.0  # можно вынести в конфиг или использовать тариф
    revenue = len(tickets) * BASE_REVENUE_PER_TICKET
    
    margin = revenue - direct_costs
    return margin


def get_ticket_sla_remaining_hours(ticket: ServiceTicket) -> Optional[float]:
    """Получить оставшееся время до дедлайна SLA в часах"""
    if not ticket.contract_id:
        return None
    
    contract = Contract.query.get(ticket.contract_id)
    if not contract or not contract.sla_restore_min:
        return None
    
    if ticket.status == "DONE" or ticket.status == "CANCELED":
        return None
    
    # Время восстановления отсчитывается от начала работы (или создания, если не начата)
    start_time = ticket.started_at or ticket.created_at
    if not start_time:
        return None
    
    sla_minutes = contract.sla_restore_min
    deadline = start_time + timedelta(minutes=sla_minutes)
    now = datetime.utcnow()
    
    if deadline <= now:
        return 0.0
    
    remaining = (deadline - now).total_seconds() / 3600.0
    return remaining


def analyze_situations() -> List[SituationResult]:
    """Основная функция анализа ситуаций - применяет правила R1-R6"""
    results = []
    now = datetime.utcnow()
    date_from = now - timedelta(days=30)  # период для расчета маржи
    date_to = now
    
    # R1, R2: Анализ SLA по заявкам
    open_tickets = ServiceTicket.query.filter(
        ServiceTicket.status != "DONE",
        ServiceTicket.status != "CANCELED"
    ).all()
    
    team_load_pct = calculate_team_load_pct()
    
    for ticket in open_tickets:
        sla_remaining = get_ticket_sla_remaining_hours(ticket)
        if sla_remaining is None:
            continue
        
        # R1: SLA риск
        if sla_remaining < THRESHOLDS["sla_remaining_normal"] and sla_remaining >= THRESHOLDS["sla_remaining_risk"]:
            engineer_load = 0.0
            if ticket.assigned_to:
                engineer_load = calculate_engineer_load_pct(ticket.assigned_to)
            
            results.append(SituationResult(
                rule_id="R1",
                object_id=ticket.id,
                object_type="ticket",
                situation_class="Риск нарушения SLA",
                severity="Риск",
                recommendations=[
                    "Проверить приоритет заявки",
                    "Перераспределить нагрузку между инженерами",
                    "Ускорить обработку заявки"
                ],
                explanation=f"Остаток до SLA: {sla_remaining:.1f} ч (порог: {THRESHOLDS['sla_remaining_normal']} ч)"
            ))
        
        # R2: SLA критично
        if sla_remaining < THRESHOLDS["sla_remaining_risk"]:
            engineer_load = 0.0
            priority_high = ticket.priority in ("HIGH", "URGENT")
            if ticket.assigned_to:
                engineer_load = calculate_engineer_load_pct(ticket.assigned_to)
            
            if priority_high and engineer_load > THRESHOLDS["engineer_load_risk"]:
                results.append(SituationResult(
                    rule_id="R2",
                    object_id=ticket.id,
                    object_type="ticket",
                    situation_class="Риск нарушения SLA",
                    severity="Критично",
                    recommendations=[
                        "Немедленно увеличить приоритет",
                        "Перераспределить заявку на другого инженера",
                        "Привлечь дополнительные ресурсы"
                    ],
                    explanation=f"Остаток до SLA: {sla_remaining:.1f} ч, загрузка инженера: {engineer_load:.1f}%, приоритет: {ticket.priority}"
                ))
    
    # R3: Перегрузка команды
    if team_load_pct > THRESHOLDS["team_load_risk"]:
        # Проверяем, удерживается ли перегрузка >= 3 дней
        # Упрощенная проверка: текущая загрузка превышает порог
        results.append(SituationResult(
            rule_id="R3",
            object_id=0,  # команда
            object_type="team",
            situation_class="Перегрузка инженеров",
            severity="Риск",
            recommendations=[
                "Перераспределить заявки между инженерами",
                "Привлечь дополнительных инженеров",
                "Отложить низкоприоритетные задачи"
            ],
            explanation=f"Загрузка команды: {team_load_pct:.1f}% (порог: {THRESHOLDS['team_load_risk']}%)"
        ))
    
    # R4: Дефицит расходников
    items = Item.query.all()
    for item in items:
        stock = float(current_stock(item.id))
        on_order = get_item_on_order(item.id)
        
        # Прогноз потребности
        series = daily_usage_series(item.id, days=60)
        forecast = exp_smoothing_forecast(series, alpha=0.3, horizon_days=FORECAST_HORIZON_DAYS)
        daily_forecast = float(forecast[0]) if forecast else 0.0
        forecast_need = daily_forecast * FORECAST_HORIZON_DAYS
        
        if forecast_need > (stock + on_order):
            results.append(SituationResult(
                rule_id="R4",
                object_id=item.id,
                object_type="item",
                situation_class="Дефицит расходников",
                severity="Критично",
                recommendations=[
                    f"Создать заказ на {item.name}",
                    f"Рекомендуемое количество: {max(0, forecast_need - stock - on_order):.0f}"
                ],
                explanation=f"Прогноз потребности: {forecast_need:.1f}, остаток: {stock:.1f}, в заказе: {on_order:.1f}"
            ))
    
    # R5: Повторные обращения
    repeat_rate = calculate_repeat_rate_pct()
    if repeat_rate > THRESHOLDS["repeat_rate_risk"]:
        results.append(SituationResult(
            rule_id="R5",
            object_id=0,
            object_type="system",
            situation_class="Рост повторных обращений",
            severity="Критично" if repeat_rate > THRESHOLDS["repeat_rate_risk"] else "Риск",
            recommendations=[
                "Проанализировать причины повторных обращений",
                "Улучшить качество первоначального ремонта",
                "Провести профилактическое обслуживание оборудования"
            ],
            explanation=f"Процент повторных обращений: {repeat_rate:.1f}% (норма: {THRESHOLDS['repeat_rate_normal']}%, критично: {THRESHOLDS['repeat_rate_risk']}%)"
        ))
    elif repeat_rate >= THRESHOLDS["repeat_rate_normal"]:
        results.append(SituationResult(
            rule_id="R5",
            object_id=0,
            object_type="system",
            situation_class="Рост повторных обращений",
            severity="Риск",
            recommendations=[
                "Мониторить повторные обращения",
                "Улучшить качество обслуживания"
            ],
            explanation=f"Процент повторных обращений: {repeat_rate:.1f}% (норма: {THRESHOLDS['repeat_rate_normal']}%)"
        ))
    
    # R6: Маржинальность по договорам
    contracts = Contract.query.filter_by(status="ACTIVE").all()
    margin_plan_value = MARGIN_PLAN_PCT / 100.0  # конвертируем проценты
    
    for contract in contracts:
        margin_current = calculate_contract_margin(contract.id, date_from, date_to)
        if margin_current is None:
            continue
        
        # Для сравнения нужен Revenue, но у нас упрощенная модель
        # Используем упрощенную проверку: если margin отрицательный или очень низкий
        revenue = len(ServiceTicket.query.filter(
            ServiceTicket.contract_id == contract.id,
            ServiceTicket.created_at >= date_from,
            ServiceTicket.created_at <= date_to
        ).all()) * 5000.0  # BASE_REVENUE_PER_TICKET
        
        if revenue > 0:
            margin_pct = (margin_current / revenue) * 100.0
            margin_plan_pct_val = MARGIN_PLAN_PCT
            
            if margin_pct < (margin_plan_pct_val * 0.9):  # ниже плана на >10%
                results.append(SituationResult(
                    rule_id="R6",
                    object_id=contract.id,
                    object_type="contract",
                    situation_class="Снижение маржинальности",
                    severity="Критично",
                    recommendations=[
                        "Оптимизировать расход материалов",
                        "Снизить трудозатраты",
                        "Пересмотреть условия договора"
                    ],
                    explanation=f"Маржа: {margin_pct:.1f}%, план: {margin_plan_pct_val:.1f}%"
                ))
            elif margin_pct < margin_plan_pct_val:
                results.append(SituationResult(
                    rule_id="R6",
                    object_id=contract.id,
                    object_type="contract",
                    situation_class="Снижение маржинальности",
                    severity="Риск",
                    recommendations=[
                        "Мониторить расходы по договору",
                        "Контролировать использование материалов"
                    ],
                    explanation=f"Маржа: {margin_pct:.1f}%, план: {margin_plan_pct_val:.1f}%"
                ))
    
    return results


def prioritize_purchases(
    items: List[Dict],
    budget_total: float,
    horizon_days: int = FORECAST_HORIZON_DAYS
) -> List[Dict]:
    """
    Приоритизация закупок при ограниченном бюджете (раздел 6 требований)
    
    Вход:
    - items: список словарей с полями: id, cost_i, Q_i_base, L_i, d_bar_i, crit_i
    
    Алгоритм:
    1. Нормирование: lt_i = min(1, L_i/14), use_i = min(1, d_bar_i/d_max)
    2. Скор: priority_score_i = 0.5·crit_i + 0.3·lt_i + 0.2·use_i
    3. Сортировка по priority_score_i убыв.
    4. Закупка по порядку: qty_i = min(Q_i_base, floor(remaining_budget/cost_i))
    """
    if not items:
        return []
    
    # Находим максимальный d_bar для нормирования
    d_max = max((item.get("d_bar_i", 0) for item in items), default=1.0)
    if d_max == 0:
        d_max = 1.0
    
    # Вычисляем скоры для всех позиций
    scored_items = []
    for item in items:
        L_i = item.get("L_i", 7)
        d_bar_i = item.get("d_bar_i", 0)
        crit_i = item.get("crit_i", 0.5)
        
        # Нормирование
        lt_i = min(1.0, L_i / 14.0)
        use_i = min(1.0, d_bar_i / d_max) if d_max > 0 else 0.0
        
        # Скор
        priority_score = 0.5 * crit_i + 0.3 * lt_i + 0.2 * use_i
        
        scored_items.append({
            **item,
            "priority_score": priority_score,
            "lt_i": lt_i,
            "use_i": use_i,
        })
    
    # Сортировка по priority_score убыв.
    scored_items.sort(key=lambda x: x["priority_score"], reverse=True)
    
    # Распределение бюджета
    remaining_budget = budget_total
    result = []
    
    for item in scored_items:
        cost_i = item.get("cost_i", 0)
        Q_i_base = item.get("Q_i_base", 0)
        
        if cost_i <= 0:
            item["recommended_qty"] = 0
            result.append(item)
            continue
        
        # Количество к заказу
        max_by_budget = remaining_budget / cost_i
        qty_i = min(Q_i_base, max_by_budget)
        qty_i = max(0, int(qty_i))  # floor и не отрицательное
        
        cost = qty_i * cost_i
        remaining_budget -= cost
        
        item["recommended_qty"] = qty_i
        item["cost"] = cost
        result.append(item)
    
    return result
