from datetime import datetime, timedelta
from flask import Blueprint, render_template
from flask_login import login_required, current_user
from ..models import ServiceTicket, Item
from ..services.kpi import kpi_summary
from ..services.forecast import rop_recommendations

bp = Blueprint("main", __name__)

@bp.get("/")
def index():
    return render_template("index.html")

@bp.get("/dashboard")
@login_required
def dashboard():
    open_cnt = ServiceTicket.query.filter(ServiceTicket.status.in_(["NEW","IN_PROGRESS"])).count()
    done_cnt = ServiceTicket.query.filter(ServiceTicket.status=="DONE").count()

    # KPI for last 30 days
    date_to = datetime.utcnow()
    date_from = date_to - timedelta(days=30)
    ks = kpi_summary(date_from, date_to, engineer_id=(current_user.id if current_user.role_name=="Engineer" else None))

    # inventory alerts (top 5)
    recs = rop_recommendations(horizon_days=14)[:5]
    low_stock = [r for r in recs if r["needs_order"]]

    return render_template("dashboard.html",
        open_cnt=open_cnt, done_cnt=done_cnt, kpi=ks, recs=recs, low_stock=low_stock
    )
