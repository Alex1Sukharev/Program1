import os

class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///dss_local.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # По запросу: полностью отключаем CSRF-защиту (учебный прототип/локальная демонстрация).
    # Важно: не использовать так в боевой среде.
    WTF_CSRF_ENABLED = False
    WTF_CSRF_CHECK_DEFAULT = False

    # SLA defaults (могут переопределяться на уровне договора)
    DEFAULT_SLA_REACTION_MIN = int(os.getenv("DEFAULT_SLA_REACTION_MIN", "60"))
    DEFAULT_SLA_RESTORE_MIN = int(os.getenv("DEFAULT_SLA_RESTORE_MIN", "480"))
