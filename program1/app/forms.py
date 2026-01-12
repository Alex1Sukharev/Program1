from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, TextAreaField, SelectField, IntegerField, SubmitField
from flask_wtf.file import FileField, FileAllowed
from wtforms.validators import DataRequired, Email, Length, Optional, NumberRange

class LoginForm(FlaskForm):
    email = StringField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Пароль", validators=[DataRequired(), Length(min=4)])
    submit = SubmitField("Войти")

class TicketForm(FlaskForm):
    title = StringField("Тема", validators=[DataRequired(), Length(max=200)])
    description = TextAreaField("Описание", validators=[DataRequired(), Length(max=5000)])
    priority = SelectField("Приоритет", choices=[("LOW","Низкий"),("MEDIUM","Средний"),("HIGH","Высокий"),("URGENT","Срочный")])
    status = SelectField("Статус", choices=[("NEW","Новая"),("IN_PROGRESS","В работе"),("DONE","Завершена"),("CANCELED","Отменена")])
    client_id = SelectField("Клиент", coerce=int, validators=[DataRequired()])
    contract_id = SelectField("Договор", coerce=int, validators=[Optional()])
    equipment_id = SelectField("Оборудование", coerce=int, validators=[Optional()])
    assigned_to = SelectField("Исполнитель", coerce=int, validators=[Optional()])
    submit = SubmitField("Сохранить")

class ItemForm(FlaskForm):
    sku = StringField("SKU", validators=[DataRequired(), Length(max=80)])
    name = StringField("Наименование", validators=[DataRequired(), Length(max=200)])
    uom = StringField("Ед. изм.", validators=[DataRequired(), Length(max=20)])
    min_stock = IntegerField("Страховой запас (min)", validators=[DataRequired(), NumberRange(min=0, max=100000)])
    lead_time_days = IntegerField("Срок поставки (дней)", validators=[DataRequired(), NumberRange(min=1, max=365)])
    submit = SubmitField("Сохранить")

class MovementForm(FlaskForm):
    item_id = SelectField("Материал", coerce=int, validators=[DataRequired()])
    movement_type = SelectField("Тип", choices=[("IN","Приход"),("OUT","Расход"),("ADJ","Корректировка")], validators=[DataRequired()])
    qty = IntegerField("Количество", validators=[DataRequired(), NumberRange(min=1, max=100000)])
    comment = StringField("Комментарий", validators=[Optional(), Length(max=255)])
    submit = SubmitField("Провести")


class ImportForm(FlaskForm):
    import_type = SelectField("Тип импорта", choices=[("clients","Клиенты"),("tickets","Заявки")], validators=[DataRequired()])
    file = FileField("Файл (.csv/.xlsx)", validators=[DataRequired(), FileAllowed(["csv","xlsx","xls"], "Только CSV или Excel")])
    submit = SubmitField("Импортировать")

class UserCreateForm(FlaskForm):
    full_name = StringField("ФИО", validators=[DataRequired(), Length(max=120)])
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=120)])
    role = SelectField("Роль", choices=[("Admin","Admin"),("Manager","Manager"),("Engineer","Engineer")], validators=[DataRequired()])
    password = PasswordField("Пароль", validators=[DataRequired(), Length(min=4, max=64)])
    submit = SubmitField("Создать пользователя")

class SimplexForm(FlaskForm):
    # CSV-like inputs
    A = TextAreaField("Матрица A (строки через ;, элементы через пробел/запятую)", validators=[DataRequired(), Length(max=5000)])
    b = StringField("Вектор b (через пробел/запятую)", validators=[DataRequired(), Length(max=2000)])
    c = StringField("Вектор c (через пробел/запятую)", validators=[DataRequired(), Length(max=2000)])
    submit = SubmitField("Решить (симплекс)")
