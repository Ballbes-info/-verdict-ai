import datetime
import sqlalchemy
from .db_session import SqlAlchemyBase


class User(SqlAlchemyBase):
    __tablename__ = 'users_table'
    id = sqlalchemy.Column(sqlalchemy.Integer, autoincrement=True, primary_key=True)
    email = sqlalchemy.Column(sqlalchemy.String, unique=True, nullable=False)
    password = sqlalchemy.Column(sqlalchemy.String, nullable=True)
    user_name = sqlalchemy.Column(sqlalchemy.String, nullable=False)
    google_id = sqlalchemy.Column(sqlalchemy.String, unique=True, nullable=True)
    avatar = sqlalchemy.Column(sqlalchemy.Text, nullable=True)
    created_at = sqlalchemy.Column(sqlalchemy.DateTime, default=datetime.datetime.utcnow)
    # JSON с настройками, см. account.DEFAULT_SETTINGS
    settings = sqlalchemy.Column(sqlalchemy.Text, nullable=True)
    premium_until = sqlalchemy.Column(sqlalchemy.DateTime, nullable=True)
    blocked_until = sqlalchemy.Column(sqlalchemy.DateTime, nullable=True)
    # Назначен главным администратором из админки
    admin = sqlalchemy.Column(sqlalchemy.Boolean, nullable=True)
    block_reason = sqlalchemy.Column(sqlalchemy.String, nullable=True)
    # Когда игрок удалил аккаунт; ещё 5 дней его можно вернуть
    deleted_at = sqlalchemy.Column(sqlalchemy.DateTime, nullable=True)
