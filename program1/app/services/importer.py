from __future__ import annotations

import io
from typing import Dict, Any, List, Tuple, Optional

import pandas as pd

from .. import db
from ..models import Client, Contract, Equipment, ServiceTicket, User


class ImportErrorUser(Exception):
    pass


def _read_table(file_bytes: bytes, filename: str) -> pd.DataFrame:
    """Read CSV or Excel into DataFrame. Accepts utf-8 and cp1251 for CSV."""
    lower = filename.lower()
    bio = io.BytesIO(file_bytes)
    if lower.endswith(".xlsx") or lower.endswith(".xls"):
        try:
            return pd.read_excel(bio)
        except Exception as e:
            raise ImportErrorUser(f"Не удалось прочитать Excel: {e}")
    elif lower.endswith(".csv"):
        # try common encodings
        for enc in ("utf-8-sig", "utf-8", "cp1251"):
            try:
                bio.seek(0)
                return pd.read_csv(bio, encoding=enc)
            except Exception:
                pass
        raise ImportErrorUser("Не удалось прочитать CSV (проверьте кодировку UTF-8).")
    else:
        raise ImportErrorUser("Поддерживаются только .csv, .xlsx, .xls")


def import_clients(file_bytes: bytes, filename: str) -> Tuple[int, List[str]]:
    """
    Columns (required): name
    Optional: inn_bin, phone, email, address
    """
    df = _read_table(file_bytes, filename)
    df.columns = [str(c).strip().lower() for c in df.columns]

    if "name" not in df.columns:
        raise ImportErrorUser("Для импорта клиентов нужен столбец: name")

    created = 0
    warnings: List[str] = []
    for idx, row in df.iterrows():
        name = str(row.get("name", "")).strip()
        if not name or name.lower() == "nan":
            warnings.append(f"Строка {idx+2}: пустое имя — пропущено")
            continue

        inn = str(row.get("inn_bin", "")).strip()
        phone = str(row.get("phone", "")).strip()
        email = str(row.get("email", "")).strip()
        address = str(row.get("address", "")).strip()

        # try find existing by inn_bin then by name
        q = None
        if inn and inn.lower() != "nan":
            q = Client.query.filter_by(inn_bin=inn).first()
        if not q:
            q = Client.query.filter_by(name=name).first()

        if q:
            # update sparse fields if provided
            if inn and inn.lower() != "nan":
                q.inn_bin = inn
            if phone and phone.lower() != "nan":
                q.phone = phone
            if email and email.lower() != "nan":
                q.email = email
            if address and address.lower() != "nan":
                q.address = address
        else:
            db.session.add(Client(
                name=name,
                inn_bin=(inn if inn and inn.lower() != "nan" else None),
                phone=(phone if phone and phone.lower() != "nan" else None),
                email=(email if email and email.lower() != "nan" else None),
                address=(address if address and address.lower() != "nan" else None),
            ))
            created += 1

    db.session.commit()
    return created, warnings


def import_tickets(file_bytes: bytes, filename: str, created_by_user_id: int) -> Tuple[int, List[str]]:
    """
    Columns (required): title, description, client_name
    Optional: priority, status, contract_number, equipment_serial, assigned_to_email
    """
    df = _read_table(file_bytes, filename)
    df.columns = [str(c).strip().lower() for c in df.columns]

    for col in ("title", "description", "client_name"):
        if col not in df.columns:
            raise ImportErrorUser(f"Для импорта заявок нужен столбец: {col}")

    created = 0
    warnings: List[str] = []

    for idx, row in df.iterrows():
        title = str(row.get("title", "")).strip()
        description = str(row.get("description", "")).strip()
        client_name = str(row.get("client_name", "")).strip()

        if not title or title.lower() == "nan":
            warnings.append(f"Строка {idx+2}: пустой title — пропущено")
            continue
        if not description or description.lower() == "nan":
            warnings.append(f"Строка {idx+2}: пустой description — пропущено")
            continue
        if not client_name or client_name.lower() == "nan":
            warnings.append(f"Строка {idx+2}: пустой client_name — пропущено")
            continue

        priority = str(row.get("priority", "MEDIUM")).strip().upper()
        status = str(row.get("status", "NEW")).strip().upper()

        if priority not in ("LOW", "MEDIUM", "HIGH", "URGENT"):
            priority = "MEDIUM"
        if status not in ("NEW", "IN_PROGRESS", "DONE", "CANCELED"):
            status = "NEW"

        contract_number = str(row.get("contract_number", "")).strip()
        equipment_serial = str(row.get("equipment_serial", "")).strip()
        assigned_email = str(row.get("assigned_to_email", "")).strip().lower()

        client = Client.query.filter_by(name=client_name).first()
        if not client:
            client = Client(name=client_name)
            db.session.add(client)
            db.session.flush()

        contract_id = None
        if contract_number and contract_number.lower() != "nan":
            contract = Contract.query.filter_by(client_id=client.id, number=contract_number).first()
            if contract:
                contract_id = contract.id

        equipment_id = None
        if equipment_serial and equipment_serial.lower() != "nan":
            eq = Equipment.query.filter_by(client_id=client.id, serial_no=equipment_serial).first()
            if eq:
                equipment_id = eq.id

        assigned_to = None
        if assigned_email and assigned_email != "nan":
            u = User.query.filter_by(email=assigned_email).first()
            if u:
                assigned_to = u.id
            else:
                warnings.append(f"Строка {idx+2}: assigned_to_email={assigned_email} не найден — заявка без исполнителя")

        t = ServiceTicket(
            title=title,
            description=description,
            priority=priority,
            status=status,
            client_id=client.id,
            contract_id=contract_id,
            equipment_id=equipment_id,
            created_by=created_by_user_id,
            assigned_to=assigned_to,
        )
        db.session.add(t)
        created += 1

    db.session.commit()
    return created, warnings


def sample_clients_csv() -> str:
    return "name,inn_bin,phone,email,address\nООО Пример,1234567890,+7 700 000 00 00,info@example.com,Город\n"


def sample_tickets_csv() -> str:
    return "title,description,client_name,priority,status,contract_number,equipment_serial,assigned_to_email\n" \
           "Не печатает,Принтер не печатает,ООО Пример,HIGH,NEW,KZ-001,KYC-001,eng1@example.com\n"
