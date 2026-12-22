"""Попытки взлома. Каждый тест — атака, которая не должна получиться."""
import io
import threading

import pytest
from conftest import PASSWORD
from PIL import Image

import court_game
import main
import pages
from court_config import ALL_COURT_MODELS, COURT_MODELS
from data import db_session
from data.court_process import CourtProcess
from data.user import User

MODEL = COURT_MODELS[0]['id']
EVIL = '</script><script>alert(1)</script><img src=x onerror=alert(1)>'


def user_id(name):
    ses = db_session.create_session()
    try:
        return ses.query(User).filter(User.email == f'{name}@example.com').first().id
    finally:
        ses.close()


def fill(player, topic='Дело', text='Кот', version='MEDIUM', models=None):
    player.get('/classic_court/select_model?mode=classic')
    player.post('/classic_court/select_model', data=models or dict.fromkeys(('prosecutor', 'advocate', 'judge'), MODEL))
    player.post('/classic_court/select_prompt_version', data={'prompt_version': version})
    return player.post('/classic_court/select_topic', data={'topic': topic, 'medium_description': text})


def test_stolen_cookie_dies_after_password_reset(join, guest, mailbox):
    thief = join('victim')      # у вора копия cookie
    guest.post('/reset_password', data={'action': 'request', 'email': 'victim@example.com'})
    guest.post('/reset_password', data={'action': 'verify', 'full_code': mailbox[-1]})
    guest.post('/reset_password', data={'action': 'set_new_password', 'password': 'brand-new-1',
                                        'confirm_password': 'brand-new-1'})
    assert thief.get('/profile').location == '/'


def test_google_email_must_be_confirmed(guest, monkeypatch, join):
    join('ceo')
    info = {'sub': 'evil', 'email': 'ceo@example.com', 'email_verified': False}
    monkeypatch.setattr(main.google, 'authorize_access_token', lambda: {'userinfo': info})
    guest.get('/auth/google/callback')
    assert guest.get('/admin').status_code == 302


def test_huge_picture_is_refused(join):
    """Картинка весит килобайты, но в памяти разворачивается в сотни мегабайт."""
    bomb = io.BytesIO()
    Image.new('1', (12000, 12000)).save(bomb, 'PNG')
    bomb.seek(0)
    answer = join('bomber').post('/profile/avatar', data={'avatar': (bomb, 'a.png')})
    assert answer.location.endswith('badimage')


def test_giant_case_does_not_reach_models(join, monkeypatch):
    seen = []
    monkeypatch.setattr(main, 'check_topic', lambda text, kind='case': (seen.append(len(text)), (True, '', text))[1])
    fill(join('writer'), text='а' * 200_000)
    assert not seen or max(seen) < 7000


def test_switched_off_models_are_unavailable(join):
    off = [m['id'] for m in ALL_COURT_MODELS if not m.get('enabled', True)]
    if not off:
        pytest.skip('все модели включены')
    answer = fill(join('sly'), models=dict.fromkeys(('prosecutor', 'advocate', 'judge'), off[0]))
    assert '/process/' not in (answer.location or '')


def test_parallel_requests_call_model_once(join, monkeypatch):
    player = join('hurry')
    url = player.post('/quick').location
    player.post(url + '/start')
    cookie = player.get_cookie('session').value
    calls, gate = [], threading.Event()

    def slow(*args, **kwargs):
        calls.append(1)
        gate.wait(1)
        return 'Речь.'
    monkeypatch.setattr(court_game, 'ask_model', slow)

    def push():
        client = main.app.test_client()
        client.set_cookie('session', cookie)
        client.post(url + '/step', data={'action': 'next'})
    threads = [threading.Thread(target=push) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(calls) == 1


def test_password_guessing_from_many_addresses(join):
    join('target')
    codes = []
    for n in range(80):
        client = main.app.test_client()
        codes.append(client.post('/login', data={'email': 'target@example.com', 'password': 'x'},
                                 environ_base={'REMOTE_ADDR': f'10.0.0.{n}'}).status_code)
    assert codes[-1] == 429


def test_class_behind_one_address_can_sign_in(join):
    for n in range(25):
        join(f'pupil{n}')


@pytest.mark.parametrize('email', ['a@mail.ru, b@mail.ru', 'a@mail.ru\nBcc: b@mail.ru', 'x' * 300 + '@mail.ru', '<b>@x'])
def test_strange_email_gets_no_letter(guest, mailbox, email):
    guest.post('/register', data={'action': 'first_step', 'email': email, 'pass': '1234567', 'repid_pass': '1234567'})
    assert not mailbox


def test_player_text_is_not_code(join, guest):
    player = join('hacker')
    url = fill(player, topic=EVIL, text=EVIL).location
    player.post(url + '/start')
    ses = db_session.create_session()
    ses.get(CourtProcess, int(url.rsplit('/', 1)[1])).winner = 'advocate'
    ses.commit()
    ses.close()
    link = player.post(url + '/share', data={'on': 1}).json['url']
    player.post('/scenarios/save', json={'topic': EVIL, 'description': EVIL})
    player.post('/profile/username', data={'user_name': '<img src=x>'})
    for lang in ('ru', 'en'):
        player.get(f'/lang/{lang}')
        for path in (url, link, '/profile', '/scenarios', '/rating'):
            page = player.get(path).text
            assert '<img src=x' not in page and 'alert(1)</script>' not in page, path
    join('ceo').get('/admin').text.index('&lt;img src=x&gt;')


@pytest.mark.parametrize('back', ['//evil.com', '/\\evil.com', '/\t/evil.com', '/%09/evil.com', 'https://evil.com', '/\n/evil.com'])
def test_no_redirect_to_other_sites(guest, back):
    place = guest.get('/lang/en', query_string={'back': back}).location
    assert place.startswith('/') and not place.replace('\t', '').replace('\n', '').startswith(('//', '/\\'))


@pytest.mark.parametrize('text', ["' OR 1=1 --", '%', '_'])
def test_search_is_not_sql(join, text):
    join('walker')
    assert 'walker@example.com' not in join('ceo').get('/admin', query_string={'q': text}).text


def test_player_cannot_reach_admin(join):
    join('walker')
    player = join('climber')
    uid = user_id('walker')
    for path in (f'/admin/user/{uid}', '/admin/appeal/1', '/admin/complaint/1'):
        assert player.post(path, data={'action': 'premium'}).location == '/'
    assert player.get('/admin/process/1').location == '/'
    assert player.get('/classic_court/select_model?mode=chaos').location.endswith('status=premium')


@pytest.mark.parametrize('path', ['/static/../.env', '/static/..%2f.env', '/static/%2e%2e/db/blogs.db', '/.env', '/db/blogs.db'])
def test_server_files_are_closed(guest, path):
    assert guest.get(path).status_code == 404


def test_forged_cookie(guest):
    guest.set_cookie('session', 'eyJ1c2VyX2lkIjoxfQ.aaaaaa.bbbbbbbbbbbbbbbbbbbbbbbbbbb')
    assert guest.get('/profile').location == '/'


def test_unchecked_scenario_is_not_published(join, monkeypatch):
    player = join('author')
    player.post('/scenarios/save', json={'topic': 'Непроверенное дело', 'description': 'Текст'})
    monkeypatch.setattr(pages, 'check_topic', lambda text, kind='case': (True, 'проверка недоступна', text))
    number = player.get('/scenarios').text.split('/scenarios/')[1].split('/')[0]
    player.post(f'/scenarios/{number}/publish')
    assert 'Непроверенное дело' not in join('walker').get('/scenarios').text


def test_password_is_never_stored_openly(join):
    join('walker')
    ses = db_session.create_session()
    assert all(PASSWORD not in (u.password or '') for u in ses.query(User))
    ses.close()
