# DSS / ИСПУР (прототип для МСБ)

Веб-приложение: учет заявок, контроль SLA, склад, прогноз расходников (ROP), KPI и отчеты.
Стек: Flask + SQLAlchemy. База по умолчанию локальная SQLite (быстрый старт), но поддерживается SQLite (по умолчанию)

## 1) Быстрый старт (без PostgreSQL)
1. Установите Python 3.10+
2. В папке проекта:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate   # Windows
   # source .venv/bin/activate # Linux/Mac
   pip install -r requirements.txt
   ```
3. Создайте `.env` (можно скопировать `.env.example`).
   По умолчанию стоит:
   `DATABASE_URL=sqlite:///dss_local.db`
4. Запуск:
   ```bash
   python run.py
   ```
5. Откройте в браузере:
   http://127.0.0.1:5000

### Демо-логины (создаются автоматически при первом запуске)
- admin@example.com / admin1234
- manager@example.com / manager1234
- eng1@example.com / engineer1234

## 2) Запуск с PostgreSQL (локально)
1. Установите PostgreSQL (рекомендуется версия 18.x или 17.x).
2. Создайте базу:
   ```sql
   CREATE DATABASE dss_db;
   ```
3. В `.env` укажите:
   ```
   DATABASE_URL=postgresql+psycopg://postgres:password@localhost:5432/dss_db
   ```
4. Запустите приложение:
   ```bash
   python run.py
   ```
Таблицы создаются автоматически при первом запуске.

## 3) Что есть в прототипе
- Заявки: статусы NEW / IN_PROGRESS / DONE / CANCELED.
- SLA отчет: расчет времени реакции и решения, подсветка просрочек.
- Склад: материалы, движения IN/OUT/ADJ.
- Прогноз и ROP: автоматический расчет точек заказа и рекомендаций.
- KPI: по сотрудникам за период (последние 30 дней по умолчанию).
- Роли (RBAC): Admin/Manager/Engineer. Инженер не может менять критичные поля заявки.

## 4) Скриншоты для диссертации
Для 3 главы можно снять:
- /dashboard (панель управления)
- /tickets (список заявок)
- /reports/sla (SLA + подсветка)
- /inventory (склад + ROP)
- /reports/forecast (прогноз/рекомендации)
- /reports/kpi (KPI)


## Новые возможности
- Администрирование: импорт клиентов/заявок из CSV/Excel, управление пользователями.
- Аналитика: тренды заявок и нарушений SLA (графики), отчет по загрузке инженеров.
- Оптимизация: симплекс-метод (учебный модуль) для задач ЛП.
