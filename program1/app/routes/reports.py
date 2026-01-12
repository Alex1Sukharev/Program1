from datetime import datetime, timedelta
from flask import Blueprint, render_template, request, jsonify
from flask_login import login_required, current_user

from ..models import ServiceTicket, ServiceWork, User, Role
from ..services.kpi import kpi_summary, per_engineer_kpi, ticket_sla_flags
from ..services.forecast import rop_recommendations, current_stock, daily_usage_series, exp_smoothing_forecast
from ..services.trends import tickets_time_series, priority_distribution
from ..services.situational_analysis import (
    prioritize_purchases, get_item_cost, get_item_on_order
)
from ..models import Item, PurchaseOrderItem, Warehouse
from sqlalchemy import func
from ..services.security import roles_required
from ..services.auto_assign import recommend_engineer_id
from .. import db

bp = Blueprint("reports", __name__)

def _parse_dates():
    # default 30 days
    to_s = request.args.get("to")
    fr_s = request.args.get("from")
    date_to = datetime.utcnow() if not to_s else datetime.fromisoformat(to_s)
    date_from = (date_to - timedelta(days=30)) if not fr_s else datetime.fromisoformat(fr_s)
    return date_from, date_to

@bp.get("/kpi")
@login_required
@roles_required("Admin","Manager")
def kpi_report():
    date_from, date_to = _parse_dates()
    summary = kpi_summary(date_from, date_to)
    engineers = per_engineer_kpi(date_from, date_to)
    # В шаблоне используется переменная rows.
    return render_template(
        "reports/kpi.html",
        summary=summary,
        rows=engineers,
        date_from=date_from,
        date_to=date_to,
    )

@bp.get("/sla")
@login_required
@roles_required("Admin","Manager")
def sla_report():
    date_from, date_to = _parse_dates()
    tickets = ServiceTicket.query.filter(ServiceTicket.created_at >= date_from, ServiceTicket.created_at <= date_to).order_by(ServiceTicket.created_at.desc()).all()
    rows = []
    for t in tickets:
        f = ticket_sla_flags(t)
        rows.append({"t": t, "f": f})
    return render_template("reports/sla.html", rows=rows, date_from=date_from, date_to=date_to)

@bp.get("/forecast")
@login_required
@roles_required("Admin","Manager")
def forecast_report():
    recs = rop_recommendations(horizon_days=14)
    return render_template("reports/forecast.html", recs=recs)

@bp.get("/workload")
@login_required
@roles_required("Admin","Manager")
def workload_report():
    """Управленческий отчет по загрузке инженеров + рекомендация назначения."""
    eng_role = Role.query.filter_by(name="Engineer").first()
    engineers = User.query.filter_by(role_id=eng_role.id).order_by(User.full_name.asc()).all() if eng_role else []

    active = ServiceTicket.query.filter(ServiceTicket.status.in_(["NEW","IN_PROGRESS"])).all()
    by_eng = {e.id: {"engineer": e, "active": 0, "high": 0, "urgent": 0} for e in engineers}
    unassigned = 0
    for t in active:
        if t.assigned_to and t.assigned_to in by_eng:
            by_eng[t.assigned_to]["active"] += 1
            if t.priority == "HIGH":
                by_eng[t.assigned_to]["high"] += 1
            if t.priority == "URGENT":
                by_eng[t.assigned_to]["urgent"] += 1
        else:
            unassigned += 1

    recommend_id = recommend_engineer_id()
    recommend = User.query.get(recommend_id) if recommend_id else None
    rows = list(by_eng.values())
    rows.sort(key=lambda r: (-r["urgent"], -r["high"], -r["active"], r["engineer"].full_name))
    return render_template("reports/workload.html", rows=rows, unassigned=unassigned, recommend=recommend)

@bp.get("/workload/<int:engineer_id>")
@login_required
@roles_required("Admin","Manager")
def workload_engineer_detail(engineer_id: int):
    """Детальный просмотр работ конкретного инженера."""
    engineer = User.query.get_or_404(engineer_id)
    
    # Получаем все работы инженера
    works = ServiceWork.query.filter_by(engineer_id=engineer_id).order_by(ServiceWork.start_at.desc()).all()
    
    # Подготавливаем данные для отображения
    work_rows = []
    total_minutes = 0
    work_types_count = {"REPAIR": 0, "MAINTENANCE": 0, "DIAG": 0}
    
    for work in works:
        work_minutes = work.labor_minutes or 0
        total_minutes += work_minutes
        
        # Тип работы
        work_type_ru = {
            "REPAIR": "Ремонт",
            "MAINTENANCE": "Обслуживание",
            "DIAG": "Диагностика"
        }.get(work.work_type, work.work_type)
        
        if work.work_type in work_types_count:
            work_types_count[work.work_type] += 1
        
        # Форматируем время
        duration_str = f"{work_minutes // 60}ч {work_minutes % 60}мин" if work_minutes >= 60 else f"{work_minutes} мин"
        
        work_rows.append({
            "id": work.id,
            "ticket_id": work.ticket_id,
            "ticket_title": work.ticket.title if work.ticket else "—",
            "ticket_priority": work.ticket.priority if work.ticket else "—",
            "ticket_status": work.ticket.status if work.ticket else "—",
            "work_type": work_type_ru,
            "work_type_en": work.work_type,
            "labor_minutes": work_minutes,
            "duration_str": duration_str,
            "start_at": work.start_at,
            "end_at": work.end_at,
            "result": work.result or "—",
        })
    
    total_hours = total_minutes // 60
    total_mins = total_minutes % 60
    total_duration_str = f"{total_hours}ч {total_mins}мин" if total_hours > 0 else f"{total_mins} мин"
    
    return render_template(
        "reports/workload_detail.html",
        engineer=engineer,
        work_rows=work_rows,
        total_minutes=total_minutes,
        total_duration_str=total_duration_str,
        work_types_count=work_types_count,
        total_works=len(works)
    )

@bp.get("/trends")
@login_required
@roles_required("Admin","Manager")
def trends_report():
    series = tickets_time_series(days=14)
    dist = priority_distribution(days=30)
    return render_template("reports/trends.html", series=series, dist=dist)

@bp.get("/trends/data")
@login_required
@roles_required("Admin","Manager")
def trends_data():
    days = int(request.args.get("days", "14"))
    return jsonify(tickets_time_series(days=days))

def _parse_vec(s: str):
    parts = [p.strip() for p in s.replace(";", " ").replace(",", " ").split()]
    return [float(p) for p in parts if p != ""]

def _parse_mat(s: str):
    # rows separated by ;
    rows = []
    for r in s.strip().split(";"):
        r = r.strip()
        if not r:
            continue
        rows.append(_parse_vec(r))
    return rows

@bp.route("/optimize/simplex", methods=["GET","POST"])
@login_required
@roles_required("Admin","Manager")
def simplex_page():
    """
    Оптимизация закупок (метод ситуационного анализа - приоритизация).
    Использует приоритизацию закупок при ограниченном бюджете (без ЛП).
    """
    from flask import request

    # значения по умолчанию
    budget = 250000.0

    # читаем из формы
    if request.method == "POST":
        try:
            budget = float((request.form.get("budget") or "0").replace(",", "."))
        except ValueError:
            budget = 250000.0

    items_all = Item.query.order_by(Item.name).all()
    wh = Warehouse.query.first()

    # если склада нет — отрисуем страницу с подсказкой
    if not items_all:
        return render_template(
            "reports/simplex.html",
            rows=[],
            budget=budget,
            capacity=0,
            result_rows=[],
            error="",
        )

    # Получаем рекомендации ROP для расчета
    rop_recs = {r["item_id"]: r for r in rop_recommendations(horizon_days=14)}

    # helper: получить реальные остатки
    def get_stock(item: "Item") -> float:
        return float(current_stock(item.id, wh.id if wh else None))

    # helper: получить цену из PurchaseOrderItem
    def unit_price(item: "Item") -> float:
        cost = get_item_cost(item.id)
        return cost

    # helper: рассчитать критичность (crit_i) - нормализованная от 0 до 1
    def calculate_crit(item: "Item", stock: float, d_bar: float) -> float:
        """Критичность: 1.0 = критично, 0.0 = норма"""
        min_stock = float(item.min_stock or 0)
        if d_bar <= 0:
            d_bar = 0.1  # избегаем деления на ноль
        
        # Покрытие в днях
        coverage_days = stock / d_bar if d_bar > 0 else 999
        
        if coverage_days < 5:  # критично
            return 1.0
        elif coverage_days < 10:  # риск
            return 0.7
        elif min_stock > 0 and stock < min_stock:
            return 0.5
        else:
            return 0.2

    # helper: базовая рекомендация количества (Q_i_base)
    def calculate_q_base(item: "Item", stock: float, d_bar: float, horizon_days: int = 14) -> float:
        """Рекомендуемый заказ по горизонту H"""
        target = d_bar * horizon_days
        q_base = max(0, target - stock)
        return q_base

    # Предзаполнение "выбора":
    def default_use(item: "Item", stock: float) -> bool:
        min_stock = float(item.min_stock or 0)
        if min_stock > 0:
            return stock < min_stock
        return stock <= 0

    # строки UI (всегда показываем, даже на GET)
    ui_rows = []
    selected_ids = set()

    if request.method == "POST":
        for it in items_all:
            if request.form.get(f"use_{it.id}"):
                selected_ids.add(it.id)

    for it in items_all:
        stock = get_stock(it)
        use_flag = default_use(it, stock) if request.method == "GET" else (it.id in selected_ids)
        
        # Получаем прогноз из ROP рекомендаций
        d_bar = 0.0
        if it.id in rop_recs:
            d_bar = float(rop_recs[it.id].get("daily_forecast", 0))
        
        cost_i = unit_price(it)
        crit_i = calculate_crit(it, stock, d_bar)
        q_base = calculate_q_base(it, stock, d_bar)
        L_i = float(it.lead_time_days or 7)
        
        ui_rows.append(
            {
                "id": it.id,
                "name": it.name,
                "stock": stock,
                "price": cost_i,
                "crit_i": crit_i,
                "d_bar": d_bar,
                "L_i": L_i,
                "q_base": q_base,
                "use": use_flag,
                "recommended": 0.0,
            }
        )

    error = ""
    result_rows = []

    if request.method == "POST":
        chosen = [r for r in ui_rows if r["use"]]
        if not chosen:
            error = "Выберите хотя бы одну позицию для оптимизации."
        else:
            try:
                # Подготавливаем данные для приоритизации
                items_for_prioritization = []
                for r in chosen:
                    items_for_prioritization.append({
                        "id": r["id"],
                        "name": r["name"],
                        "cost_i": r["price"],
                        "Q_i_base": r["q_base"],
                        "L_i": r["L_i"],
                        "d_bar_i": r["d_bar"],
                        "crit_i": r["crit_i"],
                    })
                
                # Приоритизация закупок
                prioritized = prioritize_purchases(items_for_prioritization, budget)
                
                # Формируем результат
                total_cost = 0.0
                for item in prioritized:
                    qty = item["recommended_qty"]
                    cost = item.get("cost", qty * item["cost_i"])
                    total_cost += cost
                    
                    # Обновляем ui_rows
                    for r in ui_rows:
                        if r["id"] == item["id"]:
                            r["recommended"] = float(qty)
                    
                    result_rows.append({
                        "name": item["name"],
                        "qty": round(qty, 2),
                        "price": item["cost_i"],
                        "cost": round(cost, 2),
                        "priority_score": round(item.get("priority_score", 0), 3),
                    })
                
                result_rows.sort(key=lambda rr: -rr["priority_score"])
                result_rows.append({
                    "_totals": True,
                    "total_cost": round(total_cost, 2),
                })
                
            except Exception as e:
                error = f"Ошибка расчёта: {e}"

    return render_template(
        "reports/simplex.html",
        rows=ui_rows,
        budget=budget,
        capacity=0,  # capacity больше не используется
        result_rows=result_rows,
        error=error,
    )
