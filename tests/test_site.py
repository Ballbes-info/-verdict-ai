import re

import pytest


@pytest.mark.parametrize('path', ['/', '/demo', '/login', '/register', '/reset_password', '/about', '/contact',
                                  '/privacy', '/healthz', '/robots.txt'])
def test_open_pages(guest, path):
    answer = guest.get(path)
    assert answer.status_code == 200
    assert answer.headers['X-Content-Type-Options'] == 'nosniff'


@pytest.mark.parametrize('path', ['/select_mode', '/profile', '/settings', '/scenarios', '/rating'])
def test_player_pages(guest, join, path):
    assert guest.get(path).location == '/'
    assert join('walker').get(path).status_code == 200


def test_phones_are_hidden_from_guests(guest, join):
    assert 'tel:' not in guest.get('/contact').text
    assert 'tel:' in join('walker').get('/contact').text


def test_not_found(guest):
    assert guest.get('/nope').status_code == 404
    assert 'Такого зала нет' in guest.get('/v/nope').text


def test_foreign_form_is_refused(join):
    player = join('walker')
    assert player.post('/quick', headers={'Origin': 'https://evil.example'}).status_code == 403
    assert player.post('/quick', headers={'Origin': 'http://localhost'}).status_code == 302


def test_password_guessing_is_limited(guest):
    codes = [guest.post('/login', data={'email': 'a@b.ru', 'password': 'x'}).status_code for _ in range(12)]
    assert codes[0] == 200 and codes[-1] == 429


def test_english_has_no_russian_left(guest):
    guest.get('/lang/en')
    for path in ('/', '/demo', '/privacy', '/login', '/register', '/about', '/contact', '/nope'):
        page = re.sub(r'<script.*?</script>|<details.*?</details>|<meta[^>]*>', '', guest.get(path).text, flags=re.S)
        left = [t.strip() for t in re.findall(r'>([^<>]*[а-яё][^<>]*)<', page, re.I) if t.strip() != 'Русский']
        assert not left, (path, left)
