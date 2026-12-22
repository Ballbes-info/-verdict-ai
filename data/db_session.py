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

    conn_str = f'sqlite:///{db_file.strip()}?check_same_thread=False'
    print(f"Подключение к базе данных по адресу {conn_str}")

    engine = sa.create_engine(conn_str, echo=False)
    __factory = orm.sessionmaker(bind=engine)

    from . import __all_models

    SqlAlchemyBase.metadata.create_all(engine)
    _add_missing_columns(engine)


def _add_missing_columns(engine):
    """create_all не трогает существующие таблицы, поэтому новые колонки добавляем сами.
    Только добавление: данные старых баз не меняются."""
    inspector = sa.inspect(engine)
    with engine.begin() as connection:
        for table in SqlAlchemyBase.metadata.sorted_tables:
            existing = {column['name'] for column in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name not in existing:
                    kind = column.type.compile(engine.dialect)
                    connection.execute(sa.text(
                        f'ALTER TABLE {table.name} ADD COLUMN {column.name} {kind}'))


def create_session() -> Session:
    global __factory
    return __factory()