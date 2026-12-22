"""Тесты идут на временной базе и с подставными моделями: ключи и интернет не нужны."""
import os
import re
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
os.environ.update(DB_PATH=os.path.join(tempfile.mkdtemp(), 'test.db'), SECRET_KEY='test', CEO_EMAIL='ceo@example.com',
                  BEHIND_PROXY='0')

import court_game  # noqa: E402
import guard  # noqa: E402
import mailcode  # noqa: E402
import main  # noqa: E402
import pages  # noqa: E402
from data import db_session  # noqa: E402
from data.user import User  # noqa: E402

PASSWORD = 'test-pass-1'


def fake_model(model_id, system, user, *args, **kwargs):
    if 'ПОБЕДИТЕЛЬ:' in system:
        side = 'ПРОТИВ' if 'ПРОТИВ»' in system else 'АДВОКАТ'
        return f'ПОБЕДИТЕЛЬ: {side}\nОбвинение не назвало хозяина сосиски.'
    if 'РЕШЕНИЕ: ПРИНЯТЬ' in system:
        return 'РЕШЕНИЕ: ПРИНЯТЬ\nЭто меняет дело.'
    if 'РЕШЕНИЕ:' in system:
        return 'РЕШЕНИЕ: ЗАВЕРШИТЬ\nУ защиты довод сильнее.'
    if 'генератор хаоса' in system:
        return 'Произошло событие (уровень: заметное):\nВ зал вошёл повар с чеком.'
    return 'Соседка видела кота с сосиской. Где он её взял, она не видела.'


def fake_filter(text, kind='case'):
    return (False, 'Тема слишком странная.', '') if 'ОТКАЗ' in text else (True, '', text)


@pytest.fixture(autouse=True)
def outside_world(monkeypatch):
    monkeypatch.setattr(court_game, 'ask_model', fake_model)
    monkeypatch.setattr(main, 'check_topic', fake_filter)
    monkeypatch.setattr(pages, 'check_topic', fake_filter)
    guard._hits.clear()


@pytest.fixture
def mailbox(monkeypatch):
    """Коды из писем вместо настоящей отправки."""
    codes = []
    monkeypatch.setattr(mailcode, 'deliver', lambda email, subject, text: codes.append(re.search(r'\d{6}', text)[0]))
    return codes


@pytest.fixture
def guest():
    return main.app.test_client()


@pytest.fixture
def join():
    """join('имя') заводит игрока и возвращает вошедший клиент."""
    def enter(name):
        ses = db_session.create_session()
        email = f'{name}@example.com'
        if not ses.query(User).filter(User.email == email).first():
            ses.add(User(email=email, user_name=name, password=main.generate_password_hash(PASSWORD)))
            ses.commit()
        ses.close()
        client = main.app.test_client()
        assert client.post('/login', data={'email': email, 'password': PASSWORD}).location == '/select_mode'
        return client
    return enter
