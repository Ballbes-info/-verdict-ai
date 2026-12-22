import datetime
import sqlalchemy
import sqlalchemy.orm as orm
from .db_session import SqlAlchemyBase


class CourtProcess(SqlAlchemyBase):
    __tablename__ = 'processes_table'
    id = sqlalchemy.Column(sqlalchemy.Integer, autoincrement=True, primary_key=True)
    user_id = sqlalchemy.Column(sqlalchemy.Integer, sqlalchemy.ForeignKey('users_table.id'),
                                nullable=False, index=True)
    mode = sqlalchemy.Column(sqlalchemy.String, nullable=False, default='classic')
    topic = sqlalchemy.Column(sqlalchemy.String, nullable=False)
    case_text = sqlalchemy.Column(sqlalchemy.Text, nullable=False)
    prompt_version = sqlalchemy.Column(sqlalchemy.String, nullable=False)
    prosecutor_model = sqlalchemy.Column(sqlalchemy.String, nullable=False)
    advocate_model = sqlalchemy.Column(sqlalchemy.String, nullable=False)
    judge_model = sqlalchemy.Column(sqlalchemy.String, nullable=False)
    prosecutor_personality = sqlalchemy.Column(sqlalchemy.String, nullable=True)
    advocate_personality = sqlalchemy.Column(sqlalchemy.String, nullable=True)
    judge_personality = sqlalchemy.Column(sqlalchemy.String, nullable=True)
    # Кем играет сам игрок в режиме player: prosecutor / advocate
    player_role = sqlalchemy.Column(sqlalchemy.String, nullable=True)
    # Кого игрок назвал победителем до начала: prosecutor / advocate / None
    prediction = sqlalchemy.Column(sqlalchemy.String, nullable=True)
    # Кто победил; None — процесс ещё идёт
    winner = sqlalchemy.Column(sqlalchemy.String, nullable=True)
    # Случайный ключ ссылки «поделиться»; None — дело видит только игрок
    share_key = sqlalchemy.Column(sqlalchemy.String, nullable=True)
    created_at = sqlalchemy.Column(sqlalchemy.DateTime, default=datetime.datetime.utcnow)

    messages = orm.relationship('CourtMessage', order_by='CourtMessage.position',
                                cascade='all, delete-orphan')


class CourtMessage(SqlAlchemyBase):
    __tablename__ = 'process_messages_table'
    # Две одновременные вкладки не смогут записать реплику на одно и то же место
    __table_args__ = (sqlalchemy.UniqueConstraint('process_id', 'position'),)
    id = sqlalchemy.Column(sqlalchemy.Integer, autoincrement=True, primary_key=True)
    process_id = sqlalchemy.Column(sqlalchemy.Integer, sqlalchemy.ForeignKey('processes_table.id'),
                                   nullable=False)
    position = sqlalchemy.Column(sqlalchemy.Integer, nullable=False)
    role = sqlalchemy.Column(sqlalchemy.String, nullable=False)  # prosecutor / advocate / judge / player / chaos
    kind = sqlalchemy.Column(sqlalchemy.String, nullable=False)  # opening / speech / remark / event / ruling / verdict
    text = sqlalchemy.Column(sqlalchemy.Text, nullable=False)
    tokens = sqlalchemy.Column(sqlalchemy.Integer, nullable=False, default=0)
    # Ждём ответа игрока: у судьи это предложение закончить, у речи — вопрос, вмешается ли он
    propose = sqlalchemy.Column(sqlalchemy.Boolean, nullable=False, default=False)
