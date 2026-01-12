from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required
from .. import db
from ..models import Item, Warehouse, InventoryMovement
from ..forms import ItemForm, MovementForm
from ..services.security import roles_required
from ..services.forecast import current_stock, rop_recommendations

bp = Blueprint("inventory", __name__)

@bp.get("/")
@login_required
def overview():
    items = Item.query.order_by(Item.name).all()
    wh = Warehouse.query.first()
    rows = []
    for it in items:
        rows.append({
            "id": it.id,
            "sku": it.sku,
            "name": it.name,
            "uom": it.uom,
            "min_stock": it.min_stock,
            "lead_time_days": it.lead_time_days,
            "stock": current_stock(it.id, wh.id if wh else None),
        })
    recs = rop_recommendations(horizon_days=14)
    return render_template("inventory/overview.html", items=rows, recs=recs)

@bp.get("/items/new")
@login_required
@roles_required("Admin","Manager")
def new_item():
    form = ItemForm()
    return render_template("inventory/item_form.html", form=form, title="Новый материал")

@bp.post("/items/new")
@login_required
@roles_required("Admin","Manager")
def new_item_post():
    form = ItemForm()
    if form.validate_on_submit():
        it = Item(
            sku=form.sku.data.strip(),
            name=form.name.data.strip(),
            uom=form.uom.data.strip(),
            min_stock=form.min_stock.data,
            lead_time_days=form.lead_time_days.data,
        )
        db.session.add(it)
        db.session.commit()
        flash("Материал добавлен.", "success")
        return redirect(url_for("inventory.overview"))
    return render_template("inventory/item_form.html", form=form, title="Новый материал")

@bp.get("/movements/new")
@login_required
@roles_required("Admin","Manager")
def new_movement():
    form = MovementForm()
    form.item_id.choices = [(i.id, f"{i.sku} — {i.name}") for i in Item.query.order_by(Item.name).all()]
    return render_template("inventory/move_form.html", form=form, title="Провести движение")

@bp.post("/movements/new")
@login_required
@roles_required("Admin","Manager")
def new_movement_post():
    form = MovementForm()
    form.item_id.choices = [(i.id, f"{i.sku} — {i.name}") for i in Item.query.order_by(Item.name).all()]
    wh = Warehouse.query.first()
    if not wh:
        wh = Warehouse(name="Основной склад")
        db.session.add(wh)
        db.session.commit()
    if form.validate_on_submit():
        # Не допускаем отрицательных остатков: расход (OUT) не может превышать текущий остаток.
        item_id = int(form.item_id.data)
        move_type = (form.movement_type.data or "").upper()
        qty = float(form.qty.data or 0)

        if qty < 0:
            flash("Количество не может быть отрицательным.", "danger")
            return render_template("inventory/move_form.html", form=form, title="Провести движение")

        if move_type == "OUT":
            # текущий остаток по позиции в выбранном складе
            from sqlalchemy import func, case
            current_stock = (
                db.session.query(
                    func.coalesce(func.sum(
                        case((InventoryMovement.movement_type == "IN", InventoryMovement.qty),
                             else_=-InventoryMovement.qty)
                    ), 0)
                )
                .filter(InventoryMovement.warehouse_id == wh.id, InventoryMovement.item_id == item_id)
                .scalar()
            )
            if qty > float(current_stock or 0):
                flash(
                    f"Нельзя списать {qty:g}: на складе только {float(current_stock or 0):g}.",
                    "danger",
                )
                return render_template("inventory/move_form.html", form=form, title="Провести движение")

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
    return render_template("inventory/move_form.html", form=form, title="Провести движение")
