from datetime import datetime, timedelta, date
import random

from .. import db
from ..models import (
    Role, User,
    Client, Contract, Equipment,
    ServiceTicket, ServiceWork,
    Item, Warehouse, InventoryMovement,
    Supplier, PurchaseOrder, PurchaseOrderItem
)


def ensure_admin_seed():
    """Создает роли/пользователей и демо-данные при первом запуске.
    Важно: НЕ делать import моделей внутри функции, чтобы избежать UnboundLocalError.
    """

    # 1) Роли
    for r in ("Admin", "Manager", "Engineer"):
        if not Role.query.filter_by(name=r).first():
            db.session.add(Role(name=r))
    db.session.commit()

    # 2) Пользователи (демо)
    if User.query.count() == 0:
        admin_role = Role.query.filter_by(name="Admin").first()
        mgr_role = Role.query.filter_by(name="Manager").first()
        eng_role = Role.query.filter_by(name="Engineer").first()

        admin = User(full_name="Администратор", email="admin@example.com", role_id=admin_role.id)
        admin.set_password("admin1234")

        mgr = User(full_name="Менеджер", email="manager@example.com", role_id=mgr_role.id)
        mgr.set_password("manager1234")

        eng1 = User(full_name="Инженер 1", email="eng1@example.com", role_id=eng_role.id)
        eng1.set_password("engineer1234")

        eng2 = User(full_name="Инженер 2", email="eng2@example.com", role_id=eng_role.id)
        eng2.set_password("engineer1234")

        db.session.add_all([admin, mgr, eng1, eng2])
        db.session.commit()

    # 3) Клиенты/договоры/оборудование (демо)
    if Client.query.count() == 0:
        c1 = Client(
            name="ТОО «Elcom-Service» (демо)",
            inn_bin="123456789012",
            phone="+7 700 000 00 00",
            email="info@demo.kz",
            address="Караганда"
        )
        c2 = Client(
            name="ООО «Офис партнёр» (демо)",
            inn_bin="7700000000",
            phone="+7 900 000 00 00",
            email="info@demo.ru",
            address="Россия"
        )
        db.session.add_all([c1, c2])
        db.session.commit()

        ct1 = Contract(
            client_id=c1.id,
            number="KZ-001",
            start_date=date.today() - timedelta(days=120),
            end_date=date.today() + timedelta(days=365),
            sla_reaction_min=60,
            sla_restore_min=480,
            tariff="Сервис+расходники",
            status="ACTIVE"
        )
        ct2 = Contract(
            client_id=c2.id,
            number="RU-101",
            start_date=date.today() - timedelta(days=120),
            end_date=date.today() + timedelta(days=365),
            sla_reaction_min=90,
            sla_restore_min=720,
            tariff="Сервис по заявкам",
            status="ACTIVE"
        )
        db.session.add_all([ct1, ct2])
        db.session.commit()

        eq1 = Equipment(
            client_id=c1.id,
            contract_id=ct1.id,
            model="Kyocera TASKalfa 2553ci",
            serial_no="KYC-001",
            location="Офис 1",
            status="IN_SERVICE"
        )
        eq2 = Equipment(
            client_id=c2.id,
            contract_id=ct2.id,
            model="Canon iR-ADV C3530",
            serial_no="CAN-101",
            location="Офис 2",
            status="IN_SERVICE"
        )
        db.session.add_all([eq1, eq2])
        db.session.commit()

    # 4) Склад
    if Warehouse.query.count() == 0:
        wh = Warehouse(name="Основной склад")
        db.session.add(wh)
        db.session.commit()

    # 5) Номенклатура + движения (демо)
    # Важно: отрицательные остатки на складе нелогичны, поэтому демо-данные
    # формируем так, чтобы суммарный OUT никогда не превышал суммарный IN.
    if Item.query.count() == 0:
        items = [
            Item(sku="PAPER-A4", name="Бумага A4 80г", uom="пач", min_stock=20, lead_time_days=5),
            Item(sku="TN-KY-001", name="Тонер (Kyocera, черный)", uom="шт", min_stock=5, lead_time_days=7),
            Item(sku="TN-KY-002", name="Тонер (Kyocera, голубой)", uom="шт", min_stock=3, lead_time_days=7),
            Item(sku="TN-KY-003", name="Тонер (Kyocera, пурпурный)", uom="шт", min_stock=3, lead_time_days=7),
            Item(sku="TN-KY-004", name="Тонер (Kyocera, желтый)", uom="шт", min_stock=3, lead_time_days=7),
            Item(sku="DR-CN-010", name="Драм-картридж (Canon)", uom="шт", min_stock=2, lead_time_days=14),
            Item(sku="FUSER-001", name="Печь (узел термозакрепления)", uom="шт", min_stock=1, lead_time_days=21),
            Item(sku="ROLLER-001", name="Ролик подачи", uom="шт", min_stock=4, lead_time_days=10),
            Item(sku="CLEAN-001", name="Набор для чистки", uom="шт", min_stock=6, lead_time_days=5),
            Item(sku="STAPLE-001", name="Скобы для степлера", uom="кор", min_stock=10, lead_time_days=5),
        ]
        db.session.add_all(items)
        db.session.commit()

        wh = Warehouse.query.first()

        # стартовые остатки (достаточные для симуляции расхода)
        start_qty = {
            "PAPER-A4": 500,
            "TN-KY-001": 50,
            "TN-KY-002": 30,
            "TN-KY-003": 30,
            "TN-KY-004": 30,
            "DR-CN-010": 10,
            "FUSER-001": 2,
            "ROLLER-001": 10,
            "CLEAN-001": 20,
            "STAPLE-001": 200,
        }

        for it in items:
            db.session.add(InventoryMovement(
                item_id=it.id,
                warehouse_id=wh.id,
                movement_type="IN",
                qty=int(start_qty.get(it.sku, 10)),
                comment="Стартовый остаток (демо)"
            ))
        db.session.commit()

        # симуляция расхода за последние 30 дней (для прогноза/ROP)
        now = datetime.utcnow()
        for day_back in range(30, 0, -1):
            d = now - timedelta(days=day_back)

            # бумага расходуется чаще
            db.session.add(InventoryMovement(
                item_id=next(i.id for i in items if i.sku == "PAPER-A4"),
                warehouse_id=wh.id,
                movement_type="OUT",
                qty=8,
                movement_at=d,
                comment="Расход бумаги (демо)"
            ))

            # черный тонер ~ раз в 5 дней
            if day_back % 5 == 0:
                db.session.add(InventoryMovement(
                    item_id=next(i.id for i in items if i.sku == "TN-KY-001"),
                    warehouse_id=wh.id,
                    movement_type="OUT",
                    qty=1,
                    movement_at=d,
                    comment="Расход тонера (демо)"
                ))

            # цветные тонеры реже
            if day_back % 10 == 0:
                for sku in ["TN-KY-002", "TN-KY-003", "TN-KY-004"]:
                    db.session.add(InventoryMovement(
                        item_id=next(i.id for i in items if i.sku == sku),
                        warehouse_id=wh.id,
                        movement_type="OUT",
                        qty=1,
                        movement_at=d,
                        comment="Расход тонера (демо)"
                    ))

            # драм раз в 12 дней
            if day_back % 12 == 0:
                db.session.add(InventoryMovement(
                    item_id=next(i.id for i in items if i.sku == "DR-CN-010"),
                    warehouse_id=wh.id,
                    movement_type="OUT",
                    qty=1,
                    movement_at=d,
                    comment="Расход (демо)"
                ))

            # ролики/набор чистки эпизодически
            if day_back % 15 == 0:
                db.session.add(InventoryMovement(
                    item_id=next(i.id for i in items if i.sku == "ROLLER-001"),
                    warehouse_id=wh.id,
                    movement_type="OUT",
                    qty=1,
                    movement_at=d,
                    comment="Расход (демо)"
                ))
                db.session.add(InventoryMovement(
                    item_id=next(i.id for i in items if i.sku == "CLEAN-001"),
                    warehouse_id=wh.id,
                    movement_type="OUT",
                    qty=1,
                    movement_at=d,
                    comment="Расход (демо)"
                ))

        db.session.commit()

    # 6) Заявки + работы (демо)
    if ServiceTicket.query.count() == 0:
        mgr = User.query.filter_by(email="manager@example.com").first()
        eng1 = User.query.filter_by(email="eng1@example.com").first()
        eng2 = User.query.filter_by(email="eng2@example.com").first()

        cl1 = Client.query.filter(Client.name.like("%Elcom%")).first()
        cl2 = Client.query.filter(Client.name.like("%Офис%")).first()

        ct1 = Contract.query.filter_by(client_id=cl1.id).first()
        ct2 = Contract.query.filter_by(client_id=cl2.id).first()

        eq1 = Equipment.query.filter_by(client_id=cl1.id).first()
        eq2 = Equipment.query.filter_by(client_id=cl2.id).first()

        t1 = ServiceTicket(
            title="Полосы при печати",
            description="На отпечатках видны полосы. Требуется диагностика и замена расходника.",
            priority="HIGH",
            status="IN_PROGRESS",
            client_id=cl1.id,
            contract_id=ct1.id,
            equipment_id=eq1.id,
            created_by=mgr.id,
            assigned_to=eng1.id,
            created_at=datetime.utcnow() - timedelta(hours=6),
            assigned_at=datetime.utcnow() - timedelta(hours=5, minutes=20),
            started_at=datetime.utcnow() - timedelta(hours=5),
        )

        t2 = ServiceTicket(
            title="Замена тонера",
            description="Требуется замена тонера и профилактика.",
            priority="MEDIUM",
            status="DONE",
            client_id=cl2.id,
            contract_id=ct2.id,
            equipment_id=eq2.id,
            created_by=mgr.id,
            assigned_to=eng2.id,
            created_at=datetime.utcnow() - timedelta(days=2, hours=3),
            assigned_at=datetime.utcnow() - timedelta(days=2, hours=2, minutes=10),
            started_at=datetime.utcnow() - timedelta(days=2, hours=2),
            closed_at=datetime.utcnow() - timedelta(days=2, minutes=10),
        )

        db.session.add_all([t1, t2])
        db.session.commit()

        w = ServiceWork(
            ticket_id=t2.id,
            engineer_id=eng2.id,
            work_type="MAINTENANCE",
            labor_minutes=75,
            start_at=t2.started_at,
            end_at=t2.closed_at,
            result="Замена тонера, тестовая печать ОК"
        )
        db.session.add(w)
        db.session.commit()

    # 7) Расширенный набор данных (для отчётов, симплекса и демонстрации)
    ensure_extended_demo_data()


def ensure_extended_demo_data(target_tickets: int = 70, target_items: int = 10):
    """Дозаполняет базу демо-данными, если их мало.

    Зачем:
      - KPI/Тренды/Отчёты должны иметь достаточно записей;
      - Прогноз/ROP должен опираться на историю расхода;
      - Симплекс-оптимизация должна работать на реалистичном наборе номенклатуры.

    Функция безопасна: если данных достаточно, ничего не делает.
    """

    # --- сотрудники ---
    mgr = User.query.filter_by(email="manager@example.com").first()
    engineers = User.query.join(Role).filter(Role.name == "Engineer").all()
    if not mgr or not engineers:
        return

    # --- клиенты/договоры/оборудование ---
    clients = Client.query.all()
    contracts = Contract.query.all()
    equipment = Equipment.query.all()
    if not clients or not contracts or not equipment:
        return

    # --- склад/номенклатура ---
    wh = Warehouse.query.first()
    if not wh:
        return

    if Item.query.count() < target_items:
        extra = [
            Item(sku="TN-KY-002", name="Тонер (Kyocera, голубой)", uom="шт", min_stock=3, lead_time_days=7),
            Item(sku="TN-KY-003", name="Тонер (Kyocera, пурпурный)", uom="шт", min_stock=3, lead_time_days=7),
            Item(sku="TN-KY-004", name="Тонер (Kyocera, желтый)", uom="шт", min_stock=3, lead_time_days=7),
            Item(sku="FUSER-001", name="Печь (узел термозакрепления)", uom="шт", min_stock=1, lead_time_days=21),
            Item(sku="ROLLER-001", name="Ролик подачи", uom="шт", min_stock=4, lead_time_days=10),
            Item(sku="CLEAN-001", name="Набор для чистки", uom="шт", min_stock=6, lead_time_days=5),
            Item(sku="STAPLE-001", name="Скобы для степлера", uom="кор", min_stock=10, lead_time_days=5),
        ]
        db.session.add_all(extra)
        db.session.commit()

        # стартовый приход
        for it in extra:
            qty = 2 if it.min_stock <= 2 else it.min_stock * 2
            db.session.add(InventoryMovement(
                item_id=it.id,
                warehouse_id=wh.id,
                movement_type="IN",
                qty=qty,
                comment="Стартовый остаток (расширение демо)"
            ))
        db.session.commit()

    # симуляция расхода за последние 60 дней (чтобы отчёты/прогнозы были богаты)
    items = Item.query.all()
    now = datetime.utcnow()
    existing_movements = InventoryMovement.query.filter(InventoryMovement.comment.like("%Расход (демо)%")).count()
    if existing_movements < 200:
        # Трекер остатков, чтобы расход никогда не уводил склад в минус.
        # Если остатка не хватает — сначала добавляем небольшое пополнение (IN).
        stock = {}
        for it in items:
            in_sum = db.session.query(db.func.coalesce(db.func.sum(InventoryMovement.qty), 0)).filter_by(
                item_id=it.id, warehouse_id=wh.id, movement_type="IN"
            ).scalar()
            out_sum = db.session.query(db.func.coalesce(db.func.sum(InventoryMovement.qty), 0)).filter_by(
                item_id=it.id, warehouse_id=wh.id, movement_type="OUT"
            ).scalar()
            stock[it.id] = float(in_sum or 0) - float(out_sum or 0)

        for day_back in range(60, 0, -1):
            d = now - timedelta(days=day_back)
            for it in items:
                # Частота расхода зависит от типа номенклатуры
                if "Бумага" in it.name:
                    qty = random.randint(1, 3)
                elif "Тонер" in it.name and day_back % 3 == 0:
                    qty = 1
                elif "Драм" in it.name and day_back % 12 == 0:
                    qty = 1
                elif "Ролик" in it.name and day_back % 15 == 0:
                    qty = 1
                elif "Печь" in it.name and day_back % 45 == 0:
                    qty = 1
                else:
                    continue

                # гарантируем неотрицательность
                if stock.get(it.id, 0) < qty:
                    topup = max(qty, int(it.min_stock or 1) * 2)
                    db.session.add(InventoryMovement(
                        item_id=it.id,
                        warehouse_id=wh.id,
                        movement_type="IN",
                        qty=topup,
                        movement_at=d - timedelta(hours=1),
                        comment="Пополнение (демо, защита от минуса)"
                    ))
                    stock[it.id] = stock.get(it.id, 0) + topup

                db.session.add(InventoryMovement(
                    item_id=it.id,
                    warehouse_id=wh.id,
                    movement_type="OUT",
                    qty=qty,
                    movement_at=d,
                    comment="Расход (демо, расширение)"
                ))
                stock[it.id] = stock.get(it.id, 0) - qty
        db.session.commit()

    # --- поставщики и закупки (для цен в симплексе/отчётах) ---
    if Supplier.query.count() == 0:
        # В модели Supplier в прототипе есть только поле name.
        db.session.add_all([
            Supplier(name="ТОО «Расходники KZ»"),
            Supplier(name="ООО «Картридж-Снаб»"),
        ])
        db.session.commit()

    # создаём несколько полученных заказов, чтобы в базе появились цены
    if PurchaseOrder.query.count() == 0:
        suppliers = Supplier.query.all()
        for i in range(3):
            po = PurchaseOrder(
                supplier_id=random.choice(suppliers).id,
                order_date=datetime.utcnow() - timedelta(days=40 - i * 15),
                status="RECEIVED",
                planned_budget=0,
                comment="Демо-закупка расходников"
            )
            db.session.add(po)
            db.session.flush()

            total = 0
            for it in random.sample(items, k=min(5, len(items))):
                qty = random.randint(1, max(2, it.min_stock))
                # базовая цена по типу
                if "Бумага" in it.name:
                    price = random.uniform(1200, 1800)
                elif "Тонер" in it.name:
                    price = random.uniform(9000, 15000)
                elif "Драм" in it.name:
                    price = random.uniform(25000, 45000)
                elif "Ролик" in it.name:
                    price = random.uniform(3000, 7000)
                else:
                    price = random.uniform(8000, 20000)

                amount = qty * price
                total += amount
                db.session.add(PurchaseOrderItem(po_id=po.id, item_id=it.id, qty=qty, price=price, amount=amount))

            po.planned_budget = total
        db.session.commit()

    # --- заявки ---
    if ServiceTicket.query.count() < target_tickets:
        priorities = ["LOW", "MEDIUM", "HIGH"]
        titles = [
            "Полосы при печати",
            "Не захватывает бумагу",
            "Ошибки сканера",
            "Профилактика МФУ",
            "Замена тонера",
            "Замена ролика подачи",
            "Ошибка термоблока",
            "Смазывание текста",
        ]
        descriptions = [
            "Требуется диагностика, проверка узлов и при необходимости замена расходников.",
            "Поступило обращение от пользователя. Нужна проверка ошибок и тестовая печать.",
            "Проблема повторяется периодически. Важно устранить первопричину и зафиксировать результат.",
        ]

        # создаём заявки за последние 45 дней
        for _ in range(target_tickets - ServiceTicket.query.count()):
            cl = random.choice(clients)
            ct = Contract.query.filter_by(client_id=cl.id).first() or random.choice(contracts)
            eq = Equipment.query.filter_by(client_id=cl.id).first() or random.choice(equipment)
            pr = random.choice(priorities)
            title = random.choice(titles)
            desc = random.choice(descriptions)

            created_at = now - timedelta(days=random.randint(0, 45), hours=random.randint(0, 23), minutes=random.randint(0, 59))

            # случайно решаем: закрытая или в работе
            is_closed = random.random() < 0.6
            assigned = random.choice(engineers)
            # реакция: 10..180 минут
            reaction_min = random.randint(10, 180)
            assigned_at = created_at + timedelta(minutes=reaction_min)
            started_at = assigned_at + timedelta(minutes=random.randint(0, 60))
            # решение: 30..600 минут
            restore_min = random.randint(30, 600)
            closed_at = started_at + timedelta(minutes=restore_min) if is_closed else None
            status = "DONE" if is_closed else random.choice(["NEW", "IN_PROGRESS"])

            t = ServiceTicket(
                title=title,
                description=desc,
                priority=pr,
                status=status,
                client_id=cl.id,
                contract_id=ct.id,
                equipment_id=eq.id,
                created_by=mgr.id,
                assigned_to=assigned.id if status != "NEW" else None,
                created_at=created_at,
                assigned_at=assigned_at if status != "NEW" else None,
                started_at=started_at if status == "IN_PROGRESS" or status == "DONE" else None,
                closed_at=closed_at,
            )
            db.session.add(t)
            db.session.flush()

            # работы по закрытым
            if is_closed:
                labor = max(15, int(restore_min * random.uniform(0.6, 1.0)))
                db.session.add(ServiceWork(
                    ticket_id=t.id,
                    engineer_id=assigned.id,
                    work_type=random.choice(["DIAG", "REPAIR", "MAINTENANCE"]),
                    labor_minutes=labor,
                    start_at=started_at,
                    end_at=closed_at,
                    result="Работы выполнены, устройство протестировано."
                ))

        db.session.commit()
