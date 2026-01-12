from flask import Blueprint, render_template, redirect, url_for, flash, request, send_file
from flask_login import login_required, current_user
from io import BytesIO
import csv

from ..forms import ImportForm, UserCreateForm
from ..services.security import roles_required
from ..services.importer import import_clients, import_tickets, sample_clients_csv, sample_tickets_csv, ImportErrorUser
from ..models import User, Role, Client, ServiceTicket, Item, InventoryMovement
from .. import db

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.get("/")
@login_required
@roles_required("Admin", "Manager")
def admin_index():
    return render_template("admin/index.html")


@bp.route("/import", methods=["GET", "POST"])
@login_required
@roles_required("Admin", "Manager")
def import_data():
    form = ImportForm()
    if form.validate_on_submit():
        f = form.file.data
        file_bytes = f.read()
        filename = f.filename or "upload"
        try:
            if form.import_type.data == "clients":
                created, warns = import_clients(file_bytes, filename)
                flash(f"Импорт клиентов завершен. Добавлено: {created}", "success")
            else:
                created, warns = import_tickets(file_bytes, filename, created_by_user_id=current_user.id)
                flash(f"Импорт заявок завершен. Добавлено: {created}", "success")
            for w in warns[:10]:
                flash(w, "warning")
            if len(warns) > 10:
                flash(f"Еще предупреждений: {len(warns) - 10}", "warning")
            return redirect(url_for("admin.import_data"))
        except ImportErrorUser as e:
            flash(str(e), "danger")
        except Exception as e:
            flash(f"Ошибка импорта: {e}", "danger")
    return render_template("admin/import.html", form=form)


@bp.get("/import/template/clients.csv")
@login_required
@roles_required("Admin", "Manager")
def template_clients():
    data = sample_clients_csv().encode("utf-8")
    return send_file(BytesIO(data), mimetype="text/csv", as_attachment=True, download_name="clients_template.csv")


@bp.get("/import/template/tickets.csv")
@login_required
@roles_required("Admin", "Manager")
def template_tickets():
    data = sample_tickets_csv().encode("utf-8")
    return send_file(BytesIO(data), mimetype="text/csv", as_attachment=True, download_name="tickets_template.csv")


@bp.get("/users")
@login_required
@roles_required("Admin")
def users_list():
    users = User.query.order_by(User.id.asc()).all()
    return render_template("admin/users_list.html", users=users)


@bp.route("/users/new", methods=["GET", "POST"])
@login_required
@roles_required("Admin")
def users_new():
    form = UserCreateForm()
    if form.validate_on_submit():
        role = Role.query.filter_by(name=form.role.data).first()
        if not role:
            flash("Роль не найдена.", "danger")
            return render_template("admin/users_new.html", form=form)

        if User.query.filter_by(email=form.email.data.lower()).first():
            flash("Пользователь с таким email уже существует.", "danger")
            return render_template("admin/users_new.html", form=form)

        u = User(full_name=form.full_name.data.strip(), email=form.email.data.lower().strip(), role_id=role.id)
        u.set_password(form.password.data)
        db.session.add(u)
        db.session.commit()
        flash("Пользователь создан.", "success")
        return redirect(url_for("admin.users_list"))
    return render_template("admin/users_new.html", form=form)


@bp.get("/export")
@login_required
@roles_required("Admin", "Manager")
def export_index():
    """Страница экспорта данных в CSV/XLSX."""
    return render_template("admin/export.html")


def _csv_response(rows, header, filename: str):
    buf = BytesIO()
    # BOM для корректного открытия в Excel (UTF-8)
    buf.write("\ufeff".encode("utf-8"))
    writer = csv.writer(buf, delimiter=';')
    writer.writerow(header)
    for row in rows:
        writer.writerow(row)
    buf.seek(0)
    return send_file(buf, mimetype="text/csv", as_attachment=True, download_name=filename)


def _xlsx_response(rows, header, filename: str):
    # Чтобы не тянуть pandas на импорте модуля, импортируем внутри.
    import pandas as pd  # type: ignore

    df = pd.DataFrame(list(rows), columns=header)
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="data")
    buf.seek(0)
    return send_file(
        buf,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=filename,
    )


def _export_dispatch(entity: str, fmt: str):
    fmt = fmt.lower()
    if fmt not in ("csv", "xlsx"):
        flash("Неверный формат экспорта.", "danger")
        return redirect(url_for("admin.export_index"))

    if entity == "clients":
        header = ["id", "name", "phone", "address"]
        rows = ((c.id, c.name, c.phone or "", c.address or "") for c in Client.query.order_by(Client.id.asc()).all())
        filename = f"clients.{fmt}"
    elif entity == "tickets":
        header = ["id", "title", "client", "status", "priority", "assignee", "created_at", "closed_at"]
        all_t = ServiceTicket.query.order_by(ServiceTicket.id.asc()).all()
        rows = (
            (
                t.id,
                t.title,
                (t.client.name if t.client else ""),
                t.status,
                t.priority,
                (t.assignee.full_name if t.assignee else ""),
                t.created_at.isoformat(sep=" ", timespec="minutes") if t.created_at else "",
                t.closed_at.isoformat(sep=" ", timespec="minutes") if t.closed_at else "",
            )
            for t in all_t
        )
        filename = f"tickets.{fmt}"
    elif entity == "items":
        header = ["id", "name", "unit", "min_stock", "lead_time_days"]
        rows = ((i.id, i.name, i.unit, i.min_stock, i.lead_time_days) for i in Item.query.order_by(Item.id.asc()).all())
        filename = f"items.{fmt}"
    elif entity == "movements":
        header = ["id", "warehouse", "item", "direction", "qty", "created_at", "comment"]
        mv = InventoryMovement.query.order_by(InventoryMovement.id.asc()).all()
        rows = (
            (
                m.id,
                (m.warehouse.name if m.warehouse else ""),
                (m.item.name if m.item else ""),
                m.direction,
                m.qty,
                m.created_at.isoformat(sep=" ", timespec="minutes") if m.created_at else "",
                m.comment or "",
            )
            for m in mv
        )
        filename = f"inventory_movements.{fmt}"
    else:
        flash("Неизвестный раздел экспорта.", "danger")
        return redirect(url_for("admin.export_index"))

    if fmt == "csv":
        return _csv_response(rows, header, filename)
    return _xlsx_response(rows, header, filename)


@bp.get("/export/<string:entity>.<string:fmt>")
@login_required
@roles_required("Admin", "Manager")
def export_download(entity: str, fmt: str):
    return _export_dispatch(entity, fmt)
