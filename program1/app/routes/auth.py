from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, current_user
from ..forms import LoginForm
from ..models import User

bp = Blueprint("auth", __name__)

@bp.get("/login")
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    form = LoginForm()
    return render_template("auth/login.html", form=form)

@bp.post("/login")
def login_post():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.lower().strip()).first()
        if user and user.check_password(form.password.data) and user.is_active:
            login_user(user)
            return redirect(url_for("main.dashboard"))
        flash("Неверный email/пароль или пользователь отключен.", "danger")
    return render_template("auth/login.html", form=form)

@bp.get("/logout")
def logout():
    logout_user()
    return redirect(url_for("auth.login"))
