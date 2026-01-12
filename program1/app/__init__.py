from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from dotenv import load_dotenv

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()

def create_app():
    load_dotenv()
    app = Flask(__name__)
    app.config.from_object("config.Config")

    # Если указан относительный SQLite-файл (sqlite:///dss_local.db),
    # сохраняем его в instance/ чтобы можно было просто удалить/пересоздать БД.
    uri = app.config.get("SQLALCHEMY_DATABASE_URI") or ""
    if uri.startswith("sqlite:///") and not uri.startswith("sqlite:////"):
        rel = uri.replace("sqlite:///", "", 1)
        # Если это действительно имя файла без подпапок
        if rel and ("/" not in rel) and ("\\" not in rel):
            import os
            os.makedirs(app.instance_path, exist_ok=True)
            abs_path = os.path.join(app.instance_path, rel)
            app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + abs_path.replace("\\", "/")

    db.init_app(app)
    login_manager.init_app(app)
    # CSRF можно отключить глобально через Config.WTF_CSRF_ENABLED
    if app.config.get("WTF_CSRF_ENABLED", True):
        csrf.init_app(app)

    login_manager.login_view = "auth.login"

    from .routes.auth import bp as auth_bp
    from .routes.main import bp as main_bp
    from .routes.tickets import bp as tickets_bp
    from .routes.inventory import bp as inv_bp
    from .routes.reports import bp as reports_bp
    from .routes.admin import bp as admin_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(tickets_bp, url_prefix="/tickets")
    app.register_blueprint(inv_bp, url_prefix="/inventory")
    app.register_blueprint(reports_bp, url_prefix="/reports")
    app.register_blueprint(admin_bp)

    with app.app_context():
        from . import models  # noqa
        db.create_all()
        from .services.seed import ensure_admin_seed
        ensure_admin_seed()

    return app
