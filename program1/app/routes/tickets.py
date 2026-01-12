from datetime import datetime
from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from .. import db
from ..models import ServiceTicket, Client, Contract, Equipment, User
from ..forms import TicketForm
from ..services.security import roles_required
from ..services.auto_assign import recommend_engineer_id

bp = Blueprint("tickets", __name__)

def _fill_choices(form: TicketForm):
    form.client_id.choices = [(c.id, c.name) for c in Client.query.order_by(Client.name).all()]
    form.contract_id.choices = [(0, "—")] + [(c.id, f"{c.number} ({c.client.name})") for c in Contract.query.order_by(Contract.number).all()]
    form.equipment_id.choices = [(0, "—")] + [(e.id, f"{e.model} / {e.serial_no}") for e in Equipment.query.order_by(Equipment.model).all()]
    users = User.query.order_by(User.full_name).all()
    form.assigned_to.choices = [(0, "—")] + [(u.id, f"{u.full_name} ({u.role_name})") for u in users]

@bp.get("/")
@login_required
def list_tickets():
    status = request.args.get("status", "")
    q = ServiceTicket.query
    if current_user.role_name == "Engineer":
        q = q.filter(ServiceTicket.assigned_to == current_user.id)
    if status:
        q = q.filter(ServiceTicket.status == status)
    tickets = q.order_by(ServiceTicket.created_at.desc()).all()
    return render_template("tickets/list.html", tickets=tickets, status=status)

@bp.get("/new")
@login_required
@roles_required("Admin","Manager")
def new_ticket():
    form = TicketForm()
    _fill_choices(form)
    form.status.data = "NEW"
    return render_template("tickets/form.html", form=form, title="Новая заявка")

@bp.post("/new")
@login_required
@roles_required("Admin","Manager")
def new_ticket_post():
    form = TicketForm()
    _fill_choices(form)
    if form.validate_on_submit():
        t = ServiceTicket(
            title=form.title.data.strip(),
            description=form.description.data.strip(),
            priority=form.priority.data,
            status=form.status.data,
            client_id=form.client_id.data,
            contract_id=(form.contract_id.data or None) if form.contract_id.data != 0 else None,
            equipment_id=(form.equipment_id.data or None) if form.equipment_id.data != 0 else None,
            created_by=current_user.id,
            assigned_to=(form.assigned_to.data or None) if form.assigned_to.data != 0 else None,
            created_at=datetime.utcnow(),
        )
        if t.assigned_to:
            t.assigned_at = datetime.utcnow()
        db.session.add(t)
        db.session.commit()
        flash("Заявка создана.", "success")
        return redirect(url_for("tickets.list_tickets"))
    return render_template("tickets/form.html", form=form, title="Новая заявка")

@bp.get("/<int:ticket_id>")
@login_required
def view_ticket(ticket_id: int):
    t = ServiceTicket.query.get_or_404(ticket_id)
    if current_user.role_name == "Engineer" and t.assigned_to != current_user.id:
        flash("Доступ запрещен.", "danger")
        return redirect(url_for("tickets.list_tickets"))
    return render_template("tickets/view.html", t=t)


@bp.post("/<int:ticket_id>/auto-assign")
@login_required
@roles_required("Admin", "Manager")
def auto_assign(ticket_id: int):
    """Автоматически назначить инженера на заявку.

    Используется простое правило: выбрать инженера с минимальной текущей
    загрузкой (количество активных заявок NEW/IN_PROGRESS).
    """
    t = ServiceTicket.query.get_or_404(ticket_id)

    # Если исполнитель уже назначен — не переопределяем автоматически.
    # Изменение исполнителя выполняется только через редактирование заявки.
    if t.assigned_to:
        flash("Инженер уже назначен. Для изменения откройте «Редактировать» и выберите исполнителя.", "info")
        return redirect(url_for("tickets.view_ticket", ticket_id=t.id))
    eng_id = recommend_engineer_id()
    if eng_id is None:
        flash("Не удалось подобрать инженера (нет пользователей с ролью Engineer).", "warning")
        return redirect(url_for("tickets.view_ticket", ticket_id=t.id))

    # назначаем и фиксируем время назначения
    t.assigned_to = eng_id
    t.assigned_at = datetime.utcnow()
    db.session.commit()
    flash("Инженер назначен автоматически.", "success")
    return redirect(url_for("tickets.view_ticket", ticket_id=t.id))

@bp.get("/<int:ticket_id>/edit")
@login_required
def edit_ticket(ticket_id: int):
    t = ServiceTicket.query.get_or_404(ticket_id)
    if current_user.role_name == "Engineer" and t.assigned_to != current_user.id:
        flash("Доступ запрещен.", "danger")
        return redirect(url_for("tickets.list_tickets"))
    if current_user.role_name not in ("Admin","Manager","Engineer"):
        flash("Доступ запрещен.", "danger")
        return redirect(url_for("tickets.list_tickets"))

    form = TicketForm(obj=t)
    _fill_choices(form)
    form.client_id.data = t.client_id
    form.contract_id.data = t.contract_id or 0
    form.equipment_id.data = t.equipment_id or 0
    form.assigned_to.data = t.assigned_to or 0
    return render_template("tickets/form.html", form=form, title=f"Редактировать заявку #{t.id}")

@bp.post("/<int:ticket_id>/edit")
@login_required
def edit_ticket_post(ticket_id: int):
    t = ServiceTicket.query.get_or_404(ticket_id)
    if current_user.role_name == "Engineer" and t.assigned_to != current_user.id:
        flash("Доступ запрещен.", "danger")
        return redirect(url_for("tickets.list_tickets"))

    form = TicketForm()
    _fill_choices(form)
    if form.validate_on_submit():
        # Engineer: can change only status and description (с защитой от "сломать")
        if current_user.role_name == "Engineer":
            t.status = form.status.data
            t.description = form.description.data.strip()
            # start/close timestamps
            if t.status == "IN_PROGRESS" and t.started_at is None:
                t.started_at = datetime.utcnow()
            if t.status == "DONE" and t.closed_at is None:
                t.closed_at = datetime.utcnow()
        else:
            t.title = form.title.data.strip()
            t.description = form.description.data.strip()
            t.priority = form.priority.data
            prev_status = t.status
            t.status = form.status.data
            t.client_id = form.client_id.data
            t.contract_id = form.contract_id.data if form.contract_id.data != 0 else None
            t.equipment_id = form.equipment_id.data if form.equipment_id.data != 0 else None
            new_assignee = form.assigned_to.data if form.assigned_to.data != 0 else None
            if new_assignee and t.assigned_to != new_assignee:
                t.assigned_to = new_assignee
                t.assigned_at = datetime.utcnow()
            # timestamps
            if t.status == "IN_PROGRESS" and t.started_at is None:
                t.started_at = datetime.utcnow()
            if t.status == "DONE" and t.closed_at is None:
                t.closed_at = datetime.utcnow()
            if t.status in ("CANCELED",) and t.closed_at is None:
                t.closed_at = datetime.utcnow()

        db.session.commit()
        flash("Изменения сохранены.", "success")
        return redirect(url_for("tickets.view_ticket", ticket_id=t.id))
    return render_template("tickets/form.html", form=form, title=f"Редактировать заявку #{t.id}")
