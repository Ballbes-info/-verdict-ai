"""Страницы вокруг суда: настройки, сценарии, рейтинг, экспорт, удаление аккаунта, админка."""
import json
import re
import secrets
from datetime import datetime, timedelta
from urllib.parse import quote

from flask import Blueprint, Response, abort, g, redirect, render_template, request, session, url_for
from sqlalchemy.orm import joinedload, selectinload
from werkzeug.security import check_password_hash

import court_game
from account import (CHOICES, DEFAULT_SETTINGS, PREMIUM_DAYS, PREMIUM_MAX, RESTORE_DAYS, award, admin_required, complain, enter,
                     is_admin, is_blocked, is_ceo, is_premium, login_required, purge_deleted, rank_of, settings_of, stats_of)
from court_config import ALL_COURT_MODELS, COURT_MODELS
from data import db_session
from data.community import Appeal, Complaint, Sanction, Scenario, ScenarioVote
from data.court_process import CourtProcess
from data.user import User
from moderation import UNCHECKED, check_topic

pages = Blueprint('pages', __name__)
FOREVER = datetime(9999, 1, 1)


@pages.route('/lang/<lang>')
def set_lang(lang):
    """Язык из подвала: гостю в cookie, игроку в настройки."""
    if lang in CHOICES['lang']:
        session['lang'] = lang
        if g.user:
            save_settings({**settings_of(g.user), 'lang': lang})
    # Возвращаем на ту же страницу, но только внутри сайта
    back = request.args.get('back', '/')
    # Браузер выбрасывает табуляцию, и «/<tab>/evil.com» стал бы чужим сайтом
    inside = re.fullmatch(r'/(?![/\\])[^\s\\\x00-\x1f]*', back)
    return redirect(back if inside else '/')


# ---------- Настройки ----------

def save_settings(values):
    ses = db_session.create_session()
    ses.query(User).filter(User.id == g.user.id).first().settings = json.dumps(values)
    ses.commit()
    ses.close()


@pages.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    with open('personalities.json', encoding='utf-8') as f:
        personalities = json.load(f)
    if request.method == 'POST':
        form = request.form
        values = {key: form.get(key) if form.get(key) in options else DEFAULT_SETTINGS[key]
                  for key, options in CHOICES.items()}
        volume = form.get('volume', '')[:3]
        values['volume'] = min(100, int(volume)) if volume.isdecimal() else DEFAULT_SETTINGS['volume']
        values['autoskip'] = form.get('autoskip') == 'on'
        values['model'] = form.get('model') if form.get('model') in {m['id'] for m in COURT_MODELS} else ''
        allowed = {p['id'] for p in personalities if not p.get('premium') or is_premium(g.user)}
        values['personality'] = form.get('personality') if form.get('personality') in allowed else 'none'
        save_settings(values)
        session['lang'] = values['lang']
        return redirect('/settings?saved=1')
    return render_template('settings.html', personalities=personalities, models=COURT_MODELS,
                           saved=request.args.get('saved'), restore_days=RESTORE_DAYS,
                           error=request.args.get('error'))


# ---------- Удаление аккаунта ----------

@pages.route('/account/delete', methods=['POST'])
@login_required
def delete_account():
    """Подтверждение: пароль, а если входили только через Google, то никнейм."""
    answer = request.form.get('confirm', '')
    ok = check_password_hash(g.user.password, answer) if g.user.password else answer == g.user.user_name
    if not ok:
        return redirect('/settings?error=confirm#delete')
    ses = db_session.create_session()
    ses.query(User).filter(User.id == g.user.id).first().deleted_at = datetime.utcnow()
    ses.commit()
    ses.close()
    session.clear()
    return render_template('account.html', page='deleted', days=RESTORE_DAYS)


@pages.route('/account/restore', methods=['GET', 'POST'])
def restore_account():
    ses = db_session.create_session()
    try:
        user = ses.query(User).filter(User.id == session.get('restore_id')).first()
        if not user or not user.deleted_at:
            return redirect('/')
        if request.method == 'POST':
            user.deleted_at = None
            ses.commit()
            return enter(user)
        return render_template('account.html', page='restore',
                               until=user.deleted_at + timedelta(days=RESTORE_DAYS))
    finally:
        ses.close()


# ---------- Блокировка и апелляция ----------

@pages.route('/blocked')
@login_required
def blocked():
    if not is_blocked(g.user):
        return redirect('/select_mode')
    ses = db_session.create_session()
    last = ses.query(Appeal).filter(Appeal.user_id == g.user.id).order_by(Appeal.id.desc()).first()
    ses.close()
    return render_template('account.html', page='blocked', appeal=last,
                           forever=g.user.blocked_until >= FOREVER)


@pages.route('/appeal', methods=['POST'])
@login_required
def appeal():
    text = request.form.get('text', '').strip()[:1000]
    ses = db_session.create_session()
    waiting = ses.query(Appeal).filter(Appeal.user_id == g.user.id, Appeal.status == 'open').first()
    if text and not waiting and is_blocked(g.user):
        ses.add(Appeal(user_id=g.user.id, text=text))
        ses.commit()
    ses.close()
    return redirect('/blocked')


# ---------- Сценарии ----------

LIMITS = {'description': 1000, 'defendant': 200, 'crime': 200, 'circumstances': 300}


@pages.route('/scenarios')
@login_required
def scenarios():
    ses = db_session.create_session()
    query = ses.query(Scenario).options(joinedload(Scenario.author), selectinload(Scenario.votes))
    mine = query.filter(Scenario.user_id == g.user.id).order_by(Scenario.id.desc()).all()
    public = query.join(User).filter(Scenario.public, User.deleted_at.is_(None)).all()
    ses.close()

    def card(s):
        return {'id': s.id, 'topic': s.topic, 'text': json.loads(s.data).get('description', ''),
                'author': s.author.user_name, 'mine': s.user_id == g.user.id, 'public': s.public,
                'score': sum(v.value for v in s.votes),
                'my_vote': next((v.value for v in s.votes if v.user_id == g.user.id), 0)}
    return render_template('scenarios.html', mine=[card(s) for s in mine],
                           public=sorted(map(card, public), key=lambda c: (-c['score'], -c['id'])),
                           status=request.args.get('status'))


@pages.route('/scenarios/save', methods=['POST'])
@login_required
def save_scenario():
    """Сохраняет дело из формы. Поля те же, что в topics.json."""
    raw = request.get_json(silent=True) or {}
    topic = str(raw.get('topic') or '').strip()[:200]
    if not topic:
        return {'error': 'Сначала дайте делу название'}, 400
    data = {key: str(raw.get(key) or '').strip()[:size] for key, size in LIMITS.items()}
    for key in ('evidence', 'witnesses'):
        items = raw.get(key) if isinstance(raw.get(key), list) else []
        data[key] = [str(item).strip()[:200] for item in items[:20] if str(item).strip()]
    ses = db_session.create_session()
    if not is_admin(g.user) and ses.query(Scenario).filter(Scenario.user_id == g.user.id).count() >= 100:
        ses.close()
        return {'error': 'У вас уже сто сценариев. Удалите лишние'}, 400
    ses.add(Scenario(user_id=g.user.id, topic=topic, data=json.dumps(data, ensure_ascii=False)))
    ses.flush()
    fresh = award(ses, g.user.id)
    ses.commit()
    ses.close()
    return {'success': True, 'achievements': fresh}


@pages.route('/scenarios/<int:scenario_id>/<action>', methods=['POST'])
@login_required
def scenario_action(scenario_id, action):
    ses = db_session.create_session()
    try:
        row = ses.query(Scenario).filter(Scenario.id == scenario_id).first()
        mine = bool(row and row.user_id == g.user.id)
        if not row or not (mine or row.public):
            return redirect('/scenarios')
        if action == 'play':
            session['scenario'] = row.id
            return redirect('/select_mode?status=scenario')
        if action in ('up', 'down') and not mine:
            value = 1 if action == 'up' else -1
            vote = next((v for v in row.votes if v.user_id == g.user.id), None)
            if vote and vote.value == value:
                row.votes.remove(vote)      # повторное нажатие снимает голос
            elif vote:
                vote.value = value
            else:
                row.votes.append(ScenarioVote(user_id=g.user.id, value=value))
            ses.flush()
            award(ses, row.user_id)
        elif action == 'delete' and (mine or is_admin(g.user)):
            ses.delete(row)
        elif action == 'hide' and mine:
            row.public = False
        elif action == 'publish' and mine:
            # Черновик видит только автор, а общий сценарий проверяем
            data = json.loads(row.data)
            text = '. '.join([row.topic, *(str(v) for v in data.values() if v)])
            allowed, reason, _ = check_topic(text, 'debate')
            if not allowed:
                complain(g.user.id, reason, text)
                return redirect('/scenarios?status=rejected')
            # Оба фильтра молчат: своё дело судить можно, а показывать всем непроверенное нельзя
            if reason == UNCHECKED:
                return redirect('/scenarios?status=unchecked')
            row.public = True
        ses.commit()
    finally:
        ses.close()
    return redirect('/scenarios')


# ---------- Рейтинг ----------

def model_elo(processes):
    """ELO моделей: каждый законченный спор двух разных моделей считается партией."""
    elo, games = {}, {}
    for p in processes:
        a, b = p.prosecutor_model, p.advocate_model
        if a == b or 'player' in (a, b):
            continue
        ra, rb = elo.get(a, 1000), elo.get(b, 1000)
        expected = 1 / (1 + 10 ** ((rb - ra) / 400))
        delta = 32 * ((p.winner == 'prosecutor') - expected)
        elo[a], elo[b] = ra + delta, rb - delta
        for m in (a, b):
            games[m] = games.get(m, 0) + 1
    config = {m['id']: m for m in ALL_COURT_MODELS}
    return [{'name': config[m]['name'], 'service': config[m]['service'], 'elo': round(value), 'games': games[m]}
            for m, value in sorted(elo.items(), key=lambda item: -item[1]) if m in config]


@pages.route('/rating')
@login_required
def rating():
    ses = db_session.create_session()
    done = ses.query(CourtProcess).filter(CourtProcess.winner.isnot(None)).order_by(CourtProcess.id).all()
    users = {u.id: u for u in ses.query(User).filter(User.deleted_at.is_(None)) if not is_blocked(u)}
    ses.close()
    by_user = {}
    for p in done:
        by_user.setdefault(p.user_id, []).append(p)
    players = [{'id': uid, 'name': users[uid].user_name, 'avatar': users[uid].avatar,
                'rank': rank_of(stats_of(items)['rating'])['name'], **stats_of(items)}
               for uid, items in by_user.items() if uid in users]
    players.sort(key=lambda p: (-p['rating'], -p['percent'], p['id']))
    for place, p in enumerate(players, 1):
        p['place'] = place
    me = next((p for p in players if p['id'] == g.user.id), None)
    return render_template('rating.html', players=players[:50], me=me, models=model_elo(done))


# ---------- Экспорт ----------

@pages.route('/classic_court/process/<int:process_id>/export')
@login_required
def export(process_id):
    ses = db_session.create_session()
    try:
        p = ses.query(CourtProcess).filter(CourtProcess.id == process_id).first()
        if not p or (p.user_id != g.user.id and not is_admin(g.user)):
            return redirect('/profile')
        models = {m['id']: f"{m['name']} ({m['service']})" for m in ALL_COURT_MODELS}
        names = {**court_game.names(p), 'player': 'Вмешательство игрока', 'chaos': 'Событие'}
        lines = [p.topic, court_game.MODES.get(p.mode, p.mode), p.created_at.strftime('%d.%m.%Y'), '',
                 'МАТЕРИАЛЫ ДЕЛА', p.case_text, '', 'УЧАСТНИКИ']
        for role in ('prosecutor', 'advocate', 'judge'):
            model = 'игрок' if role == p.player_role else models.get(getattr(p, f'{role}_model'), 'модель снята')
            lines.append(f'{names[role]}: {model}')
        lines += ['', 'СТЕНОГРАММА']
        for m in p.messages:
            lines += [f"{'Вердикт' if m.kind == 'verdict' else names[m.role]}: {m.text}", '']
        lines.append(f'Победитель: {names[p.winner].lower()}' if p.winner else 'Процесс не закончен')
    finally:
        ses.close()
    # BOM нужен, чтобы Блокнот и Word точно узнали кодировку
    return Response('\ufeff' + '\r\n'.join(lines), mimetype='text/plain', headers={
        'Content-Disposition': f"attachment; filename=verdict-{process_id}.txt; "
                               f"filename*=UTF-8''{quote(p.topic[:60])}.txt"})


# ---------- Запись суда без входа ----------

HALLS = {'debate': 'debate', 'chaos': 'chaos'}


@pages.route('/demo')
def demo():
    with open('demo.json', encoding='utf-8') as f:
        return render_template('replay.html', case=json.load(f), hall='hall', demo=True)


@pages.route('/privacy')
def privacy():
    return render_template('privacy.html')


@pages.route('/classic_court/process/<int:process_id>/share', methods=['POST'])
@login_required
def share(process_id):
    """Открывает законченное дело по ссылке (on=1) или закрывает его."""
    ses = db_session.create_session()
    try:
        p = ses.query(CourtProcess).filter(CourtProcess.id == process_id,
                                           CourtProcess.user_id == g.user.id).first()
        if not p or not p.winner:
            return {'error': 'Поделиться можно только законченным делом'}, 404
        if request.form.get('on') != '1':
            p.share_key = None
        elif not p.share_key:
            p.share_key = secrets.token_urlsafe(12)
        ses.commit()
        return {'url': url_for('pages.shared', key=p.share_key, _external=True) if p.share_key else None}
    finally:
        ses.close()


@pages.route('/v/<key>')
def shared(key):
    ses = db_session.create_session()
    try:
        row = ses.query(CourtProcess, User).join(User, User.id == CourtProcess.user_id).filter(
            CourtProcess.share_key == key).first()
        # Дела заблокированных и удалённых игроков по ссылке не открываются
        if not row or row[1].deleted_at or is_blocked(row[1]):
            abort(404)
        p = row[0]
        models = {m['id']: m['name'] for m in ALL_COURT_MODELS}
        case = {
            'topic': p.topic, 'mode': p.mode, 'case_text': p.case_text, 'winner': p.winner,
            'names': court_game.names(p),
            'models': {role: 'Игрок' if role == p.player_role
                       else models.get(getattr(p, f'{role}_model'), 'Модель снята')
                       for role in court_game.ROLE_NAMES},
            'messages': [{'role': m.role, 'kind': m.kind, 'text': m.text} for m in p.messages],
        }
    finally:
        ses.close()
    return render_template('replay.html', case=case, hall=HALLS.get(case['mode'], 'hall'), demo=False)


# ---------- Админка ----------

@pages.route('/admin')
@admin_required
def admin():
    purge_deleted()
    query = request.args.get('q', '').strip()
    ses = db_session.create_session()
    users = ses.query(User)
    if query:
        users = users.filter(User.user_name.contains(query, autoescape=True)
                             | User.email.contains(query, autoescape=True))
    users = users.order_by(User.id.desc()).limit(50).all()
    complaints = ses.query(Complaint).options(joinedload(Complaint.user)).filter(
        ~Complaint.closed).order_by(Complaint.id.desc()).limit(100).all()
    appeals = ses.query(Appeal).options(joinedload(Appeal.user)).filter(
        Appeal.status == 'open').order_by(Appeal.id).all()
    counts = {'users': ses.query(User).count(), 'processes': ses.query(CourtProcess).count()}
    games = ses.query(CourtProcess, User.user_name).join(User, User.id == CourtProcess.user_id).order_by(
        CourtProcess.id.desc()).limit(20).all()
    blocked = ses.query(User).filter(User.blocked_until > datetime.utcnow()).order_by(User.blocked_until).all()
    admins = [u for u in ses.query(User).order_by(User.id) if is_admin(u)]
    history = {}
    for row in ses.query(Sanction).filter(Sanction.user_id.in_([u.id for u in users])).order_by(Sanction.id.desc()):
        history.setdefault(row.user_id, []).append(row)
    ses.close()
    return render_template('admin.html', users=users, blocked=blocked, status=request.args.get('status'),
                           premium_days=PREMIUM_DAYS, premium_max=PREMIUM_MAX, complaints=complaints, appeals=appeals,
                           games=games, modes=court_game.MODES, q=query,
                           counts=counts, history=history, is_blocked=is_blocked, is_premium=is_premium,
                           is_ceo=is_ceo, boss=is_ceo(g.user), admins=admins, forever=FOREVER)


@pages.route('/admin/user/<int:user_id>', methods=['POST'])
@admin_required
def admin_user(user_id):
    action, reason = request.form.get('action'), request.form.get('reason', '').strip()[:300]
    ses = db_session.create_session()
    user = ses.query(User).filter(User.id == user_id).first()
    boss = is_ceo(g.user)
    # Главного не трогает никто, а назначенных администраторов — только главный
    if user and not is_ceo(user) and (boss or not user.admin):
        if action == 'warning':
            ses.add(Sanction(user_id=user.id, kind='warning', reason=reason or 'Нарушение правил'))
        elif action == 'block':
            days = request.form.get('days', '')
            until = datetime.utcnow() + timedelta(days=int(days)) if days in ('1', '7', '30') else FOREVER
            user.blocked_until, user.block_reason = until, reason or 'Нарушение правил'
            user.admin = False   # иначе после разблокировки права вернулись бы сами
            ses.add(Sanction(user_id=user.id, kind='block', reason=user.block_reason, until=until))
        elif action == 'unblock':
            unblock(ses, user, reason)
        elif action == 'premium':
            # Срок считается от сегодня и заменяет прежний: так его можно и продлить, и сократить
            days = request.form.get('days', '')[:5]
            if days.isdecimal() and 1 <= int(days) <= PREMIUM_MAX:
                user.premium_until = datetime.utcnow() + timedelta(days=int(days))
            else:
                action = 'days'
        elif action == 'no_premium':
            user.premium_until = None
        elif action in ('admin', 'no_admin') and boss and not is_blocked(user) and not user.deleted_at:
            user.admin = action == 'admin'
            ses.add(Sanction(user_id=user.id, kind=action, reason=''))
        elif action in ('admin', 'no_admin'):
            action = 'denied'
        ses.commit()
    else:
        action = 'denied'
    ses.close()
    place = f'user-{user_id}' if action != 'unblock' else 'users'
    return redirect(f"/admin?q={quote(request.form.get('q', ''))}&status={quote(action or '')}#{place}")


def unblock(ses, user, reason=''):
    user.blocked_until = user.block_reason = None
    ses.add(Sanction(user_id=user.id, kind='unblock', reason=reason))
    for row in ses.query(Appeal).filter(Appeal.user_id == user.id, Appeal.status == 'open'):
        row.status = 'accepted'


@pages.route('/admin/appeal/<int:appeal_id>', methods=['POST'])
@admin_required
def admin_appeal(appeal_id):
    ses = db_session.create_session()
    row = ses.query(Appeal).filter(Appeal.id == appeal_id, Appeal.status == 'open').first()
    if row and request.form.get('action') == 'accept':
        unblock(ses, row.user, 'Апелляция принята')
    elif row:
        row.status = 'rejected'
    ses.commit()
    ses.close()
    return redirect('/admin#appeals')


@pages.route('/admin/complaint/<int:complaint_id>', methods=['POST'])
@admin_required
def admin_complaint(complaint_id):
    ses = db_session.create_session()
    row = ses.query(Complaint).filter(Complaint.id == complaint_id).first()
    if row:
        row.closed = True
        ses.commit()
    ses.close()
    return redirect('/admin#complaints')


@pages.route('/admin/process/<int:process_id>')
@admin_required
def admin_process(process_id):
    """Чужая игра только для чтения."""
    ses = db_session.create_session()
    try:
        p = ses.query(CourtProcess).filter(CourtProcess.id == process_id).first()
        if not p:
            return redirect('/admin')
        owner = ses.query(User).filter(User.id == p.user_id).first()
        return render_template('admin_process.html', p=p, owner=owner, messages=list(p.messages),
                               names={**court_game.names(p), 'player': 'Игрок', 'chaos': 'Событие'})
    finally:
        ses.close()
