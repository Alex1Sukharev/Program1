from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import UserMixin
from . import db, login_manager

class Role(db.Model):
    __tablename__ = "roles"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)  # Admin/Manager/Engineer

class User(UserMixin, db.Model):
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
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def role_name(self) -> str:
        return self.role.name if self.role else ""

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

class Client(db.Model):
    __tablename__ = "clients"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    inn_bin = db.Column(db.String(50))
    phone = db.Column(db.String(50))
    email = db.Column(db.String(120))
    address = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Contract(db.Model):
    __tablename__ = "contracts"
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id"), nullable=False)
    number = db.Column(db.String(80), nullable=False)
    start_date = db.Column(db.Date)
    end_date = db.Column(db.Date)
    sla_reaction_min = db.Column(db.Integer)   # minutes
    sla_restore_min = db.Column(db.Integer)    # minutes
    tariff = db.Column(db.String(120))
    status = db.Column(db.String(30), default="ACTIVE")

    client = db.relationship("Client")

class Equipment(db.Model):
    __tablename__ = "equipment"
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id"), nullable=False)
    contract_id = db.Column(db.Integer, db.ForeignKey("contracts.id"))
    model = db.Column(db.String(120))
    serial_no = db.Column(db.String(120))
    location = db.Column(db.String(255))
    status = db.Column(db.String(30), default="IN_SERVICE")

    client = db.relationship("Client")
    contract = db.relationship("Contract")

class ServiceTicket(db.Model):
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

    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    assigned_at = db.Column(db.DateTime)
    started_at = db.Column(db.DateTime)
    closed_at = db.Column(db.DateTime)

    client = db.relationship("Client")
    contract = db.relationship("Contract")
    equipment = db.relationship("Equipment")
    creator = db.relationship("User", foreign_keys=[created_by])
    assignee = db.relationship("User", foreign_keys=[assigned_to])

class ServiceWork(db.Model):
    __tablename__ = "service_works"
    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey("service_tickets.id"), nullable=False)
    engineer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    work_type = db.Column(db.String(50), default="REPAIR")  # REPAIR/MAINTENANCE/DIAG
    labor_minutes = db.Column(db.Integer, default=0)
    start_at = db.Column(db.DateTime, default=datetime.utcnow)
    end_at = db.Column(db.DateTime)
    result = db.Column(db.String(255))

    ticket = db.relationship("ServiceTicket")
    engineer = db.relationship("User")

class Item(db.Model):
    __tablename__ = "items"
    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(80), unique=True, nullable=False)
    name = db.Column(db.String(200), nullable=False)
    uom = db.Column(db.String(20), default="шт")
    min_stock = db.Column(db.Integer, default=0)  # safety stock
    lead_time_days = db.Column(db.Integer, default=7)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Warehouse(db.Model):
    __tablename__ = "warehouses"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)

class InventoryMovement(db.Model):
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
    warehouse = db.relationship("Warehouse")
    ticket = db.relationship("ServiceTicket")

class Supplier(db.Model):
    __tablename__ = "suppliers"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), unique=True, nullable=False)
    contacts = db.Column(db.String(255))

class PurchaseOrder(db.Model):
    __tablename__ = "purchase_orders"
    id = db.Column(db.Integer, primary_key=True)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"), nullable=False)
    order_date = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(20), default="DRAFT")  # DRAFT/SENT/RECEIVED/CANCELED
    planned_budget = db.Column(db.Numeric(12, 2), default=0)
    comment = db.Column(db.String(255))

    supplier = db.relationship("Supplier")

class PurchaseOrderItem(db.Model):
    __tablename__ = "purchase_order_items"
    id = db.Column(db.Integer, primary_key=True)
    po_id = db.Column(db.Integer, db.ForeignKey("purchase_orders.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False)
    qty = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Numeric(12, 2), default=0)
    amount = db.Column(db.Numeric(12, 2), default=0)

    po = db.relationship("PurchaseOrder")
    item = db.relationship("Item")
