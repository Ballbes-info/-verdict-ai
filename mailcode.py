"""Коды из писем для регистрации и сброса пароля.

Код живёт в базе, а не в cookie: cookie лежит у игрока, и попытки по ней не сосчитать.
"""
import os
import secrets
import smtplib
from datetime import datetime, timedelta
from email.message import EmailMessage

from werkzeug.security import check_password_hash, generate_password_hash

from data import db_session
from data.community import MailCode
from guard import too_often

LIFETIME = timedelta(minutes=10)
PAUSE = 120       # секунд между письмами
MAX_TRIES = 5     # после стольких ошибок код сгорает

SUBJECTS = {'register': 'Код подтверждения BinaryClash', 'reset': 'Восстановление пароля BinaryClash'}


def deliver(email, subject, text):
    user, password = os.getenv('GMAIL_USERNAME'), os.getenv('GMAIL_PASSWORD')
    if not user or not password:
        raise RuntimeError('GMAIL_USERNAME / GMAIL_PASSWORD не заданы')
    msg = EmailMessage()
    msg.set_content(text)
    msg['Subject'], msg['From'], msg['To'] = subject, user, email
    with smtplib.SMTP('smtp.gmail.com', 587, timeout=20) as server:
        server.starttls()
        server.login(user, password)
        server.send_message(msg)


def _find(ses, kind, email):
    return ses.query(MailCode).filter(MailCode.kind == kind, MailCode.email == email).first()


def seconds_left(kind, email):
    """Сколько ждать до следующего письма."""
    ses = db_session.create_session()
    row = _find(ses, kind, email)
    ses.close()
    return max(0, PAUSE - int((datetime.utcnow() - row.created_at).total_seconds())) if row else 0


def send_code(kind, email):
    """Отправляет новый код. Ошибку почты пробрасывает: прежний код при этом остаётся."""
    # Без дневного предела код можно подбирать неделями, а чужой ящик завалить письмами
    if too_often(('mail', kind, email), 10, 86400):
        raise RuntimeError('слишком много писем на один адрес за сутки')
    code = f'{secrets.randbelow(10 ** 6):06}'
    deliver(email, SUBJECTS[kind], f'Код подтверждения: {code}\nОн действует 10 минут.')
    ses = db_session.create_session()
    ses.query(MailCode).filter(MailCode.created_at < datetime.utcnow() - LIFETIME).delete()
    row = _find(ses, kind, email)
    if not row:
        row = MailCode(kind=kind, email=email)
        ses.add(row)
    row.code, row.created_at, row.tries = generate_password_hash(code), datetime.utcnow(), 0
    ses.commit()
    ses.close()


def check_code(kind, email, code):
    """ok — верный (и сразу сгорает), wrong — неверный, expired — кода больше нет."""
    ses = db_session.create_session()
    try:
        row = _find(ses, kind, email)
        if not row or datetime.utcnow() - row.created_at > LIFETIME or row.tries >= MAX_TRIES:
            return 'expired'
        # Попытку засчитываем до проверки и прямо в базе: иначе сотня одновременных
        # запросов успела бы проверить сотню кодов
        counted = ses.query(MailCode).filter(MailCode.id == row.id, MailCode.tries < MAX_TRIES).update(
            {'tries': MailCode.tries + 1}, synchronize_session=False)
        ses.commit()
        if not counted:
            return 'expired'
        if check_password_hash(row.code, code or ''):
            ses.delete(row)
            ses.commit()
            return 'ok'
        ses.refresh(row)
        return 'wrong' if row.tries < MAX_TRIES else 'expired'
    finally:
        ses.close()
