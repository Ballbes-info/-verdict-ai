"""Всё вокруг суда: сценарии, оценки, достижения, жалобы и санкции."""
import datetime

import sqlalchemy as sa
import sqlalchemy.orm as orm

from .db_session import SqlAlchemyBase


def _user():
    return sa.Column(sa.Integer, sa.ForeignKey('users_table.id'), nullable=False, index=True)


def _now():
    return sa.Column(sa.DateTime, default=datetime.datetime.utcnow)


class Scenario(SqlAlchemyBase):
    """Сохранённое дело. data — JSON с теми же полями, что в topics.json."""
    __tablename__ = 'scenarios_table'
    id = sa.Column(sa.Integer, primary_key=True)
    user_id = _user()
    topic = sa.Column(sa.String, nullable=False)
    data = sa.Column(sa.Text, nullable=False)
    public = sa.Column(sa.Boolean, nullable=False, default=False)
    created_at = _now()
    author = orm.relationship('User')
    votes = orm.relationship('ScenarioVote', cascade='all, delete-orphan')


class ScenarioVote(SqlAlchemyBase):
    __tablename__ = 'scenario_votes_table'
    __table_args__ = (sa.UniqueConstraint('scenario_id', 'user_id'),)
    id = sa.Column(sa.Integer, primary_key=True)
    scenario_id = sa.Column(sa.Integer, sa.ForeignKey('scenarios_table.id'), nullable=False)
    user_id = _user()
    value = sa.Column(sa.Integer, nullable=False)  # 1 или -1


class Achievement(SqlAlchemyBase):
    __tablename__ = 'achievements_table'
    __table_args__ = (sa.UniqueConstraint('user_id', 'key'),)
    id = sa.Column(sa.Integer, primary_key=True)
    user_id = _user()
    key = sa.Column(sa.String, nullable=False)
    created_at = _now()


class Complaint(SqlAlchemyBase):
    """Жалоба от ИИ: фильтр не пропустил текст игрока."""
    __tablename__ = 'complaints_table'
    id = sa.Column(sa.Integer, primary_key=True)
    user_id = _user()
    process_id = sa.Column(sa.Integer, sa.ForeignKey('processes_table.id'), nullable=True)
    reason = sa.Column(sa.String, nullable=False)
    text = sa.Column(sa.Text, nullable=False)
    closed = sa.Column(sa.Boolean, nullable=False, default=False)
    created_at = _now()
    user = orm.relationship('User')


class Appeal(SqlAlchemyBase):
    """Просьба снять блокировку."""
    __tablename__ = 'appeals_table'
    id = sa.Column(sa.Integer, primary_key=True)
    user_id = _user()
    text = sa.Column(sa.Text, nullable=False)
    status = sa.Column(sa.String, nullable=False, default='open')  # open / accepted / rejected
    created_at = _now()
    user = orm.relationship('User')


class Sanction(SqlAlchemyBase):
    """Журнал решений администрации по игроку."""
    __tablename__ = 'sanctions_table'
    id = sa.Column(sa.Integer, primary_key=True)
    user_id = _user()
    kind = sa.Column(sa.String, nullable=False)  # warning / block / unblock / admin / no_admin
    reason = sa.Column(sa.String, nullable=False, default='')
    until = sa.Column(sa.DateTime, nullable=True)
    created_at = _now()


class MailCode(SqlAlchemyBase):
    """Код из письма: регистрация или сброс пароля. Хранится только хэш."""
    __tablename__ = 'mail_codes_table'
    __table_args__ = (sa.UniqueConstraint('kind', 'email'),)
    id = sa.Column(sa.Integer, primary_key=True)
    kind = sa.Column(sa.String, nullable=False)  # register / reset
    email = sa.Column(sa.String, nullable=False)
    code = sa.Column(sa.String, nullable=False)
    created_at = _now()
    tries = sa.Column(sa.Integer, nullable=False, default=0)
