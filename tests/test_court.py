import pytest

import court_game
from ai_client import ModelError
from court_config import COURT_MODELS

MODEL = COURT_MODELS[0]['id']


def make(player, mode, version='MEDIUM', topic='Кража сосиски'):
    player.get(f'/classic_court/select_model?mode={mode}')
    seats = dict.fromkeys(('prosecutor', 'advocate', 'judge'), MODEL)
    if mode == 'player':
        seats['advocate'] = 'player'
    player.post('/classic_court/select_model', data=seats)
    player.post('/classic_court/select_prompt_version', data={'prompt_version': version})
    return player.post('/classic_court/select_topic', data={'topic': topic, 'compact_description': 'Кот',
                                                          'medium_description': 'Кот украл сосиску'})


def play(player, url):
    state = player.post(url + '/start', data={'prediction': 'advocate'}).json
    moves = {'intervene': ('/intervene', {'text': 'Вбежала собака'}), 'speak': ('/speak', {'text': 'Моя речь'}),
             'decision': ('/step', {'action': 'verdict'})}
    for _ in range(60):
        if state['next'] == 'done':
            return state
        path, data = moves.get(state['next'], ('/step', {'action': 'next'}))
        answer = player.post(url + path, data=data)
        assert answer.status_code == 200, answer.json
        state = answer.json
    raise AssertionError('Суд не закончился')


@pytest.mark.parametrize('mode', list(court_game.MODES))
def test_every_mode_reaches_verdict(join, mode):
    # Хаос-суд открыт только с премиумом, у администратора он есть
    player = join('ceo')
    url = make(player, mode).location
    state = play(player, url)
    assert state['winner'] == 'advocate' and state['messages'][-1]['kind'] == 'verdict'
    assert 'СТЕНОГРАММА' in player.get(url + '/export').text


def test_quick_game(join):
    player = join('quick')
    url = player.post('/quick').location
    assert play(player, url)['winner']


def test_daily_limit(join):
    player = join('eager')
    for _ in range(15):
        assert '/process/' in player.post('/quick').location
    assert player.post('/quick').location.endswith('status=limit')


def test_admin_has_no_daily_limit(join):
    boss = join('ceo')
    for _ in range(18):
        assert '/process/' in boss.post('/quick').location
    assert 'Без ограничений' in boss.get('/profile').text


def test_share_link(join, guest):
    player = join('sharer')
    url = player.post('/quick').location
    assert player.post(url + '/share', data={'on': 1}).status_code == 404   # суд ещё не кончился
    play(player, url)
    assert join('stranger').post(url + '/share', data={'on': 1}).status_code == 404
    link = player.post(url + '/share', data={'on': 1}).json['url']
    page = guest.get(link)
    assert page.status_code == 200 and 'sharer' not in page.text   # автора не выдаём
    player.post(url + '/share', data={'on': 0})
    assert guest.get(link).status_code == 404


def test_foreign_process_is_closed(join):
    url = join('owner').post('/quick').location
    assert join('thief').get(url).location == '/select_mode'


def test_filter_refuses_topic(join):
    assert 'Тема слишком странная' in make(join('odd'), 'classic', topic='ОТКАЗ').text


def test_silent_model_keeps_process(join, monkeypatch):
    player = join('patient')
    url = player.post('/quick').location
    player.post(url + '/start')

    def silent(*args, **kwargs):
        raise ModelError('модель перегружена')
    monkeypatch.setattr(court_game, 'ask_model', silent)
    answer = player.post(url + '/step', data={'action': 'next'})
    assert answer.status_code == 502 and answer.json['role'] == 'prosecutor'
    monkeypatch.undo()
