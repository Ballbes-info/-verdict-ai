from flask import Flask, render_template, request, session, redirect, url_for
from functools import wraps
from data.user import User
import json
import random
from data import db_session
from werkzeug.security import generate_password_hash, check_password_hash
import secrets
import smtplib
import os
import io
import base64
from email.message import EmailMessage
from authlib.integrations.flask_client import OAuth
from PIL import Image
from dotenv import load_dotenv
from datetime import datetime
from court_config import ALL_COURT_MODELS, COURT_MODELS, CLASSIC_COURT_ROLES, PROMPT_VERSIONS
from moderation import check_topic
from data.court_process import CourtProcess, CourtMessage
from ai_client import ModelError
from sqlalchemy.exc import IntegrityError
import court_game

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY',
                           'dev-secret-cgggggggg   dsfasfasdfasdfasdfasdfsdfsfsdfsdfasdfdfasdfsdfsdfsdfshange-me')
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024

oauth = OAuth(app)
google = oauth.register(
    name='google',
    client_id=os.getenv('GOOGLE_CLIENT_ID'),
    client_secret=os.getenv('GOOGLE_CLIENT_SECRET'),
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid email profile'},
)

db_session.global_init('db/blogs.db')


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect('/')
        return f(*args, **kwargs)

    return decorated


def set_user_session(user):
    session['user_id'] = user.id
    session['email'] = user.email
    session['user_name'] = user.user_name


def process_avatar(file_storage):
    img = Image.open(file_storage.stream)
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
    if 'user_id' not in session:
        return {'current_user': None}
    ses = db_session.create_session()
    user = ses.query(User).filter(User.id == session['user_id']).first()
    ses.close()
    return {'current_user': user}


@app.route("/", methods=["POST", "GET"])
def welcome():
    if 'user_id' in session:
        return redirect('/select_mode')

    if request.method == "POST":
        ses = db_session.create_session()
        email = request.form.get('email', '').strip()
        user = ses.query(User).filter(User.email == email).first()
        ses.close()

        if user:
            passw = user.password
            if passw and check_password_hash(passw, request.form.get('password')):
                set_user_session(user)
                return redirect('/select_mode')

        return render_template("welcome.html", login_error=True)

    reset_success = request.args.get('reset_success', False)
    return render_template("welcome.html", reset_success=reset_success)


@app.route("/login", methods=["GET", "POST"])
def login():
    email = request.args.get("email", "")
    password = request.args.get("password", "")
    return render_template("login.html", email=email, password=password)


@app.route("/logout")
def logout():
    session.clear()
    return redirect('/')


@app.route("/register", methods=["GET", "POST"])
def register():
    if 'user_id' in session:
        return redirect('/select_mode')

    if request.method == "GET":
        return render_template('register.html', error=None, step=1)

    step = request.form.get('action')
    if step == 'first_step':
        email = request.form.get('email', '').strip()
        ses = db_session.create_session()
        user = ses.query(User).filter(User.email == email).first()
        ses.close()

        if user:
            return render_template('register.html', error=None, email_in=1, passw_error=0, step=1)

        passs = request.form.get('pass')
        rep_pass = request.form.get('repid_pass')
        if passs != rep_pass:
            return render_template('register.html', error=None, email_in=0, passw_error=1, step=1)

        if len(passs) < 6:
            return render_template('register.html', error=None, email_in=0, passw_error=1, step=1)

        gmail_user = os.getenv('GMAIL_USERNAME')
        gmail_password = os.getenv('GMAIL_PASSWORD')
        if not gmail_user or not gmail_password:
            app.logger.error("GMAIL_USERNAME / GMAIL_PASSWORD не заданы — письмо не отправлено")
            return render_template('register.html', error=None, email_in=0,
                                   passw_error=0, mail_error=1, step=1)

        code = ''.join(str(secrets.randbelow(10)) for _ in range(6))

        try:
            msg = EmailMessage()
            msg.set_content(f"Код подтверждения: {code}")
            msg["Subject"] = f"Код подтверждения BinaryClash: {code}"
            msg["From"] = gmail_user
            msg["To"] = email
            with smtplib.SMTP("smtp.gmail.com", 587) as server:
                server.starttls()
                server.login(gmail_user, gmail_password)
                server.send_message(msg)
        except Exception as e:
            app.logger.error(f"Не удалось отправить письмо на {email}: {e}")
            return render_template('register.html', error=None, email_in=0,
                                   passw_error=0, mail_error=1, step=1)

        session['reg_code'] = generate_password_hash(code)
        session['reg_email'] = email
        session['reg_password'] = generate_password_hash(passs)
        session['reg_code_time'] = datetime.now().timestamp()
        session['reg_last_sent'] = datetime.now().timestamp()

        return render_template('register.html', step=2, email=email)

    else:
        input_code = request.form.get('full_code')
        real_code = session.get('reg_code')

        if not real_code:
            return render_template('register.html', step=2, code_error=True, error="Сессия истекла")

        code_time = session.get('reg_code_time', 0)
        if datetime.now().timestamp() - code_time > 600:
            session.pop('reg_code', None)
            session.pop('reg_email', None)
            session.pop('reg_password', None)
            session.pop('reg_code_time', None)
            session.pop('reg_last_sent', None)
            return render_template('register.html', step=1, error="Время подтверждения истекло")

        if not check_password_hash(real_code, input_code):
            return render_template('register.html', step=2, code_error=True)

        ses = db_session.create_session()
        email = session.get('reg_email')
        existing_user = ses.query(User).filter(User.email == email).first()

        if existing_user:
            ses.close()
            session.pop('reg_code', None)
            session.pop('reg_email', None)
            session.pop('reg_password', None)
            session.pop('reg_code_time', None)
            session.pop('reg_last_sent', None)
            return render_template('register.html', step=1, error="Этот email уже зарегистрирован")

        with open("nicknames.json", mode='r', encoding='utf-8') as f:
            nicknames_data = json.load(f)

        while True:
            nick_name = f'{random.choice(nicknames_data)}{random.randint(1, 1000000000)}'
            if not ses.query(User).filter(User.user_name == nick_name).first():
                break

        new_user = User()
        new_user.email = session['reg_email']
        new_user.user_name = nick_name
        new_user.password = session['reg_password']
        ses.add(new_user)
        ses.commit()

        set_user_session(new_user)

        session.pop('reg_code', None)
        session.pop('reg_email', None)
        session.pop('reg_password', None)
        session.pop('reg_code_time', None)
        session.pop('reg_last_sent', None)

        ses.close()
        return redirect('/select_mode')


@app.route("/resend_code", methods=["POST"])
def resend_code():
    email = session.get('reg_email')
    if not email:
        return {'error': 'Сессия истекла'}, 400

    last_sent = session.get('reg_last_sent', 0)
    if datetime.now().timestamp() - last_sent < 120:
        remaining = 120 - int(datetime.now().timestamp() - last_sent)
        return {'error': f'Подождите {remaining} секунд перед повторной отправкой'}, 429

    code = ''.join(str(secrets.randbelow(10)) for _ in range(6))
    session['reg_code'] = generate_password_hash(code)
    session['reg_code_time'] = datetime.now().timestamp()
    session['reg_last_sent'] = datetime.now().timestamp()

    gmail_user = os.getenv('GMAIL_USERNAME')
    gmail_password = os.getenv('GMAIL_PASSWORD')

    try:
        msg = EmailMessage()
        msg.set_content(f"Код подтверждения: {code}")
        msg["Subject"] = "Код подтверждения BinaryClash"
        msg["From"] = gmail_user
        msg["To"] = email
        with smtplib.SMTP("smtp.gmail.com", 587) as server:
            server.starttls()
            server.login(gmail_user, gmail_password)
            server.send_message(msg)
        return {'success': True}
    except:
        return {'error': 'Не удалось отправить письмо'}, 500


@app.route("/reset_password", methods=["GET", "POST"])
def reset_password():
    if 'user_id' in session:
        return redirect('/select_mode')

    if request.method == "GET":
        return render_template('reset_password.html', step=1)

    step = request.form.get('action')

    if step == 'request':
        email = request.form.get('email', '').strip()

        ses = db_session.create_session()
        user = ses.query(User).filter(User.email == email).first()
        ses.close()

        if not user:
            return render_template('reset_password.html', step=1, error="Пользователь с таким email не найден")

        code = ''.join(str(secrets.randbelow(10)) for _ in range(6))

        gmail_user = os.getenv('GMAIL_USERNAME')
        gmail_password = os.getenv('GMAIL_PASSWORD')

        try:
            msg = EmailMessage()
            msg.set_content(f"Код для восстановления пароля: {code}")
            msg["Subject"] = "Восстановление пароля BinaryClash"
            msg["From"] = gmail_user
            msg["To"] = email
            with smtplib.SMTP("smtp.gmail.com", 587) as server:
                server.starttls()
                server.login(gmail_user, gmail_password)
                server.send_message(msg)
        except Exception as e:
            app.logger.error(f"Ошибка отправки письма: {e}")
            return render_template('reset_password.html', step=1,
                                   error="Не удалось отправить письмо. Попробуйте позже.")

        session['reset_code'] = generate_password_hash(code)
        session['reset_email'] = email
        session['reset_code_time'] = datetime.now().timestamp()
        session['reset_last_sent'] = datetime.now().timestamp()

        return render_template('reset_password.html', step=2, email=email)

    elif step == 'verify':
        input_code = request.form.get('full_code')
        real_code = session.get('reset_code')
        email = session.get('reset_email')

        if not real_code:
            return render_template('reset_password.html', step=1,
                                   error="Сессия истекла. Начните восстановление заново.")

        code_time = session.get('reset_code_time', 0)
        if datetime.now().timestamp() - code_time > 600:
            session.pop('reset_code', None)
            session.pop('reset_email', None)
            session.pop('reset_code_time', None)
            session.pop('reset_last_sent', None)
            return render_template('reset_password.html', step=1, error="Время истекло. Начните восстановление заново.")

        if not check_password_hash(real_code, input_code):
            return render_template('reset_password.html', step=2, code_error=True, email=email)

        return render_template('reset_password.html', step=3, email=email)

    else:
        password = request.form.get('password')
        confirm = request.form.get('confirm_password')

        if password != confirm:
            return render_template('reset_password.html', step=3, error="Пароли не совпадают")

        if len(password) < 6:
            return render_template('reset_password.html', step=3, error="Пароль должен быть не менее 6 символов")

        email = session.get('reset_email')
        if not email:
            return redirect('/')

        ses = db_session.create_session()
        user = ses.query(User).filter(User.email == email).first()

        if user:
            user.password = generate_password_hash(password)
            ses.commit()

            session.pop('reset_code', None)
            session.pop('reset_email', None)
            session.pop('reset_code_time', None)
            session.pop('reset_last_sent', None)

            ses.close()
            return redirect('/?reset_success=true')

        ses.close()
        return redirect('/')


@app.route("/resend_reset_code", methods=["POST"])
def resend_reset_code():
    email = session.get('reset_email')
    if not email:
        return {'error': 'Сессия истекла'}, 400

    last_sent = session.get('reset_last_sent', 0)
    if datetime.now().timestamp() - last_sent < 120:
        remaining = 120 - int(datetime.now().timestamp() - last_sent)
        return {'error': f'Подождите {remaining} секунд перед повторной отправкой'}, 429

    code = ''.join(str(secrets.randbelow(10)) for _ in range(6))
    session['reset_code'] = generate_password_hash(code)
    session['reset_code_time'] = datetime.now().timestamp()
    session['reset_last_sent'] = datetime.now().timestamp()

    gmail_user = os.getenv('GMAIL_USERNAME')
    gmail_password = os.getenv('GMAIL_PASSWORD')

    try:
        msg = EmailMessage()
        msg.set_content(f"Код для восстановления пароля: {code}")
        msg["Subject"] = "Восстановление пароля BinaryClash"
        msg["From"] = gmail_user
        msg["To"] = email
        with smtplib.SMTP("smtp.gmail.com", 587) as server:
            server.starttls()
            server.login(gmail_user, gmail_password)
            server.send_message(msg)
        return {'success': True}
    except:
        return {'error': 'Не удалось отправить письмо'}, 500


@app.route('/auth/google')
def auth_google():
    redirect_uri = url_for('auth_google_callback', _external=True)
    return google.authorize_redirect(redirect_uri)


@app.route('/auth/google/callback')
def auth_google_callback():
    token = google.authorize_access_token()
    user_info = token.get('userinfo')
    if not user_info:
        return redirect('/')

    google_id = user_info['sub']
    email = user_info['email']

    ses = db_session.create_session()
    user = ses.query(User).filter(User.google_id == google_id).first()

    if not user:
        user = ses.query(User).filter(User.email == email).first()
        if user:
            user.google_id = google_id
        else:
            with open("nicknames.json", mode='r', encoding='utf-8') as f:
                nicknames_data = json.load(f)
            while True:
                nick_name = f'{random.choice(nicknames_data)}{random.randint(1, 1000000000)}'
                if not ses.query(User).filter(User.user_name == nick_name).first():
                    break
            user = User()
            user.email = email
            user.google_id = google_id
            user.user_name = nick_name
            ses.add(user)
        ses.commit()
        ses.refresh(user)

    set_user_session(user)
    ses.close()
    return redirect('/select_mode')


# Баллы рейтинга за угаданного победителя
POINTS_PER_WIN = 10


@app.route('/profile')
@login_required
def profile():
    ses = db_session.create_session()
    user = ses.query(User).filter(User.id == session['user_id']).first()
    processes = ses.query(CourtProcess).filter(
        CourtProcess.user_id == session['user_id']
    ).order_by(CourtProcess.id.desc()).all()
    ses.close()
    if not user:
        session.clear()
        return redirect('/')

    # Победа — угаданный исход; процессы без прогноза в счёт не идут
    bets = [p for p in processes if p.winner and p.prediction]
    wins = sum(p.winner == p.prediction for p in bets)
    stats = {
        'total': len(processes),
        'wins': wins,
        'losses': len(bets) - wins,
        'percent': round(100 * wins / len(bets)) if bets else 0,
        'rating': wins * POINTS_PER_WIN,
    }
    return render_template(
        'profile.html',
        processes=processes,
        stats=stats,
        profile_user=user,
        has_password=bool(user.password),
        via_google=bool(user.google_id),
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
    user = ses.query(User).filter(User.id == session['user_id']).first()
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
        User.id != session['user_id']
    ).first()
    if taken:
        ses.close()
        return redirect('/profile?status=name_taken')

    user = ses.query(User).filter(User.id == session['user_id']).first()
    user.user_name = new_name
    ses.commit()
    session['user_name'] = new_name
    ses.close()
    return redirect('/profile?status=name_saved')


@app.route('/profile/avatar/delete', methods=['POST'])
@login_required
def delete_avatar():
    ses = db_session.create_session()
    user = ses.query(User).filter(User.id == session['user_id']).first()
    user.avatar = None
    ses.commit()
    ses.close()
    return redirect('/profile?status=removed')


@app.route('/generate_nickname', methods=['POST'])
@login_required
def generate_nickname():
    with open("nicknames.json", mode='r', encoding='utf-8') as f:
        nicknames_data = json.load(f)

    ses = db_session.create_session()
    while True:
        nick_name = f'{random.choice(nicknames_data)}{random.randint(1, 1000000000)}'
        if not ses.query(User).filter(User.user_name == nick_name).first():
            break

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
    if not avatar_path or not avatar_path.startswith('/static/avatars/'):
        return redirect('/profile?status=badavatar')

    ses = db_session.create_session()
    user = ses.query(User).filter(User.id == session['user_id']).first()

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
    return render_template('court.html')


@app.route("/about")
@login_required
def about():
    return render_template("about.html")


@app.route("/contact")
@login_required
def contact():
    return render_template("contact.html")


@app.route('/select_mode')
@login_required
def select_mode():
    return render_template('modes.html')


MODEL_NAMES = {m['id']: m['name'] for m in ALL_COURT_MODELS}


@app.route('/classic_court/select_model', methods=["GET", "POST"])
@login_required
def select_models():
    if request.method == "POST":
        chosen = {role: request.form.get(role) for role in ('prosecutor', 'advocate', 'judge')}
        if not all(model in MODEL_NAMES for model in chosen.values()):
            return redirect('/classic_court/select_model')
        session['classic_court'] = chosen
        return redirect('/classic_court/select_prompt_version')
    return render_template('select_models.html', models=COURT_MODELS, roles=CLASSIC_COURT_ROLES)


@app.route('/classic_court/select_prompt_version', methods=["GET", "POST"])
@login_required
def select_prompt_version():
    if request.method == "POST":
        court_data = session.get('classic_court', {})
        court_data['prompt_version'] = request.form.get('prompt_version')
        court_data['personalities'] = {
            'prosecutor': request.form.get('prosecutor_personality'),
            'advocate': request.form.get('advocate_personality'),
            'judge': request.form.get('judge_personality'),
        }
        session['classic_court'] = court_data
        return redirect('/classic_court/select_topic')

    try:
        with open('personalities.json', 'r', encoding='utf-8') as f:
            personalities = json.load(f)
    except FileNotFoundError:
        personalities = []

    return render_template(
        'select_prompt_version.html',
        versions=PROMPT_VERSIONS,
        personalities=personalities
    )


@app.route('/classic_court/select_topic', methods=["GET", "POST"])
@login_required
def select_topic():
    # Копия: текст дела хранится в базе, в cookie сессии (4 КБ) он не помещается
    court_data = dict(session.get('classic_court', {}))
    if not all(court_data.get(role) in MODEL_NAMES for role in ('prosecutor', 'advocate', 'judge')):
        return redirect('/classic_court/select_model')
    prompt_version = court_data.get('prompt_version')
    if prompt_version not in court_game.VERSION_LIMITS:
        prompt_version = 'MEDIUM'

    if request.method == "POST":
        court_data['topic'] = request.form.get('topic')

        if prompt_version == 'FULL':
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
            # Возвращаем форму заполненной и показываем причину отказа
            return render_template(
                'select_topic.html',
                prompt_version=prompt_version,
                topic_error=reason,
                form=request.form,
            )

        chars = court_data.get('personalities') or {}
        ses = db_session.create_session()
        process = CourtProcess(
            user_id=session['user_id'],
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

    return render_template(
        'select_topic.html',
        prompt_version=prompt_version
    )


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
    topics_list = topics_data.get(prompt_version, [])
    if not topics_list:
        return {'error': 'Нет тем для этой версии'}, 404

    # Выбираем случайную тему
    topic = random.choice(topics_list)

    return {'topic': topic}


def load_process(ses, process_id):
    """Процесс, только если он принадлежит текущему игроку."""
    return ses.query(CourtProcess).filter(
        CourtProcess.id == process_id,
        CourtProcess.user_id == session['user_id'],
    ).first()


def process_state(process):
    """Всё, что странице суда нужно знать о ходе процесса."""
    messages = process.messages
    return {
        'next': court_game.next_step(process, messages),
        'can_ask_judge': court_game.can_ask_judge(process, messages),
        'tokens': court_game.tokens_used(messages),
        'limit': court_game.VERSION_LIMITS[process.prompt_version]['limit'],
        'prediction': process.prediction,
        'winner': process.winner,
        'models': {role: MODEL_NAMES.get(getattr(process, f'{role}_model'), 'Модель снята')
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
            process.prediction = prediction if prediction in ('prosecutor', 'advocate') else None
            process.messages.append(CourtMessage(
                position=0, role='judge', kind='opening',
                text=court_game.opening_text(process.topic)))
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
        if not process or process.winner:
            return {'error': 'Процесс не найден или уже завершён'}, 404
        setattr(process, f'{role}_model', model)
        ses.commit()
        return process_state(process)
    finally:
        ses.close()


@app.route('/classic_court/process/<int:process_id>/step', methods=['POST'])
@login_required
def process_step(process_id):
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
        if action == 'verdict' and step == 'decision':
            step = 'verdict'
        elif action == 'judge' and court_game.can_ask_judge(process, messages):
            step = 'judge'
        elif action != 'next' or step in ('start', 'decision', 'done'):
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
            else:
                kind = 'speech'
                text = court_game.make_speech(process, messages, role)
        except ModelError as e:
            app.logger.warning(f"Процесс {process_id}, {role}: {e} ({e.__cause__})")
            return {'error': str(e), 'role': role}, 502

        process.messages.append(CourtMessage(
            position=len(messages), role=role, kind=kind, text=text,
            tokens=court_game.count_tokens(text), propose=propose))
        if winner:
            process.winner = winner
        ses.commit()
        return process_state(process)
    except IntegrityError:
        ses.rollback()
        return {'error': 'Процесс уже продвинулся в другой вкладке. Обновите страницу.'}, 409
    finally:
        ses.close()


if __name__ == "__main__":
    app.run(debug=True)
