from flask import Flask, g, render_template, request, session, redirect, url_for
from data.user import User
import json
import random
import re
from data import db_session
from werkzeug.security import generate_password_hash, check_password_hash
import secrets
import os
import io
import base64
from authlib.integrations.flask_client import OAuth
from PIL import Image
from dotenv import load_dotenv
from collections import Counter
from datetime import datetime, timedelta
from court_config import ALL_COURT_MODELS, COURT_MODELS, PROMPT_VERSIONS
from moderation import check_topic
from data.court_process import CourtProcess, CourtMessage
from ai_client import ModelError
from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError
import court_game
import guard
from account import (ACHIEVEMENTS, POINTS_PER_WIN, PREMIUM_MODES, award, complain, daily_left, enter, is_admin, is_blocked,
                     is_premium, load_user, login_required, purge_deleted, rank_of, settings_of, stats_of)
from data.community import Achievement, Sanction, Scenario
from i18n import js_text, translate_response
from mailcode import check_code, seconds_left, send_code
from pages import pages

load_dotenv()

app = Flask(__name__)
# Без ключа в .env берём случайный: запасной ключ в открытом коде позволил бы подделать вход
app.secret_key = os.getenv('SECRET_KEY') or secrets.token_hex(32)
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024
# Чужой сайт не сможет отправить форму от имени вошедшего игрока
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=30)
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 3600
app.register_blueprint(pages)

oauth = OAuth(app)
google = oauth.register(
    name='google',
    client_id=os.getenv('GOOGLE_CLIENT_ID'),
    client_secret=os.getenv('GOOGLE_CLIENT_SECRET'),
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid email profile'},
)

# На хостинге база лежит на отдельном диске: DB_PATH=/data/blogs.db
db_session.global_init(os.getenv('DB_PATH') or 'db/blogs.db')
purge_deleted()


@app.before_request
def check_user():
    if request.endpoint == 'static':
        return None
    load_user()
    # Заблокированному доступны только объяснение, апелляция и выход
    if g.user and is_blocked(g.user) and request.endpoint not in (
            'pages.blocked', 'pages.appeal', 'pages.set_lang', 'logout'):
        return redirect('/blocked')
    return None


app.after_request(translate_response)
guard.init(app)


@app.route('/healthz')
def healthz():
    """Для хостинга: сайт жив и база отвечает."""
    ses = db_session.create_session()
    try:
        ses.execute(text('SELECT 1'))
    finally:
        ses.close()
    return {'status': 'ok'}


@app.route('/robots.txt')
def robots():
    return app.response_class('User-agent: *\nDisallow: /v/\nDisallow: /classic_court/\nDisallow: /admin\n',
                              mimetype='text/plain')


MAX_PIXELS = 40_000_000


def process_avatar(file_storage):
    # Только обычные форматы: в редких чаще находят дыры
    img = Image.open(file_storage.stream, formats=('JPEG', 'PNG', 'WEBP', 'GIF'))
    # Размер проверяем до распаковки: файл в килобайты может занять гигабайт памяти
    if img.width * img.height > MAX_PIXELS:
        raise ValueError('слишком большая картинка')
    img = img.convert('RGB')

    width, height = img.size
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    img = img.crop((left, top, left + side, top + side))
    img = img.resize((256, 256), Image.LANCZOS)

    buffer = io.BytesIO()
    img.save(buffer, format='JPEG', quality=85)
    encoded = base64.b64encode(buffer.getvalue()).decode('ascii')
    return f'data:image/jpeg;base64,{encoded}'


@app.context_processor
def inject_current_user():
    user = g.get('user')
    prefs = settings_of(user)
    prefs['lang'] = g.get('lang', 'ru')
    return {'current_user': user, 'prefs': prefs, 'js_text': js_text,
            'user_is_admin': bool(user and is_admin(user)),
            'user_is_premium': bool(user and is_premium(user))}


@app.route("/")
def welcome():
    if g.user:
        return redirect('/select_mode')
    if request.args.get('reset_success'):
        return redirect('/login?reset_success=true')
    return render_template("welcome.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect('/select_mode')
    if request.method == "GET":
        return render_template("login.html", reset_success=request.args.get('reset_success'))

    purge_deleted()
    email = request.form.get('email', '').strip()
    # Подбор пароля: с одного адреса и к одному аккаунту с разных адресов
    if guard.too_often(('try', request.remote_addr, email.lower()[:254]), 10, 300) or guard.too_often(
            ('try', email.lower()[:254]), 60, 3600):
        return guard.refuse(429)
    ses = db_session.create_session()
    user = find_user(ses, email)
    ses.close()
    if user and user.password and check_password_hash(user.password, request.form.get('password', '')):
        return enter(user)
    return render_template("login.html", login_error=True, email=email)


@app.route("/logout")
def logout():
    session.clear()
    return redirect('/')


MIN_PASSWORD = 7
# Одна почта без пробелов, запятых и переносов: иначе письмо ушло бы сразу нескольким людям
EMAIL = re.compile(r'[^\s@,;:<>()\[\]\\"]+@[^\s@,;:<>()\[\]\\"]+\.[^\s@,;:<>()\[\]\\"]+')


def find_user(ses, email):
    """Почта без учёта регистра: Name@mail.ru и name@mail.ru — один ящик."""
    return ses.query(User).filter(func.lower(User.email) == email.strip().lower()).first()


def random_nickname(ses):
    with open("nicknames.json", mode='r', encoding='utf-8') as f:
        names = json.load(f)
    while True:
        name = f'{random.choice(names)}{random.randint(1, 1000000000)}'
        if not name_taken(ses, name):
            return name


def name_taken(ses, name, user_id=None):
    return ses.query(User).filter(User.user_name == name, User.id != user_id).first() is not None


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect('/select_mode')
    if request.method == "GET":
        return render_template('register.html', step=1)

    if request.form.get('action') == 'first_step':
        purge_deleted()
        email = request.form.get('email', '').strip().lower()
        name = request.form.get('user_name', '').strip()
        password = request.form.get('pass', '')
        form = {'step': 1, 'email': email, 'user_name': name}

        ses = db_session.create_session()
        user, taken = find_user(ses, email), name_taken(ses, name)
        ses.close()
        if user:
            return render_template('register.html', email_in=1, **form)
        if len(email) > 254 or not EMAIL.fullmatch(email):
            return render_template('register.html', error='Проверьте почту', **form)
        if name and not 3 <= len(name) <= 24:
            return render_template('register.html', error='Никнейм должен быть от 3 до 24 символов', **form)
        if taken:
            return render_template('register.html', error='Этот никнейм уже занят', **form)
        if password != request.form.get('repid_pass') or len(password) < MIN_PASSWORD:
            return render_template('register.html', passw_error=1, **form)

        # Код на эту почту только что ушёл: второе письмо не шлём, прежний код ещё действует
        if not seconds_left('register', email):
            try:
                send_code('register', email)
            except Exception as e:
                app.logger.error(f"Не удалось отправить письмо: {e}")
                return render_template('register.html', mail_error=1, **form)
        session['reg'] = {'email': email, 'name': name, 'password': generate_password_hash(password)}
        return render_template('register.html', step=2, email=email)

    reg = session.get('reg')
    if not reg:
        return render_template('register.html', step=1, error="Сессия истекла")
    result = check_code('register', reg['email'], request.form.get('full_code'))
    if result == 'wrong':
        return render_template('register.html', step=2, code_error=True, email=reg['email'])
    if result == 'expired':
        session.pop('reg')
        return render_template('register.html', step=1, error="Код больше не действует. Начните заново.",
                               email=reg['email'], user_name=reg['name'])

    ses = db_session.create_session()
    try:
        if find_user(ses, reg['email']):
            session.pop('reg')
            return render_template('register.html', step=1, email_in=1)
        # Пока игрок искал письмо, никнейм могли занять
        name = reg['name'] if reg['name'] and not name_taken(ses, reg['name']) else random_nickname(ses)
        user = User(email=reg['email'], user_name=name, password=reg['password'])
        ses.add(user)
        ses.commit()
        return enter(user)
    finally:
        ses.close()


def resend(kind, email):
    if not email:
        return {'error': 'Сессия истекла'}, 400
    wait = seconds_left(kind, email)
    if wait:
        return {'error': f'Подождите {wait} секунд перед повторной отправкой'}, 429
    try:
        send_code(kind, email)
    except Exception as e:
        app.logger.error(f"Не удалось отправить письмо: {e}")
        return {'error': 'Не удалось отправить письмо'}, 500
    return {'success': True}


@app.route("/resend_code", methods=["POST"])
def resend_code():
    return resend('register', session.get('reg', {}).get('email'))


@app.route("/resend_reset_code", methods=["POST"])
def resend_reset_code():
    return resend('reset', session.get('reset_email'))


@app.route("/reset_password", methods=["GET", "POST"])
def reset_password():
    if g.user:
        return redirect('/select_mode')
    if request.method == "GET":
        return render_template('reset_password.html', step=1)

    step = request.form.get('action')
    if step == 'request':
        email = request.form.get('email', '').strip().lower()
        ses = db_session.create_session()
        user = find_user(ses, email)
        ses.close()
        if not user:
            return render_template('reset_password.html', step=1, error="Такой почты у нас нет")
        if not seconds_left('reset', email):
            try:
                send_code('reset', email)
            except Exception as e:
                app.logger.error(f"Не удалось отправить письмо: {e}")
                return render_template('reset_password.html', step=1,
                                       error="Не получилось отправить код. Попробуйте позже.")
        session['reset_email'] = email
        session.pop('reset_ok', None)
        return render_template('reset_password.html', step=2, email=email)

    email = session.get('reset_email')
    if not email:
        return render_template('reset_password.html', step=1, error="Сессия истекла")

    if step == 'verify':
        result = check_code('reset', email, request.form.get('full_code'))
        if result == 'wrong':
            return render_template('reset_password.html', step=2, code_error=True, email=email)
        if result == 'expired':
            return render_template('reset_password.html', step=1, error="Код больше не действует. Начните заново.")
        # Без этой отметки пароль сменить нельзя
        session['reset_ok'] = datetime.now().timestamp()
        return render_template('reset_password.html', step=3)

    if datetime.now().timestamp() - session.get('reset_ok', 0) > 600:
        return render_template('reset_password.html', step=1, error="Сначала подтвердите почту")
    password = request.form.get('password', '')
    if password != request.form.get('confirm_password'):
        return render_template('reset_password.html', step=3, error="Пароли не совпадают")
    if len(password) < MIN_PASSWORD:
        return render_template('reset_password.html', step=3, error="Пароль слишком короткий")
    ses = db_session.create_session()
    user = find_user(ses, email)
    if user:
        user.password = generate_password_hash(password)
        ses.commit()
    ses.close()
    session.pop('reset_email')
    session.pop('reset_ok')
    return redirect('/login?reset_success=true')


@app.route('/auth/google')
def auth_google():
    redirect_uri = url_for('auth_google_callback', _external=True)
    return google.authorize_redirect(redirect_uri)


@app.route('/auth/google/callback')
def auth_google_callback():
    token = google.authorize_access_token()
    user_info = token.get('userinfo')
    # Неподтверждённую почту мог вписать кто угодно, в том числе почту администратора
    if not user_info or not user_info.get('email_verified'):
        return redirect('/')

    purge_deleted()
    google_id = user_info['sub']
    email = user_info['email']

    ses = db_session.create_session()
    user = ses.query(User).filter(User.google_id == google_id).first()

    if not user:
        user = find_user(ses, email)
        if user:
            user.google_id = google_id
        else:
            user = User(email=email, google_id=google_id, user_name=random_nickname(ses))
            ses.add(user)
        ses.commit()
        ses.refresh(user)

    response = enter(user)
    ses.close()
    return response


@app.route('/profile')
@login_required
def profile():
    ses = db_session.create_session()
    mine = lambda table: ses.query(table).filter(table.user_id == g.user.id)
    processes = mine(CourtProcess).order_by(CourtProcess.id.desc()).all()
    unlocked = {a.key for a in mine(Achievement)}
    warnings = mine(Sanction).filter(Sanction.kind == 'warning').order_by(Sanction.id.desc()).all()
    left = daily_left(ses, g.user)
    ses.close()

    # Активность: сколько процессов начато в каждый из последних 28 дней
    today = datetime.utcnow().date()
    per_day = Counter(p.created_at.date() for p in processes if p.created_at)
    days = [today - timedelta(days=n) for n in range(27, -1, -1)]
    return render_template(
        'profile.html',
        modes=court_game.MODES,
        processes=processes,
        stats=stats_of(processes),
        rank=rank_of(stats_of(processes)['rating']),
        achievements=ACHIEVEMENTS,
        unlocked=unlocked,
        warnings=warnings,
        daily_left=left,
        activity=[(d.strftime('%d.%m'), per_day[d]) for d in days],
        profile_user=g.user,
        has_password=bool(g.user.password),
        via_google=bool(g.user.google_id),
        status=request.args.get('status'),
    )


@app.route('/profile/avatar', methods=['POST'])
@login_required
def upload_avatar():
    file = request.files.get('avatar')
    if not file or file.filename == '':
        return redirect('/profile?status=nofile')

    try:
        data_uri = process_avatar(file)
    except Exception:
        return redirect('/profile?status=badimage')

    ses = db_session.create_session()
    user = ses.query(User).filter(User.id == g.user.id).first()
    user.avatar = data_uri
    ses.commit()
    ses.close()
    return redirect('/profile?status=saved')


@app.route('/profile/username', methods=['POST'])
@login_required
def change_username():
    new_name = request.form.get('user_name', '').strip()

    if len(new_name) < 3 or len(new_name) > 24:
        return redirect('/profile?status=name_len')

    ses = db_session.create_session()
    taken = ses.query(User).filter(
        User.user_name == new_name,
        User.id != g.user.id
    ).first()
    if taken:
        ses.close()
        return redirect('/profile?status=name_taken')

    user = ses.query(User).filter(User.id == g.user.id).first()
    user.user_name = new_name
    ses.commit()
    ses.close()
    return redirect('/profile?status=name_saved')


@app.route('/profile/avatar/delete', methods=['POST'])
@login_required
def delete_avatar():
    ses = db_session.create_session()
    user = ses.query(User).filter(User.id == g.user.id).first()
    user.avatar = None
    ses.commit()
    ses.close()
    return redirect('/profile?status=removed')


@app.route('/generate_nickname', methods=['POST'])
@login_required
def generate_nickname():
    ses = db_session.create_session()
    nick_name = random_nickname(ses)
    ses.close()
    return {'nickname': nick_name}


AVATAR_FOLDER = os.path.join('static', 'avatars')


@app.route('/get_avatars')
@login_required
def get_avatars():
    avatars = []
    if os.path.exists(AVATAR_FOLDER):
        for filename in os.listdir(AVATAR_FOLDER):
            if filename.lower().endswith(('.png', '.jpg', '.jpeg', '.gif', '.webp')):
                avatars.append(f'/static/avatars/{filename}')
    return {'avatars': avatars}


@app.route('/profile/avatar/library', methods=['POST'])
@login_required
def set_avatar_from_library():
    avatar_path = request.form.get('avatar_path')
    # Только файлы из самой библиотеки: путь вида ../ сюда не пройдёт
    if avatar_path not in get_avatars()['avatars']:
        return redirect('/profile?status=badavatar')

    ses = db_session.create_session()
    user = ses.query(User).filter(User.id == g.user.id).first()

    if user:
        try:
            full_path = os.path.join('.', avatar_path.lstrip('/'))
            if os.path.exists(full_path):
                img = Image.open(full_path)
                img = img.convert('RGB')

                width, height = img.size
                side = min(width, height)
                left = (width - side) // 2
                top = (height - side) // 2
                img = img.crop((left, top, left + side, top + side))
                img = img.resize((256, 256), Image.LANCZOS)

                buffer = io.BytesIO()
                img.save(buffer, format='JPEG', quality=85)
                encoded = base64.b64encode(buffer.getvalue()).decode('ascii')
                data_uri = f'data:image/jpeg;base64,{encoded}'

                user.avatar = data_uri
                ses.commit()
        except Exception as e:
            app.logger.error(f"Ошибка установки аватара из библиотеки: {e}")

    ses.close()
    return redirect('/profile?status=avatar_saved')


@app.route("/court")
@login_required
def court():
    return redirect('/select_mode')


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/contact")
def contact():
    return render_template("contact.html")


@app.route('/select_mode')
@login_required
def select_mode():
    return render_template('modes.html', premium_modes=PREMIUM_MODES, status=request.args.get('status'))


# Быстрая игра: стороны на разных моделях, чтобы не упереться в один лимит
QUICK_MODELS = {'prosecutor': 'groq/qwen/qwen3.8-27b', 'advocate': 'groq/openai/gpt-oss-20b',
                'judge': 'groq/openai/gpt-oss-120b'}


@app.route('/quick', methods=['POST'])
@login_required
def quick_game():
    """Одна кнопка вместо четырёх экранов: случайное готовое дело и проверенные модели."""
    with open('topics.json', encoding='utf-8') as f:
        case = random.choice(json.load(f)['COMPACT'])
    ses = db_session.create_session()
    try:
        if not daily_left(ses, g.user):
            return redirect('/select_mode?status=limit')
        process = CourtProcess(
            user_id=g.user.id, mode='classic', topic=case['topic'], case_text=case['description'],
            prompt_version='COMPACT', **{f'{role}_model': model for role, model in QUICK_MODELS.items()})
        ses.add(process)
        ses.commit()
        return redirect(f'/classic_court/process/{process.id}')
    finally:
        ses.close()


MODEL_NAMES = {m['id']: m['name'] for m in ALL_COURT_MODELS}
# Вместо модели, когда сторону играет сам игрок
PLAYER = 'player'
ROLES = ('prosecutor', 'advocate', 'judge')


def mode_allowed(mode):
    return mode not in PREMIUM_MODES or is_premium(g.user)


def current_mode():
    mode = session.get('court_mode', 'classic')
    return mode if mode in court_game.MODES and mode_allowed(mode) else 'classic'


def chosen_role(court_data):
    """Роль игрока или None. В режиме player ровно одна сторона занята игроком."""
    sides = [role for role in ('prosecutor', 'advocate') if court_data.get(role) == PLAYER]
    return sides[0] if len(sides) == 1 else None


def models_ready(court_data):
    models = [court_data.get(role) for role in ROLES]
    allowed = {m['id'] for m in COURT_MODELS}   # без отключённых: среди них платные
    if current_mode() == 'player':
        role = chosen_role(court_data)
        return bool(role) and all(court_data.get(r) in allowed for r in ROLES if r != role)
    return all(model in allowed for model in models)


def load_personalities():
    with open('personalities.json', 'r', encoding='utf-8') as f:
        return json.load(f)


@app.route('/classic_court/select_model', methods=["GET", "POST"])
@login_required
def select_models():
    if request.method == "POST":
        chosen = {role: request.form.get(role) for role in ROLES}
        if not models_ready(chosen):
            return redirect('/classic_court/select_model')
        session['classic_court'] = chosen
        return redirect('/classic_court/select_prompt_version')
    # Кнопка «Назад» приходит без режима: оставляем выбранный раньше
    mode = request.args.get('mode')
    if mode in court_game.MODES:
        if not mode_allowed(mode):
            return redirect('/select_mode?status=premium')
        session['court_mode'] = mode
    ses = db_session.create_session()
    left = daily_left(ses, g.user)
    ses.close()
    if not left:
        return redirect('/select_mode?status=limit')
    mode = current_mode()
    names = court_game.DEBATE_NAMES if mode == 'debate' else court_game.ROLE_NAMES
    return render_template('select_models.html', models=COURT_MODELS, mode=mode,
                           roles=[{'key': role, 'name': names[role]} for role in ROLES])


@app.route('/classic_court/select_prompt_version', methods=["GET", "POST"])
@login_required
def select_prompt_version():
    if not models_ready(session.get('classic_court', {})):
        return redirect('/classic_court/select_model')
    personalities = load_personalities()
    if request.method == "POST":
        allowed = {p['id'] for p in personalities if not p.get('premium') or is_premium(g.user)}
        court_data = session['classic_court']
        court_data['prompt_version'] = request.form.get('prompt_version')
        court_data['personalities'] = {
            role: chosen for role in ROLES
            if (chosen := request.form.get(f'{role}_personality')) in allowed}
        session['classic_court'] = court_data
        return redirect('/classic_court/select_topic')

    names = court_game.DEBATE_NAMES if current_mode() == 'debate' else court_game.ROLE_NAMES
    me = chosen_role(session['classic_court'])
    return render_template(
        'select_prompt_version.html',
        versions=PROMPT_VERSIONS,
        personalities=personalities,
        roles=[(role, names[role]) for role in ROLES if role != me],
    )


@app.route('/classic_court/select_topic', methods=["GET", "POST"])
@login_required
def select_topic():
    # Копия: текст дела хранится в базе, в cookie сессии (4 КБ) он не помещается
    court_data = dict(session.get('classic_court', {}))
    if not models_ready(court_data):
        return redirect('/classic_court/select_model')
    prompt_version = court_data.get('prompt_version')
    if prompt_version not in court_game.VERSION_LIMITS:
        prompt_version = 'MEDIUM'
    mode = current_mode()

    if request.method == "POST":
        # maxlength в форме легко обойти, поэтому режем и здесь: модели платят за каждый символ
        if sum(len(value) for _, value in request.form.items(multi=True)) > MAX_CASE:
            return render_template('select_topic.html', mode=mode, scenarios=my_scenarios(),
                                   prompt_version=prompt_version, form=request.form,
                                   topic_error=f'Слишком длинно: не больше {MAX_CASE} символов на всё дело.')
        court_data['topic'] = request.form.get('topic')
        ses = db_session.create_session()
        left = daily_left(ses, g.user)
        ses.close()
        if not left:
            return redirect('/select_mode?status=limit')

        if mode == 'debate':
            full_about_court = f"Тема дебатов: {court_data['topic']}"
            if request.form.get('debate_description', '').strip():
                full_about_court += f". Уточнение: {request.form['debate_description'].strip()[:500]}"
            check = check_topic(full_about_court, 'debate')

        elif prompt_version == 'FULL':
            court_data['full_description'] = request.form.get('full_description')
            court_data['defendant'] = request.form.get('defendant')
            court_data['crime'] = request.form.get('crime')
            court_data['evidence'] = request.form.getlist('evidence[]')
            court_data['witnesses'] = request.form.getlist('witnesses[]')
            court_data['circumstances'] = request.form.get('circumstances')
            full_about_court = f'''Тема дела: {court_data['topic']}, Описание дела: {court_data['full_description']}, 
            Обвиняемый: {court_data['defendant']}, Преступление: {court_data['crime']}, Улики: {court_data['evidence']}, 
            Свидетели: {court_data['witnesses']}, Дополнительные обстоятельства: {court_data['circumstances']}'''
            check = check_topic(full_about_court)

        elif prompt_version == 'MEDIUM':
            court_data['medium_description'] = request.form.get('medium_description')
            court_data['medium_context'] = request.form.get('medium_context')
            full_about_court = f'''Тема дела: {court_data['topic']}, Описание дела: {court_data['medium_description']}, 
            Дополнительный контекст: {court_data['medium_context']}'''
            check = check_topic(full_about_court)

        else:  # COMPACT
            court_data['compact_description'] = request.form.get('compact_description')
            court_data['compact_tags'] = request.form.get('compact_tags')
            full_about_court = f'''Тема дела: {court_data['topic']}, Описание дела: {court_data['compact_description']}, 
                        Теги (необязательно): {court_data['compact_tags']}'''
            check = check_topic(full_about_court)

        allowed, reason, clean_topic = check

        if not allowed:
            complain(g.user.id, reason, full_about_court)
            # Возвращаем форму заполненной и показываем причину отказа
            return render_template(
                'select_topic.html',
                mode=mode,
                scenarios=my_scenarios(),
                prompt_version=prompt_version,
                topic_error=reason,
                form=request.form,
            )

        chars = court_data.get('personalities') or {}
        ses = db_session.create_session()
        process = CourtProcess(
            user_id=g.user.id,
            mode=mode,
            player_role=chosen_role(court_data) if mode == 'player' else None,
            topic=(court_data['topic'] or 'Без названия').strip()[:200],
            # Нейтральная формулировка от фильтра — её подставляем в промпты агентов
            case_text=clean_topic,
            prompt_version=prompt_version,
            **{f'{role}_model': court_data[role] for role in court_game.ROLE_NAMES},
            **{f'{role}_personality': chars.get(role) for role in court_game.ROLE_NAMES},
        )
        ses.add(process)
        ses.commit()
        process_id = process.id
        ses.close()
        return redirect(f'/classic_court/process/{process_id}')

    # Пришли со страницы сценариев: открываем форму уже заполненной
    return render_template(
        'select_topic.html',
        prompt_version=prompt_version,
        mode=mode,
        scenarios=my_scenarios(),
        scenario=find_scenario(session.pop('scenario', None)),
    )


MAX_CASE = 6000


def scenario_data(scenario):
    return {**json.loads(scenario.data), 'topic': scenario.topic, 'id': scenario.id}


def my_scenarios():
    ses = db_session.create_session()
    rows = ses.query(Scenario).filter(Scenario.user_id == g.user.id).order_by(Scenario.id.desc()).all()
    ses.close()
    return [scenario_data(row) for row in rows]


def find_scenario(scenario_id):
    if not scenario_id:
        return None
    ses = db_session.create_session()
    row = ses.query(Scenario).filter(Scenario.id == scenario_id).first()
    ses.close()
    return scenario_data(row) if row and (row.public or row.user_id == g.user.id) else None


@app.route('/generate_topic', methods=['POST'])
@login_required
def generate_topic():
    """Генерирует случайную тему для суда в зависимости от версии промпта"""
    court_data = session.get('classic_court', {})
    prompt_version = court_data.get('prompt_version', 'MEDIUM')

    try:
        with open('topics.json', 'r', encoding='utf-8') as f:
            topics_data = json.load(f)
    except FileNotFoundError:
        return {'error': 'Файл с темами не найден'}, 404
    topics_list = topics_data.get('DEBATE' if current_mode() == 'debate' else prompt_version, [])
    if not topics_list:
        return {'error': 'Нет тем для этой версии'}, 404

    # Выбираем случайную тему
    topic = random.choice(topics_list)

    return {'topic': topic}


def load_process(ses, process_id):
    """Процесс, только если он принадлежит текущему игроку."""
    return ses.query(CourtProcess).filter(
        CourtProcess.id == process_id,
        CourtProcess.user_id == g.user.id,
    ).first()


def process_state(process):
    """Всё, что странице суда нужно знать о ходе процесса."""
    messages = process.messages
    return {
        'mode': process.mode,
        'player_role': process.player_role,
        'names': court_game.names(process),
        'next': court_game.next_step(process, messages),
        'can_ask_judge': court_game.can_ask_judge(process, messages),
        'tokens': court_game.tokens_used(messages),
        'limit': court_game.VERSION_LIMITS[process.prompt_version]['limit'],
        'prediction': process.prediction,
        'winner': process.winner,
        'models': {role: 'Вы' if role == process.player_role
                   else MODEL_NAMES.get(getattr(process, f'{role}_model'), 'Модель снята')
                   for role in court_game.ROLE_NAMES},
        'messages': [{'role': m.role, 'kind': m.kind, 'text': m.text} for m in messages],
    }


@app.route('/classic_court/process/<int:process_id>')
@login_required
def chat_classic_court(process_id):
    ses = db_session.create_session()
    try:
        process = load_process(ses, process_id)
        if not process:
            return redirect('/select_mode')
        return render_template(
            'chat_classic_court.html',
            process=process,
            state=process_state(process),
            models=COURT_MODELS,
            points=POINTS_PER_WIN,
            event_limit=court_game.EVENT_LIMIT,
            speech_limit=court_game.SPEECH_LIMIT,
        )
    finally:
        ses.close()


@app.route('/classic_court/process/<int:process_id>/start', methods=['POST'])
@login_required
def start_process(process_id):
    """Прогноз игрока фиксируется до первой реплики, потом его не поменять."""
    prediction = request.form.get('prediction')
    ses = db_session.create_session()
    try:
        process = load_process(ses, process_id)
        if not process:
            return {'error': 'Процесс не найден'}, 404
        if not process.messages:
            # В своей роли игрок ставит сам на себя
            process.prediction = process.player_role or (
                prediction if prediction in ('prosecutor', 'advocate') else None)
            process.messages.append(CourtMessage(
                position=0, role='judge', kind='opening',
                text=court_game.opening_text(process)))
            ses.commit()
        return process_state(process)
    except IntegrityError:
        ses.rollback()
        return {'error': 'Заседание уже открыто в другой вкладке'}, 409
    finally:
        ses.close()


@app.route('/classic_court/process/<int:process_id>/model', methods=['POST'])
@login_required
def replace_model(process_id):
    """Замена участника, если его модель перестала отвечать."""
    role, model = request.form.get('role'), request.form.get('model')
    if role not in court_game.ROLE_NAMES or model not in {m['id'] for m in COURT_MODELS}:
        return {'error': 'Такую модель назначить нельзя'}, 400
    ses = db_session.create_session()
    try:
        process = load_process(ses, process_id)
        if not process or process.winner or role == process.player_role:
            return {'error': 'Процесс не найден или уже завершён'}, 404
        setattr(process, f'{role}_model', model)
        ses.commit()
        return process_state(process)
    finally:
        ses.close()


@app.route('/classic_court/process/<int:process_id>/step', methods=['POST'])
@login_required
def process_step(process_id):
    with guard.only_one(('step', process_id)) as free:
        if not free:
            return {'error': 'Предыдущий ход ещё не закончился'}, 409
        return make_step(process_id)


def make_step(process_id):
    """Один ход суда. action: next — следующая реплика, judge — спросить судью,
    continue / verdict — ответ игрока на предложение судьи закончить."""
    action = request.form.get('action', 'next')
    ses = db_session.create_session()
    # Объекты должны пережить commit: пока модель думает, транзакцию не держим
    ses.expire_on_commit = False
    try:
        process = load_process(ses, process_id)
        if not process:
            return {'error': 'Процесс не найден'}, 404
        messages = list(process.messages)
        step = court_game.next_step(process, messages)

        if action == 'continue' and step == 'decision':
            messages[-1].propose = False
            ses.commit()
            return process_state(process)
        # Игрок решил не вмешиваться. Вопрос судье заодно пропускает и ход игрока
        if step == 'intervene' and action in ('pass', 'judge'):
            messages[-1].propose = False
            ses.commit()
            if action == 'pass':
                return process_state(process)
            step = court_game.next_step(process, messages)

        if action == 'verdict' and step == 'decision':
            step = 'verdict'
        elif action == 'judge' and court_game.can_ask_judge(process, messages):
            step = 'judge'
        elif action != 'next' or step in (
                'start', 'decision', 'intervene', 'speak', 'done'):
            return {'error': 'Сейчас это действие недоступно'}, 409
        ses.commit()

        propose = False
        winner = None
        role = step if step in ('prosecutor', 'advocate') else 'judge'
        try:
            if step == 'verdict':
                kind = 'verdict'
                text, winner = court_game.make_verdict(process, messages)
            elif step == 'judge':
                kind = 'remark'
                text, propose = court_game.make_remark(process, messages)
            elif step == 'ruling':
                kind = 'ruling'
                text = court_game.make_ruling(process, messages)
            elif step == 'chaos':
                kind = 'event'
                text = court_game.make_chaos(process, messages)
            else:
                kind = 'speech'
                text = court_game.make_speech(process, messages, role)
                # После речи ждём, вмешается ли игрок. В настройках можно оставить вопрос раз в круг
                propose = process.mode == 'intervention' and (
                    role == 'advocate' or settings_of(g.user)['ask'] == 'speech')
        except ModelError as e:
            app.logger.warning(f"Процесс {process_id}, {role}: {e} ({e.__cause__})")
            return {'error': str(e), 'role': role}, 502

        process.messages.append(CourtMessage(
            position=len(messages), role='chaos' if step == 'chaos' else role, kind=kind, text=text,
            tokens=court_game.count_tokens(text), propose=propose))
        if winner:
            process.winner = winner
        ses.commit()
        state = process_state(process)
        if winner:
            state['achievements'] = award(ses, process.user_id)
            ses.commit()
        return state
    except IntegrityError:
        ses.rollback()
        return {'error': 'Процесс уже продвинулся в другой вкладке. Обновите страницу.'}, 409
    finally:
        ses.close()


def player_move(process_id, step, limit, kind):
    """Общая часть вмешательства и речи игрока: проверки, фильтр, запись в стенограмму."""
    text = ' '.join(request.form.get('text', '').split())
    if not text:
        return {'error': 'Напишите хотя бы пару слов'}, 400
    if len(text) > limit:
        return {'error': f'Слишком длинно: не больше {limit} символов'}, 400
    ses = db_session.create_session()
    ses.expire_on_commit = False
    try:
        process = load_process(ses, process_id)
        if not process:
            return {'error': 'Процесс не найден'}, 404
        messages = list(process.messages)
        if court_game.next_step(process, messages) != step:
            return {'error': 'Сейчас не ваш ход'}, 409
        ses.commit()

        # Тот же фильтр, что у темы дела, но мягче к содержанию
        allowed, reason, _ = check_topic(text, 'move')
        if not allowed:
            complain(g.user.id, reason, text, process_id)
            return {'error': reason}, 400

        if kind == 'event':
            messages[-1].propose = False
            message = CourtMessage(role='player', kind='event')
        else:
            message = CourtMessage(role=process.player_role, kind='speech',
                                   tokens=court_game.count_tokens(text))
        message.position, message.text = len(messages), text
        process.messages.append(message)
        ses.commit()
        return process_state(process)
    except IntegrityError:
        ses.rollback()
        return {'error': 'Процесс уже продвинулся в другой вкладке. Обновите страницу.'}, 409
    finally:
        ses.close()


@app.route('/classic_court/process/<int:process_id>/intervene', methods=['POST'])
@login_required
def intervene(process_id):
    """Новое обстоятельство от игрока. Записывается сразу, судья ответит следующим ходом."""
    return player_move(process_id, 'intervene', court_game.EVENT_LIMIT, 'event')


@app.route('/classic_court/process/<int:process_id>/speak', methods=['POST'])
@login_required
def speak(process_id):
    """Речь игрока, который сам играет прокурора или адвоката."""
    return player_move(process_id, 'speak', court_game.SPEECH_LIMIT, 'speech')


if __name__ == "__main__":
    # Перезапуск при правках оставлен, а отладчик Flask выключен: через него выполняют код на сервере.
    # Включить у себя: FLASK_DEBUG=1
    app.config['TEMPLATES_AUTO_RELOAD'] = True
    app.run(debug=os.getenv('FLASK_DEBUG') == '1', use_reloader=True)
