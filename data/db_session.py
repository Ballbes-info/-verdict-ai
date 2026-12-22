import os

import sqlalchemy as sa
import sqlalchemy.orm as orm
from sqlalchemy.orm import Session

SqlAlchemyBase = orm.declarative_base()

__factory = None


def global_init(db_file):
    global __factory

    if __factory:
        return

    if not db_file or not db_file.strip():
        raise Exception("Необходимо указать файл базы данных.")

    # База не хранится в репозитории, поэтому в свежей копии проекта папки ещё нет
    os.makedirs(os.path.dirname(db_file.strip()) or '.', exist_ok=True)
    conn_str = f'sqlite:///{db_file.strip()}?check_same_thread=False'

    engine = sa.create_engine(conn_str, echo=False, connect_args={'timeout': 20})
    __factory = orm.sessionmaker(bind=engine)

    from . import __all_models

    try:
        SqlAlchemyBase.metadata.create_all(engine)
    except sa.exc.OperationalError as e:
        if 'already exists' not in str(e):
            raise
        SqlAlchemyBase.metadata.create_all(engine)
    _add_missing_columns(engine)


def _add_missing_columns(engine):
    """create_all не трогает существующие таблицы, поэтому новые колонки добавляем сами.
    Только добавление: данные старых баз не меняются."""
    inspector = sa.inspect(engine)
    for table in SqlAlchemyBase.metadata.sorted_tables:
        existing = {column['name'] for column in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in existing:
                continue
            kind = column.type.compile(engine.dialect)
            try:
                with engine.begin() as connection:
                    connection.execute(sa.text(f'ALTER TABLE {table.name} ADD COLUMN {column.name} {kind}'))
            except sa.exc.OperationalError as e:
                # Две копии сайта запустились разом, и вторая успела раньше
                if 'duplicate column' not in str(e):
                    raise


def create_session() -> Session:
    global __factory
    return __factory()
