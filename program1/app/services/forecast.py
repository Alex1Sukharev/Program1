from datetime import datetime, timedelta, date
from collections import defaultdict
from sqlalchemy import func
from ..models import Item, InventoryMovement
from .. import db

def current_stock(item_id: int, warehouse_id: int | None = None) -> int:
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
    # usage = OUT movements aggregated by day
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

def moving_average_forecast(series, window: int = 7, horizon_days: int = 14):
    # series: list[(date, qty)]
    values = [q for _, q in series]
    if not values:
        return [0]*horizon_days
    w = max(1, min(window, len(values)))
    ma = sum(values[-w:]) / w
    return [ma for _ in range(horizon_days)]

def exp_smoothing_forecast(series, alpha: float = 0.3, horizon_days: int = 14):
    values = [q for _, q in series]
    if not values:
        return [0]*horizon_days
    s = values[0]
    for v in values[1:]:
        s = alpha * v + (1 - alpha) * s
    return [s for _ in range(horizon_days)]

def rop_recommendations(horizon_days: int = 14):
    # For each item: forecast demand for lead time, compute ROP = demand(lead_time) + safety(min_stock)
    out = []
    items = Item.query.order_by(Item.name).all()
    for it in items:
        series = daily_usage_series(it.id, days=60)
        # Use exp smoothing as default (more stable)
        forecast = exp_smoothing_forecast(series, alpha=0.3, horizon_days=max(horizon_days, it.lead_time_days))
        daily = float(forecast[0]) if forecast else 0.0
        demand_lead = daily * max(1, it.lead_time_days)
        rop = int(round(demand_lead + (it.min_stock or 0)))
        stock = current_stock(it.id)
        days_left = (stock / daily) if daily > 0 else None

        # recommended order quantity: cover lead_time + horizon buffer (7 days)
        buffer_days = 7
        target = int(round(daily * (max(1, it.lead_time_days) + buffer_days) + (it.min_stock or 0)))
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
    # sort: first those that need order, then by lowest days_left
    out.sort(key=lambda x: (not x["needs_order"], x["days_left"] if x["days_left"] is not None else 9999))
    return out
