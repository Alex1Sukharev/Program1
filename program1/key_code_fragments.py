"""
КЛЮЧЕВЫЕ ФРАГМЕНТЫ КОДА МАГИСТЕРСКОЙ ДИССЕРТАЦИИ
Система поддержки заявок (DSS/ИСПУР) для малого и среднего бизнеса

Содержание:
1. Архитектура приложения и инициализация
2. Модели данных (ORM)
3. Управление заявками
4. Расчет SLA метрик
5. Расчет KPI (ключевых показателей эффективности)
6. Прогнозирование спроса и расчет точки заказа (ROP)
7. Оптимизация закупок (симплекс-метод)
8. Управление складом
9. Автоматическое назначение инженеров
10. Анализ трендов

================================================================================
1. АРХИТЕКТУРА ПРИЛОЖЕНИЯ И ИНИЦИАЛИЗАЦИЯ
================================================================================
"""

from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from dotenv import load_dotenv

# Глобальные объекты для работы с БД, авторизацией и защитой
db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()


def create_app():
    """
    Фабрика приложения Flask.
    Инициализирует все компоненты системы: БД, авторизацию, маршруты.
    """
    load_dotenv()
    app = Flask(__name__)
    app.config.from_object("config.Config")

    # Обработка SQLite: относительные пути сохраняются в instance/
    uri = app.config.get("SQLALCHEMY_DATABASE_URI") or ""
    if uri.startswith("sqlite:///") and not uri.startswith("sqlite:////"):
        rel = uri.replace("sqlite:///", "", 1)
        if rel and ("/" not in rel) and ("\\" not in rel):
            import os
            os.makedirs(app.instance_path, exist_ok=True)
            abs_path = os.path.join(app.instance_path, rel)
            app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + abs_path.replace("\\", "/")

    db.init_app(app)
    login_manager.init_app(app)
    if app.config.get("WTF_CSRF_ENABLED", True):
        csrf.init_app(app)

    login_manager.login_view = "auth.login"

    # Регистрация модулей (blueprints)
    from .routes.auth import bp as auth_bp
    from .routes.main import bp as main_bp
    from .routes.tickets import bp as tickets_bp
    from .routes.inventory import bp as inv_bp
    from .routes.reports import bp as reports_bp
    from .routes.admin import bp as admin_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(tickets_bp, url_prefix="/tickets")
    app.register_blueprint(inv_bp, url_prefix="/inventory")
    app.register_blueprint(reports_bp, url_prefix="/reports")
    app.register_blueprint(admin_bp)

    # Создание таблиц БД и заполнение начальными данными
    with app.app_context():
        from . import models
        db.create_all()
        from .services.seed import ensure_admin_seed
        ensure_admin_seed()

    return app


"""
================================================================================
2. МОДЕЛИ ДАННЫХ (ORM)
================================================================================
"""

from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import UserMixin


class Role(db.Model):
    """Роли пользователей: Admin, Manager, Engineer"""
    __tablename__ = "roles"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)


class User(UserMixin, db.Model):
    """Пользователи системы"""
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role_id = db.Column(db.Integer, db.ForeignKey("roles.id"), nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    role = db.relationship("Role")

    def set_password(self, password: str) -> None:
        """Хеширование пароля для безопасного хранения"""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Проверка пароля при входе"""
        return check_password_hash(self.password_hash, password)

    @property
    def role_name(self) -> str:
        return self.role.name if self.role else ""


class ServiceTicket(db.Model):
    """
    Заявки на обслуживание - центральная сущность системы.
    Отслеживает жизненный цикл заявки от создания до закрытия.
    """
    __tablename__ = "service_tickets"
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    priority = db.Column(db.String(20), default="MEDIUM")  # LOW/MEDIUM/HIGH/URGENT
    status = db.Column(db.String(20), default="NEW")       # NEW/IN_PROGRESS/DONE/CANCELED

    client_id = db.Column(db.Integer, db.ForeignKey("clients.id"), nullable=False)
    contract_id = db.Column(db.Integer, db.ForeignKey("contracts.id"))
    equipment_id = db.Column(db.Integer, db.ForeignKey("equipment.id"))

    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    assigned_to = db.Column(db.Integer, db.ForeignKey("users.id"))

    # Временные метки для расчета SLA
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    assigned_at = db.Column(db.DateTime)  # Время назначения (для SLA реакции)
    started_at = db.Column(db.DateTime)   # Время начала работы
    closed_at = db.Column(db.DateTime)    # Время закрытия (для SLA восстановления)

    client = db.relationship("Client")
    contract = db.relationship("Contract")
    equipment = db.relationship("Equipment")
    creator = db.relationship("User", foreign_keys=[created_by])
    assignee = db.relationship("User", foreign_keys=[assigned_to])


class Contract(db.Model):
    """Договоры с клиентами, содержат SLA параметры"""
    __tablename__ = "contracts"
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id"), nullable=False)
    number = db.Column(db.String(80), nullable=False)
    start_date = db.Column(db.Date)
    end_date = db.Column(db.Date)
    sla_reaction_min = db.Column(db.Integer)   # Время реакции в минутах
    sla_restore_min = db.Column(db.Integer)    # Время восстановления в минутах
    tariff = db.Column(db.String(120))
    status = db.Column(db.String(30), default="ACTIVE")

    client = db.relationship("Client")


class Item(db.Model):
    """Материалы/расходники на складе"""
    __tablename__ = "items"
    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(80), unique=True, nullable=False)
    name = db.Column(db.String(200), nullable=False)
    uom = db.Column(db.String(20), default="шт")  # единица измерения
    min_stock = db.Column(db.Integer, default=0)  # страховой запас
    lead_time_days = db.Column(db.Integer, default=7)  # срок поставки
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class InventoryMovement(db.Model):
    """Движения материалов на складе (приход/расход/корректировка)"""
    __tablename__ = "inventory_movements"
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id"), nullable=False)
    ticket_id = db.Column(db.Integer, db.ForeignKey("service_tickets.id"))
    movement_type = db.Column(db.String(10), nullable=False)  # IN/OUT/ADJ
    qty = db.Column(db.Integer, nullable=False)
    movement_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    comment = db.Column(db.String(255))

    item = db.relationship("Item")
    ticket = db.relationship("ServiceTicket")


"""
================================================================================
3. УПРАВЛЕНИЕ ЗАЯВКАМИ
================================================================================
"""

from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from ..services.security import roles_required
from ..services.auto_assign import recommend_engineer_id


bp = Blueprint("tickets", __name__)


@bp.post("/<int:ticket_id>/auto-assign")
@login_required
@roles_required("Admin", "Manager")
def auto_assign(ticket_id: int):
    """
    Автоматическое назначение инженера на заявку.
    Использует алгоритм выбора инженера с минимальной текущей загрузкой.
    """
    t = ServiceTicket.query.get_or_404(ticket_id)

    if t.assigned_to:
        flash("Инженер уже назначен.", "info")
        return redirect(url_for("tickets.view_ticket", ticket_id=t.id))
    
    eng_id = recommend_engineer_id()
    if eng_id is None:
        flash("Не удалось подобрать инженера.", "warning")
        return redirect(url_for("tickets.view_ticket", ticket_id=t.id))

    # Назначаем и фиксируем время назначения для расчета SLA
    t.assigned_to = eng_id
    t.assigned_at = datetime.utcnow()
    db.session.commit()
    flash("Инженер назначен автоматически.", "success")
    return redirect(url_for("tickets.view_ticket", ticket_id=t.id))


@bp.post("/<int:ticket_id>/edit")
@login_required
def edit_ticket_post(ticket_id: int):
    """
    Редактирование заявки с контролем доступа по ролям.
    Инженеры могут изменять только статус и описание.
    """
    t = ServiceTicket.query.get_or_404(ticket_id)
    if current_user.role_name == "Engineer" and t.assigned_to != current_user.id:
        flash("Доступ запрещен.", "danger")
        return redirect(url_for("tickets.list_tickets"))

    form = TicketForm()
    if form.validate_on_submit():
        # Инженер: ограниченные права редактирования
        if current_user.role_name == "Engineer":
            t.status = form.status.data
            t.description = form.description.data.strip()
            # Автоматическая фиксация временных меток
            if t.status == "IN_PROGRESS" and t.started_at is None:
                t.started_at = datetime.utcnow()
            if t.status == "DONE" and t.closed_at is None:
                t.closed_at = datetime.utcnow()
        else:
            # Admin/Manager: полный доступ
            t.title = form.title.data.strip()
            t.description = form.description.data.strip()
            t.priority = form.priority.data
            t.status = form.status.data
            t.client_id = form.client_id.data
            t.contract_id = form.contract_id.data if form.contract_id.data != 0 else None
            new_assignee = form.assigned_to.data if form.assigned_to.data != 0 else None
            if new_assignee and t.assigned_to != new_assignee:
                t.assigned_to = new_assignee
                t.assigned_at = datetime.utcnow()
            # Автоматическая фиксация временных меток
            if t.status == "IN_PROGRESS" and t.started_at is None:
                t.started_at = datetime.utcnow()
            if t.status == "DONE" and t.closed_at is None:
                t.closed_at = datetime.utcnow()

        db.session.commit()
        flash("Изменения сохранены.", "success")
        return redirect(url_for("tickets.view_ticket", ticket_id=t.id))


"""
================================================================================
4. РАСЧЕТ SLA МЕТРИК
================================================================================
"""

from sqlalchemy import func


def _minutes(delta):
    """Преобразование временного интервала в минуты"""
    if delta is None:
        return None
    return int(delta.total_seconds() // 60)


def ticket_sla_flags(ticket: ServiceTicket):
    """
    Расчет SLA метрик для заявки.
    Возвращает фактические времена реакции и восстановления,
    а также флаги соответствия SLA.
    
    SLA реакции: от создания до назначения (или начала работы)
    SLA восстановления: от начала работы до закрытия
    """
    sla_react = None
    sla_restore = None
    
    # Получаем SLA из договора
    if ticket.contract_id:
        c = Contract.query.get(ticket.contract_id)
        if c:
            sla_react = c.sla_reaction_min
            sla_restore = c.sla_restore_min

    # Расчет фактического времени реакции
    react_end = ticket.assigned_at or ticket.started_at
    react_min = _minutes(react_end - ticket.created_at) if react_end else None

    # Расчет фактического времени восстановления
    restore_min = _minutes(ticket.closed_at - (ticket.started_at or ticket.created_at)) \
        if ticket.closed_at else None

    # Проверка соответствия SLA
    ok_react = None if (sla_react is None or react_min is None) else (react_min <= sla_react)
    ok_restore = None if (sla_restore is None or restore_min is None) else (restore_min <= sla_restore)
    
    return {
        "react_min": react_min,
        "restore_min": restore_min,
        "sla_react": sla_react,
        "sla_restore": sla_restore,
        "ok_react": ok_react,
        "ok_restore": ok_restore,
    }


"""
================================================================================
5. РАСЧЕТ KPI (КЛЮЧЕВЫХ ПОКАЗАТЕЛЕЙ ЭФФЕКТИВНОСТИ)
================================================================================
"""

def kpi_summary(date_from: datetime, date_to: datetime, engineer_id=None):
    """
    Расчет агрегированных KPI за период.
    
    Метрики:
    - Общее количество заявок
    - Количество закрытых заявок
    - Процент соблюдения SLA
    - Среднее время реакции
    - Среднее время восстановления
    - Общая трудоемкость (минуты)
    """
    q = ServiceTicket.query.filter(
        ServiceTicket.created_at >= date_from, 
        ServiceTicket.created_at <= date_to
    )
    if engineer_id:
        q = q.filter(ServiceTicket.assigned_to == engineer_id)

    tickets = q.all()
    done = [t for t in tickets if t.status == "DONE"]
    
    # Расчет SLA compliance
    sla_total = 0
    sla_ok = 0
    react_sum = 0
    react_n = 0
    res_sum = 0
    res_n = 0

    for t in done:
        f = ticket_sla_flags(t)
        if f["sla_restore"] is not None and f["restore_min"] is not None:
            sla_total += 1
            if f["ok_restore"]:
                sla_ok += 1
        if f["react_min"] is not None:
            react_sum += f["react_min"]
            react_n += 1
        if f["restore_min"] is not None:
            res_sum += f["restore_min"]
            res_n += 1

    sla_pct = (sla_ok / sla_total * 100.0) if sla_total else None
    avg_react = (react_sum / react_n) if react_n else None
    avg_res = (res_sum / res_n) if res_n else None

    # Расчет общей трудоемкости по работам
    wq = db.session.query(func.sum(ServiceWork.labor_minutes)).filter(
        ServiceWork.start_at >= date_from, 
        ServiceWork.start_at <= date_to
    )
    if engineer_id:
        wq = wq.filter(ServiceWork.engineer_id == engineer_id)
    labor_total = wq.scalar() or 0

    return {
        "tickets_total": len(tickets),
        "tickets_done": len(done),
        "sla_pct": sla_pct,
        "avg_reaction_min": avg_react,
        "avg_resolution_min": avg_res,
        "labor_minutes": int(labor_total),
    }


"""
================================================================================
6. ПРОГНОЗИРОВАНИЕ СПРОСА И РАСЧЕТ ТОЧКИ ЗАКАЗА (ROP)
================================================================================
"""

from datetime import timedelta
from collections import defaultdict


def current_stock(item_id: int, warehouse_id: int | None = None) -> int:
    """
    Расчет текущего остатка на складе.
    Суммирует движения: IN добавляет, OUT вычитает, ADJ корректирует.
    """
    q = db.session.query(
        func.sum(
            db.case(
                (InventoryMovement.movement_type == "IN", InventoryMovement.qty),
                (InventoryMovement.movement_type == "OUT", -InventoryMovement.qty),
                else_=InventoryMovement.qty  # ADJ
            )
        )
    ).filter(InventoryMovement.item_id == item_id)
    if warehouse_id:
        q = q.filter(InventoryMovement.warehouse_id == warehouse_id)
    return int(q.scalar() or 0)


def daily_usage_series(item_id: int, days: int = 60):
    """
    Получение временного ряда ежедневного расхода за период.
    Используется для прогнозирования спроса.
    """
    start = datetime.utcnow() - timedelta(days=days)
    q = db.session.query(
        func.date(InventoryMovement.movement_at).label("d"),
        func.sum(InventoryMovement.qty).label("qty")
    ).filter(
        InventoryMovement.item_id == item_id,
        InventoryMovement.movement_type == "OUT",
        InventoryMovement.movement_at >= start
    ).group_by("d").order_by("d")
    data = {row.d: int(row.qty or 0) for row in q.all()}

    series = []
    for i in range(days):
        d = (datetime.utcnow().date() - timedelta(days=days-1-i))
        series.append((d, data.get(d, 0)))
    return series


def exp_smoothing_forecast(series, alpha: float = 0.3, horizon_days: int = 14):
    """
    Прогнозирование методом экспоненциального сглаживания.
    
    Формула: S_t = alpha * X_t + (1 - alpha) * S_{t-1}
    где:
    - S_t - сглаженное значение в момент t
    - X_t - фактическое значение в момент t
    - alpha - коэффициент сглаживания (0 < alpha < 1)
    """
    values = [q for _, q in series]
    if not values:
        return [0]*horizon_days
    s = values[0]
    for v in values[1:]:
        s = alpha * v + (1 - alpha) * s
    return [s for _ in range(horizon_days)]


def rop_recommendations(horizon_days: int = 14):
    """
    Расчет точки заказа (Reorder Point, ROP) и рекомендаций по закупке.
    
    Алгоритм:
    1. Для каждого материала рассчитывается прогноз ежедневного спроса
    2. ROP = спрос за срок поставки + страховой запас
    3. Рекомендуемое количество = целевой запас - текущий остаток
       где целевой запас = спрос * (срок поставки + буфер) + страховой запас
    
    Формула ROP:
    ROP = D_lead_time + SS
    где:
    - D_lead_time = средний_дневной_спрос * срок_поставки
    - SS = страховой_запас (min_stock)
    """
    out = []
    items = Item.query.order_by(Item.name).all()
    
    for it in items:
        # Получаем историю расходов
        series = daily_usage_series(it.id, days=60)
        
        # Прогноз методом экспоненциального сглаживания
        forecast = exp_smoothing_forecast(
            series, 
            alpha=0.3, 
            horizon_days=max(horizon_days, it.lead_time_days)
        )
        daily = float(forecast[0]) if forecast else 0.0
        
        # Расчет ROP
        demand_lead = daily * max(1, it.lead_time_days)
        rop = int(round(demand_lead + (it.min_stock or 0)))
        
        # Текущий остаток
        stock = current_stock(it.id)
        days_left = (stock / daily) if daily > 0 else None

        # Рекомендуемое количество заказа
        buffer_days = 7  # буфер на 7 дней
        target = int(round(
            daily * (max(1, it.lead_time_days) + buffer_days) + (it.min_stock or 0)
        ))
        rec_qty = max(0, target - stock)

        out.append({
            "item_id": it.id,
            "sku": it.sku,
            "name": it.name,
            "uom": it.uom,
            "stock": stock,
            "daily_forecast": round(daily, 2),
            "rop": rop,
            "target": target,
            "recommended_qty": rec_qty,
            "days_left": (round(days_left, 1) if days_left is not None else None),
            "needs_order": stock <= rop and rec_qty > 0,
        })
    
    # Сортировка: сначала требуют заказа, затем по количеству дней остатка
    out.sort(key=lambda x: (
        not x["needs_order"], 
        x["days_left"] if x["days_left"] is not None else 9999
    ))
    return out


"""
================================================================================
7. ОПТИМИЗАЦИЯ ЗАКУПОК (СИМПЛЕКС-МЕТОД)
================================================================================
"""

from dataclasses import dataclass
from typing import List, Tuple


@dataclass
class SimplexResult:
    """Результат решения задачи линейного программирования"""
    optimum: float      # Оптимальное значение целевой функции
    x: List[float]      # Оптимальный вектор переменных
    tableau: List[List[float]]  # Финальная симплекс-таблица
    basis: List[int]    # Базисные переменные
    status: str         # OPTIMAL/UNBOUNDED/INFEASIBLE
    iterations: int     # Количество итераций


class SimplexError(Exception):
    pass


def solve_max_lp(A: List[List[float]], b: List[float], c: List[float], 
                  eps: float = 1e-9, max_iter: int = 10_000) -> SimplexResult:
    """
    Решение задачи линейного программирования симплекс-методом.
    
    Математическая постановка:
        maximize   c^T * x
        subject to A * x <= b
                   x >= 0
    
    Алгоритм:
    1. Приведение к стандартной форме (b >= 0)
    2. Построение начальной симплекс-таблицы с базисными переменными
    3. Итерации симплекс-метода:
       - Выбор входящей переменной (наименьший отрицательный коэффициент в целевой строке)
       - Выбор выходящей переменной (минимальное отношение правой части к коэффициенту)
       - Операция поворота (pivot)
    4. Критерий остановки: все коэффициенты в целевой строке >= 0
    
    Параметры:
    - A: матрица ограничений (m x n)
    - b: вектор правых частей (m элементов)
    - c: вектор коэффициентов целевой функции (n элементов)
    - eps: точность вычислений
    - max_iter: максимальное количество итераций
    """
    m = len(A)  # количество ограничений
    n = len(c)  # количество переменных
    
    if m == 0 or n == 0:
        raise SimplexError("Пустая задача.")
    if len(b) != m:
        raise SimplexError("Размерность b не совпадает с A.")

    # Приведение к стандартной форме: b >= 0
    A2 = [row[:] for row in A]
    b2 = b[:]
    for i in range(m):
        if b2[i] < 0:
            b2[i] *= -1
            A2[i] = [-v for v in A2[i]]

    # Построение начальной симплекс-таблицы
    # Размер: (m + 1) x (n + m + 1), последний столбец - правая часть
    width = n + m + 1
    tableau = [[0.0] * width for _ in range(m + 1)]

    # Ограничения: A*x + s = b, где s - дополнительные переменные
    for i in range(m):
        for j in range(n):
            tableau[i][j] = float(A2[i][j])
        tableau[i][n + i] = 1.0  # единичная матрица для дополнительных переменных
        tableau[i][-1] = float(b2[i])

    # Целевая строка (последняя): -c для максимизации
    for j in range(n):
        tableau[m][j] = -float(c[j])
    tableau[m][-1] = 0.0

    # Начальный базис: дополнительные переменные
    basis = [n + i for i in range(m)]

    def pivot(pivot_row: int, pivot_col: int):
        """
        Операция поворота (pivot).
        Нормализует строку pivot_row и исключает pivot_col из остальных строк.
        """
        pv = tableau[pivot_row][pivot_col]
        if abs(pv) < eps:
            raise SimplexError("Нулевой опорный элемент.")
        
        # Нормализация строки поворота
        for j in range(width):
            tableau[pivot_row][j] /= pv
        
        # Исключение из остальных строк
        for i in range(m + 1):
            if i == pivot_row:
                continue
            factor = tableau[i][pivot_col]
            if abs(factor) < eps:
                continue
            for j in range(width):
                tableau[i][j] -= factor * tableau[pivot_row][j]
        basis[pivot_row] = pivot_col

    # Основной цикл симплекс-метода
    it = 0
    while it < max_iter:
        it += 1
        
        # Выбор входящей переменной: минимальный отрицательный коэффициент
        obj = tableau[m]
        entering = min(range(width - 1), key=lambda j: obj[j])
        
        if obj[entering] >= -eps:
            # Оптимальное решение найдено
            x = [0.0] * n
            for i in range(m):
                if basis[i] < n:
                    x[basis[i]] = tableau[i][-1]
            optimum = tableau[m][-1]
            return SimplexResult(
                optimum=optimum, 
                x=x, 
                tableau=tableau, 
                basis=basis, 
                status="OPTIMAL", 
                iterations=it
            )

        # Выбор выходящей переменной: минимальное отношение
        ratios: List[Tuple[float, int]] = []
        for i in range(m):
            col = tableau[i][entering]
            if col > eps:
                ratios.append((tableau[i][-1] / col, i))
        
        if not ratios:
            return SimplexResult(
                optimum=float("inf"), 
                x=[0.0] * n, 
                tableau=tableau, 
                basis=basis, 
                status="UNBOUNDED", 
                iterations=it
            )

        _, leaving_row = min(ratios, key=lambda t: (t[0], t[1]))
        pivot(leaving_row, entering)

    raise SimplexError("Превышено число итераций симплекс-метода.")


def simplex_optimization(budget: float, capacity: float, items: List[Item], 
                         rop_recs: dict):
    """
    Оптимизация закупок материалов с использованием симплекс-метода.
    
    Математическая модель:
        maximize   sum(priority_i * x_i)
        subject to sum(price_i * x_i) <= budget      (ограничение по бюджету)
                   sum(x_i) <= capacity              (ограничение по вместимости)
                   0 <= x_i <= max_order_i           (ограничения на переменные)
    
    где:
    - x_i - количество к заказу для материала i
    - priority_i - приоритет материала (рассчитывается на основе остатков и прогноза)
    - price_i - цена единицы материала
    - max_order_i - максимальное количество к заказу
    """
    # Построение задачи ЛП
    n = len(items)
    c = []  # коэффициенты целевой функции (приоритеты)
    A = []  # матрица ограничений
    b = []  # правая часть
    
    # Расчет приоритетов
    priorities = []
    prices = []
    max_orders = []
    
    for item in items:
        stock = current_stock(item.id)
        priority = calculate_priority(item, stock, rop_recs)
        price = get_item_price(item)
        max_order = get_max_order(item, stock, rop_recs)
        
        priorities.append(priority)
        prices.append(price)
        max_orders.append(max_order)
    
    c = priorities
    
    # Ограничение по бюджету: sum(price_i * x_i) <= budget
    A.append(prices)
    b.append(budget)
    
    # Ограничение по вместимости: sum(x_i) <= capacity
    A.append([1.0] * n)
    b.append(capacity)
    
    # Ограничения верхних границ: x_i <= max_order_i
    for i in range(n):
        row = [0.0] * n
        row[i] = 1.0
        A.append(row)
        b.append(max_orders[i])
    
    # Решение задачи
    result = solve_max_lp(A=A, b=b, c=c)
    
    return result


"""
================================================================================
8. УПРАВЛЕНИЕ СКЛАДОМ
================================================================================
"""

@bp.post("/movements/new")
@login_required
@roles_required("Admin","Manager")
def new_movement_post():
    """
    Проведение движения материалов на складе.
    Включает проверку на отрицательные остатки при расходе.
    """
    form = MovementForm()
    wh = Warehouse.query.first()
    if not wh:
        wh = Warehouse(name="Основной склад")
        db.session.add(wh)
        db.session.commit()
    
    if form.validate_on_submit():
        item_id = int(form.item_id.data)
        move_type = (form.movement_type.data or "").upper()
        qty = float(form.qty.data or 0)

        if qty < 0:
            flash("Количество не может быть отрицательным.", "danger")
            return render_template("inventory/move_form.html", form=form)

        # Проверка остатков при расходе
        if move_type == "OUT":
            current_stock = (
                db.session.query(
                    func.coalesce(func.sum(
                        case((InventoryMovement.movement_type == "IN", InventoryMovement.qty),
                             else_=-InventoryMovement.qty)
                    ), 0)
                )
                .filter(InventoryMovement.warehouse_id == wh.id, 
                       InventoryMovement.item_id == item_id)
                .scalar()
            )
            if qty > float(current_stock or 0):
                flash(
                    f"Нельзя списать {qty:g}: на складе только {float(current_stock or 0):g}.",
                    "danger",
                )
                return render_template("inventory/move_form.html", form=form)

        # Создание движения
        mv = InventoryMovement(
            item_id=item_id,
            warehouse_id=wh.id,
            movement_type=move_type,
            qty=qty,
            comment=(form.comment.data or "").strip()
        )
        db.session.add(mv)
        db.session.commit()
        flash("Движение проведено.", "success")
        return redirect(url_for("inventory.overview"))


"""
================================================================================
9. АВТОМАТИЧЕСКОЕ НАЗНАЧЕНИЕ ИНЖЕНЕРОВ
================================================================================
"""

def recommend_engineer_id() -> int | None:
    """
    Рекомендация инженера для назначения на заявку.
    
    Алгоритм:
    Выбирается инженер с минимальным количеством активных заявок
    (статус NEW или IN_PROGRESS).
    
    Это простая эвристика для балансировки нагрузки.
    """
    eng_role = Role.query.filter_by(name="Engineer").first()
    if not eng_role:
        return None

    # Подзапрос: количество активных заявок по инженерам
    subq = db.session.query(
        ServiceTicket.assigned_to.label("uid"),
        func.count(ServiceTicket.id).label("cnt")
    ).filter(ServiceTicket.status.in_(["NEW","IN_PROGRESS"]))\
     .group_by(ServiceTicket.assigned_to).subquery()

    # Основной запрос: соединение с пользователями
    rows = db.session.query(
        User.id, func.coalesce(subq.c.cnt, 0)
    ).outerjoin(subq, subq.c.uid == User.id)\
     .filter(User.role_id == eng_role.id)\
     .order_by(func.coalesce(subq.c.cnt, 0).asc(), User.id.asc()).all()

    return rows[0][0] if rows else None


"""
================================================================================
10. АНАЛИЗ ТРЕНДОВ
================================================================================
"""

def tickets_time_series(days: int = 14):
    """
    Анализ временных рядов заявок.
    Возвращает ежедневную статистику:
    - Количество созданных заявок
    - Количество нарушений SLA реакции
    - Количество нарушений SLA восстановления
    """
    end = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    start = end - timedelta(days=days)

    tickets = ServiceTicket.query.filter(
        ServiceTicket.created_at >= start, 
        ServiceTicket.created_at < end
    ).all()

    created = defaultdict(int)
    breach_reaction = defaultdict(int)
    breach_restore = defaultdict(int)

    for t in tickets:
        d = t.created_at.date().isoformat()
        created[d] += 1
        f = ticket_sla_flags(t)
        if f.get("ok_react") is False:
            breach_reaction[d] += 1
        if f.get("ok_restore") is False:
            breach_restore[d] += 1

    out = []
    for i in range(days):
        d = (start + timedelta(days=i)).date().isoformat()
        out.append({
            "date": d,
            "created": created.get(d, 0),
            "reaction_breaches": breach_reaction.get(d, 0),
            "restore_breaches": breach_restore.get(d, 0),
        })
    return out


"""
================================================================================
ЗАКЛЮЧЕНИЕ
================================================================================

Данный документ содержит ключевые фрагменты кода системы поддержки заявок.
Основные компоненты:

1. Архитектура: модульная структура на Flask с использованием blueprints
2. Модели данных: SQLAlchemy ORM для работы с реляционной БД
3. Управление заявками: CRUD операции с контролем доступа
4. SLA метрики: автоматический расчет и контроль временных показателей
5. KPI: агрегированные показатели эффективности
6. Прогнозирование: метод экспоненциального сглаживания для прогноза спроса
7. ROP: расчет точки заказа на основе прогноза и параметров поставки
8. Оптимизация: симплекс-метод для оптимизации закупок
9. Автоматизация: алгоритм балансировки нагрузки инженеров
10. Аналитика: анализ трендов и временных рядов

Система реализует комплексный подход к управлению сервисными заявками
с элементами интеллектуальной поддержки принятия решений (DSS).
"""
