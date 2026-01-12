from datetime import datetime
from sqlalchemy import func
from ..models import ServiceTicket, ServiceWork, Contract, InventoryMovement, User
from .. import db

def _minutes(delta):
    if delta is None:
        return None
    return int(delta.total_seconds() // 60)

def ticket_sla_flags(ticket: ServiceTicket):
    sla_react = None
    sla_restore = None
    if ticket.contract_id:
        c = Contract.query.get(ticket.contract_id)
        if c:
            sla_react = c.sla_reaction_min
            sla_restore = c.sla_restore_min

    # fallback: no contract SLA -> None (не учитываем)
    # reaction: created_at -> assigned_at (или started_at)
    react_end = ticket.assigned_at or ticket.started_at
    react_min = _minutes(react_end - ticket.created_at) if react_end else None

    # restore: started_at -> closed_at
    restore_min = _minutes(ticket.closed_at - (ticket.started_at or ticket.created_at)) if ticket.closed_at else None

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

def kpi_summary(date_from: datetime, date_to: datetime, engineer_id=None):
    q = ServiceTicket.query.filter(ServiceTicket.created_at >= date_from, ServiceTicket.created_at <= date_to)
    if engineer_id:
        q = q.filter(ServiceTicket.assigned_to == engineer_id)

    tickets = q.all()
    done = [t for t in tickets if t.status == "DONE"]
    # SLA compliance по закрытым тикетам (где есть SLA)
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

    # workload by works (labor minutes)
    wq = db.session.query(func.sum(ServiceWork.labor_minutes)).filter(
        ServiceWork.start_at >= date_from, ServiceWork.start_at <= date_to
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

def per_engineer_kpi(date_from: datetime, date_to: datetime):
    engineers = User.query.all()
    out = []
    for u in engineers:
        if u.role_name not in ("Engineer", "Manager", "Admin"):
            continue
        ks = kpi_summary(date_from, date_to, engineer_id=u.id)
        ks["engineer"] = u.full_name
        out.append(ks)
    return out
