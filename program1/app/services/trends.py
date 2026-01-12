from __future__ import annotations

from datetime import datetime, timedelta
from collections import defaultdict
from sqlalchemy import func

from .. import db
from ..models import ServiceTicket
from .kpi import ticket_sla_flags


def tickets_time_series(days: int = 14):
    """Return daily counts for created tickets and SLA breaches (reaction/restore)."""
    end = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    start = end - timedelta(days=days)

    tickets = ServiceTicket.query.filter(ServiceTicket.created_at >= start, ServiceTicket.created_at < end).all()

    created = defaultdict(int)
    breach_reaction = defaultdict(int)
    breach_restore = defaultdict(int)

    for t in tickets:
        d = t.created_at.date().isoformat()
        created[d] += 1
        f = ticket_sla_flags(t)
        # ticket_sla_flags() returns ok_react/ok_restore where:
        #   True  -> within SLA
        #   False -> breached
        #   None  -> SLA not applicable / insufficient timestamps
        if f.get("ok_react") is False:
            breach_reaction[d] += 1
        if f.get("ok_restore") is False:
            breach_restore[d] += 1

    out = []
    cur = start.date()
    for i in range(days):
        d = (start + timedelta(days=i)).date().isoformat()
        out.append({
            "date": d,
            "created": created.get(d, 0),
            "reaction_breaches": breach_reaction.get(d, 0),
            "restore_breaches": breach_restore.get(d, 0),
        })
    return out


def priority_distribution(days: int = 30):
    end = datetime.utcnow()
    start = end - timedelta(days=days)
    rows = db.session.query(ServiceTicket.priority, func.count(ServiceTicket.id)).filter(
        ServiceTicket.created_at >= start, ServiceTicket.created_at <= end
    ).group_by(ServiceTicket.priority).all()
    return {p: int(cnt) for p, cnt in rows}
