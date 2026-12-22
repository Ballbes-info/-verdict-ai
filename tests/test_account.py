import io
from datetime import datetime, timedelta

import main
from PIL import Image
from conftest import PASSWORD

FORM = {'action': 'first_step', 'email': 'New@Mail.ru', 'user_name': 'Костя', 'pass': '1234567', 'repid_pass': '1234567'}


def test_register_and_reset(guest, mailbox):
    assert 'Код из письма' in guest.post('/register', data=FORM).text
    assert 'Неверный код' in guest.post('/register', data={'action': 'second_step', 'full_code': 'x'}).text
    done = guest.post('/register', data={'action': 'second_step', 'full_code': mailbox[-1]})
    assert done.location == '/select_mode'
    guest.get('/logout')

    new = {'action': 'set_new_password', 'password': 'hacked77', 'confirm_password': 'hacked77'}
    guest.post('/reset_password', data={'action': 'request', 'email': 'new@mail.ru'})
    # Без кода из письма чужой пароль не сменить
    assert 'Сначала подтвердите почту' in guest.post('/reset_password', data=new).text
    guest.post('/reset_password', data={'action': 'verify', 'full_code': mailbox[-1]})
    assert guest.post('/reset_password', data=new).location.startswith('/login')
    assert guest.post('/login', data={'email': 'NEW@mail.ru', 'password': 'hacked77'}).location == '/select_mode'


def test_code_burns_after_five_mistakes(guest, mailbox):
    guest.post('/register', data={**FORM, 'email': 'burn@mail.ru', 'user_name': ''})
    for _ in range(5):
        guest.post('/register', data={'action': 'second_step', 'full_code': 'x'})
    assert guest.post('/register', data={'action': 'second_step', 'full_code': mailbox[-1]}).status_code == 200


def test_delete_and_restore(join, guest):
    player = join('leaver')
    assert 'error=confirm' in player.post('/account/delete', data={'confirm': 'x'}).location
    player.post('/account/delete', data={'confirm': PASSWORD})
    assert player.get('/profile').location == '/'
    assert guest.post('/login', data={'email': 'leaver@example.com', 'password': PASSWORD}).location == '/account/restore'
    assert guest.post('/account/restore').location == '/select_mode'


def test_admin_blocks_player(join):
    player, boss = join('noisy'), join('ceo')
    assert player.get('/admin').status_code == 302
    page = boss.get('/admin?q=noisy').text
    uid = page.split('/admin/user/')[1].split('"')[0]
    boss.post(f'/admin/user/{uid}', data={'action': 'block', 'days': '7', 'reason': 'Спам'})
    assert player.get('/profile').location == '/blocked'
    assert 'Разблокировать' in boss.get('/admin').text
    boss.post(f'/admin/user/{uid}', data={'action': 'unblock'})
    assert player.get('/profile').status_code == 200


def test_normal_photo_is_saved(join):
    player = join('photographer')
    photo = io.BytesIO()
    Image.new('RGB', (300, 200), 'red').save(photo, 'PNG')
    photo.seek(0)
    assert player.post('/profile/avatar', data={'avatar': (photo, 'a.png')}).location.endswith('saved')
    assert 'data:image/jpeg;base64' in player.get('/profile').text


def test_google_login_creates_player(guest, monkeypatch):
    info = {'sub': 'g-1', 'email': 'google@example.com', 'email_verified': True}
    monkeypatch.setattr(main.google, 'authorize_access_token', lambda: {'userinfo': info})
    assert guest.get('/auth/google/callback').location == '/select_mode'
    assert guest.get('/profile').status_code == 200


def test_premium_for_any_number_of_days(join):
    player, boss = join('lucky'), join('ceo')
    uid = boss.get('/admin?q=lucky').text.split('/admin/user/')[1].split('"')[0]

    def give(days):
        return boss.post(f'/admin/user/{uid}', data={'action': 'premium', 'days': days}).location
    for days in (100, 3):   # второй раз срок сокращается, а не складывается
        assert 'status=premium' in give(days)
        until = datetime.utcnow() + timedelta(days=days)
        assert f"Премиум до {until.strftime('%d.%m.%Y')}" in player.get('/profile').text
    for wrong in ('0', '-5', '99999', 'abc', ''):
        assert 'status=days' in give(wrong)


def test_only_ceo_gives_admin_rights(join):
    boss, helper, second, player = join('ceo'), join('helper'), join('second'), join('simple')

    def act(who, name, action, **data):
        uid = boss.get(f'/admin?q={name}@').text.split('id="user-')[1].split('"')[0]
        return who.post(f'/admin/user/{uid}', data={'action': action, **data}).location or ''

    act(player, 'simple', 'admin')   # сам себе
    assert player.get('/admin').status_code == 302
    assert 'status=admin' in act(boss, 'helper', 'admin') and 'status=admin' in act(boss, 'second', 'admin')
    assert 'Админка' in helper.get('/profile').text
    page = helper.get('/admin').text
    assert 'Предупредить' in page and 'Выдать админку' not in page and 'Снять админку' not in page
    # Назначенный модерирует игроков, но не раздаёт права и не трогает других администраторов
    assert 'status=denied' in act(helper, 'simple', 'admin')
    assert player.get('/admin').status_code == 302
    for name in ('second', 'ceo', 'helper'):
        for action in ('block', 'no_admin'):
            assert 'status=denied' in act(helper, name, action)
    assert second.get('/admin').status_code == boss.get('/admin').status_code == 200
    assert 'status=warning' in act(helper, 'simple', 'warning')
    # Снятие действует сразу, а блокировка забирает права насовсем
    act(boss, 'helper', 'no_admin')
    assert helper.get('/admin').status_code == 302
    act(boss, 'second', 'block', days='1')
    act(boss, 'second', 'unblock')
    assert second.get('/admin').status_code == 302
