"""Правила аккаунта: кто вошёл, настройки, премиум, блокировки, удаление и достижения."""
import hashlib
import json
import math
import os
from datetime import datetime, timedelta
from functools import wraps

from flask import g, redirect, session

import court_game
from data import db_session
from data.community import Achievement, Appeal, Complaint, Sanction, Scenario, ScenarioVote
from data.court_process import CourtProcess
from data.user import User

# Баллы рейтинга за угаданного победителя или выигранную роль
POINTS_PER_WIN = 10
# Сколько дней удалённый аккаунт можно вернуть
RESTORE_DAYS = 5

# Премиум: больше процессов в день, дополнительные режимы и персонажи
DAILY_LIMIT = {False: 15, True: 60}
PREMIUM_MODES = {'chaos'}
PREMIUM_DAYS = 30
PREMIUM_MAX = 3650

# Звания за очки рейтинга
RANKS = ((0, 'Зритель'), (30, 'Присяжный'), (100, 'Заседатель'), (250, 'Судья'), (500, 'Верховный судья'))

DEFAULT_SETTINGS = {
    'lang': 'ru',
    'theme': 'dark',
    'speed': 'normal',
    'volume': 60,
    'personality': 'none',
    'model': '',
    'ask': 'speech',      # когда предлагать вмешаться: speech — после каждой речи, round — раз в круг
    'autoskip': False,    # пропускать вмешательство через 5 секунд
}
CHOICES = {
    'lang': ('ru', 'en'),
    'theme': ('dark', 'light'),
    'speed': ('slow', 'normal', 'fast', 'instant'),
    'ask': ('speech', 'round'),
}

ACHIEVEMENTS = {
    'first': ('Первое дело', 'Дослушайте процесс до вердикта'),
    'ten': ('Завсегдатай', 'Дослушайте десять процессов'),
    'guess': ('Чутьё', 'Угадайте победителя'),
    'streak': ('Ясновидящий', 'Угадайте три раза подряд'),
    'player': ('Сам себе адвокат', 'Выиграйте дело в роли прокурора или адвоката'),
    'event': ('Рука судьбы', 'Добейтесь, чтобы судья принял вмешательство'),
    'chaos': ('Дитя хаоса', 'Дослушайте хаос-суд'),
    'modes': ('Все залы', 'Сыграйте во всех пяти режимах'),
    'author': ('Сценарист', 'Сохраните свой сценарий'),
    'liked': ('Народное дело', 'Получите пять голосов «за» на своих сценариях'),
}


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not g.user:
            return redirect('/')
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not g.user or not is_admin(g.user):
            return redirect('/')
        return f(*args, **kwargs)
    return decorated


def is_ceo(user):
    """Главный администратор: только он назначает других. Почты заданы в .env: CEO_EMAIL=a@mail.ru,b@mail.ru"""
    emails = {e.strip().lower() for e in os.getenv('CEO_EMAIL', '').split(',') if e.strip()}
    return user.email.lower() in emails


def is_admin(user):
    """Главный или назначенный им в админке."""
    return is_ceo(user) or bool(user.admin)


def is_premium(user):
    return is_admin(user) or bool(user.premium_until and user.premium_until > datetime.utcnow())


def is_blocked(user):
    return bool(user.blocked_until and user.blocked_until > datetime.utcnow())


def settings_of(user):
    saved = json.loads(user.settings) if user and user.settings else {}
    return {**DEFAULT_SETTINGS, **saved}


def daily_left(ses, user):
    """Сколько процессов можно начать сегодня. У администратора предела нет."""
    if is_admin(user):
        return math.inf
    today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    used = ses.query(CourtProcess).filter(
        CourtProcess.user_id == user.id, CourtProcess.created_at >= today).count()
    return max(0, DAILY_LIMIT[is_premium(user)] - used)


def complain(user_id, reason, text, process_id=None):
    """ИИ-фильтр не пропустил текст: администратор увидит жалобу."""
    ses = db_session.create_session()
    ses.add(Complaint(user_id=user_id, process_id=process_id,
                      reason=(reason or 'Без причины')[:300], text=text[:2000]))
    ses.commit()
    ses.close()


def stats_of(processes):
    """Победа — угаданный исход; процессы без прогноза в счёт не идут."""
    bets = [p for p in processes if p.winner and p.prediction]
    wins = sum(p.winner == p.prediction for p in bets)
    return {
        'total': len(processes),
        'wins': wins,
        'losses': len(bets) - wins,
        'percent': round(100 * wins / len(bets)) if bets else 0,
        'rating': wins * POINTS_PER_WIN,
    }


def rank_of(points):
    """Звание, сколько очков до следующего и какая часть пути пройдена (0–100)."""
    level = max(i for i, (need, _) in enumerate(RANKS) if points >= need)
    start, name = RANKS[level]
    if level + 1 == len(RANKS):
        return {'name': name, 'next': None, 'left': 0, 'share': 100}
    goal, following = RANKS[level + 1]
    return {'name': name, 'next': following, 'left': goal - points,
            'share': round(100 * (points - start) / (goal - start))}


def award(ses, user_id):
    """Выдаёт заслуженные достижения и возвращает названия новых. Сохраняет вызывающий."""
    done = ses.query(CourtProcess).filter(
        CourtProcess.user_id == user_id, CourtProcess.winner.isnot(None)
    ).order_by(CourtProcess.id).all()
    hits = [p.winner == p.prediction for p in done if p.prediction]
    scenarios = ses.query(Scenario).filter(Scenario.user_id == user_id).all()
    earned = {
        'first': bool(done),
        'ten': len(done) >= 10,
        'guess': any(p.winner == p.prediction for p in done if p.mode != 'player'),
        'streak': any(all(hits[i:i + 3]) for i in range(len(hits) - 2)),
        'player': any(p.mode == 'player' and p.winner == p.player_role for p in done),
        'event': any(p.mode == 'intervention' and court_game.accepted_events(p.messages) for p in done),
        'chaos': any(p.mode == 'chaos' for p in done),
        'modes': {p.mode for p in done} == set(court_game.MODES),
        'author': bool(scenarios),
        'liked': sum(v.value == 1 for s in scenarios for v in s.votes) >= 5,
    }
    have = {a.key for a in ses.query(Achievement).filter(Achievement.user_id == user_id)}
    fresh = [key for key, ok in earned.items() if ok and key not in have]
    ses.add_all(Achievement(user_id=user_id, key=key) for key in fresh)
    return [ACHIEVEMENTS[key][0] for key in fresh]


def purge_deleted():
    """Стирает аккаунты, у которых вышел срок восстановления."""
    ses = db_session.create_session()
    limit = datetime.utcnow() - timedelta(days=RESTORE_DAYS)
    for user in ses.query(User).filter(User.deleted_at < limit).all():
        # Сначала то, что ссылается на процессы и сценарии
        for table in (Complaint, Appeal, Sanction, Achievement, ScenarioVote):
            ses.query(table).filter(table.user_id == user.id).delete()
        for table in (Scenario, CourtProcess):
            for row in ses.query(table).filter(table.user_id == user.id):
                ses.delete(row)
        ses.delete(user)
    ses.commit()
    ses.close()


def session_mark(user):
    """Отпечаток пароля в cookie: сменился пароль — старые входы на всех устройствах гаснут."""
    return hashlib.sha256(f'{user.id}:{user.password}'.encode()).hexdigest()[:16]


def enter(user):
    """Общий конец входа по паролю и через Google. Возвращает, куда идти дальше."""
    lang = session.get('lang')
    session.clear()
    if lang:
        session['lang'] = lang
    if user.deleted_at:
        session['restore_id'] = user.id
        return redirect('/account/restore')
    session['user_id'] = user.id
    session['mark'] = session_mark(user)
    session.permanent = True
    return redirect('/select_mode')


def load_user():
    """Кладёт игрока в g.user. Удалённых и пропавших разлогинивает."""
    g.user = None
    g.lang = session.get('lang', 'ru')
    if 'user_id' in session:
        ses = db_session.create_session()
        user = ses.query(User).filter(User.id == session['user_id']).first()
        ses.close()
        if user and not user.deleted_at and session.get('mark') == session_mark(user):
            g.user = user
            if user.settings:
                g.lang = settings_of(user)['lang']
        else:
            session.clear()
