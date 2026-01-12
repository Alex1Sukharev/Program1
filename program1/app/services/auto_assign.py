from __future__ import annotations

from sqlalchemy import func

from .. import db
from ..models import User, Role, ServiceTicket


def recommend_engineer_id() -> int | None:
    """Choose engineer with minimal active tickets."""
    eng_role = Role.query.filter_by(name="Engineer").first()
    if not eng_role:
        return None

    # left join users with active ticket counts
    subq = db.session.query(
        ServiceTicket.assigned_to.label("uid"),
        func.count(ServiceTicket.id).label("cnt")
    ).filter(ServiceTicket.status.in_(["NEW","IN_PROGRESS"])).group_by(ServiceTicket.assigned_to).subquery()

    rows = db.session.query(
        User.id, func.coalesce(subq.c.cnt, 0)
    ).outerjoin(subq, subq.c.uid == User.id).filter(User.role_id == eng_role.id).order_by(func.coalesce(subq.c.cnt, 0).asc(), User.id.asc()).all()

    return rows[0][0] if rows else None
