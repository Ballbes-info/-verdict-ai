"""Ход классического суда: чья очередь, что спросить у модели, как понять ответ.

Модуль не знает ни о Flask, ни о базе: принимает процесс и список реплик.
Порядок: открытие → (прокурор → адвокат → оценка судьи) × N → вердикт.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

from ai_client import ModelError, ask_model

ROOT = Path(__file__).parent

# Открытие, до 4 кругов и вердикт — 13 реплик, с вопросами судье около 15 (лимит из ROADMAP)
MAX_ROUNDS = 4

# limit — сколько токенов отведено на весь процесс, words — длина одной речи
VERSION_LIMITS = {
    'FULL': {'limit': 4000, 'words': 180},
    'MEDIUM': {'limit': 2400, 'words': 110},
    'COMPACT': {'limit': 1300, 'words': 60},
}

ROLE_NAMES = {'prosecutor': 'Прокурор', 'advocate': 'Адвокат', 'judge': 'Судья'}
PROMPT_ROLES = {'prosecutor': 'PROSECUTOR', 'advocate': 'DEFENSE', 'judge': 'JUDGE'}


@lru_cache(maxsize=None)
def _prompts():
    text = (ROOT / 'docs' / 'PROMPTS.md').read_text(encoding='utf-8')
    return dict(re.findall(r'^([A-Z_]+_PROMPT) = """(.*?)"""', text, re.M | re.S))


@lru_cache(maxsize=None)
def personalities():
    data = json.loads((ROOT / 'personalities.json').read_text(encoding='utf-8'))
    return {p['id']: p for p in data}


def count_tokens(text):
    """Оценка по видимому тексту: сервисы считают токены по-разному, а
    reasoning-модели ещё и включают скрытые размышления."""
    return max(1, round(len(text) / 3))


def tokens_used(messages):
    return sum(m.tokens for m in messages)


def opening_text(topic):
    return (f'Судебное заседание объявляется открытым. Слушается дело: «{topic}». '
            'Слово предоставляется стороне обвинения.')


def _rounds(messages):
    return sum(m.kind == 'speech' and m.role == 'advocate' for m in messages)


def next_step(process, messages):
    """start / prosecutor / advocate / judge / decision / verdict / done"""
    if process.winner:
        return 'done'
    if not messages:
        return 'start'

    speeches = [m for m in messages if m.kind == 'speech']
    last_speaker = speeches[-1].role if speeches else None
    limit = VERSION_LIMITS[process.prompt_version]['limit']

    # Лимит проверяем только после адвоката, чтобы у защиты всегда был ответ
    if last_speaker == 'advocate' and (
            _rounds(messages) >= MAX_ROUNDS or tokens_used(messages) >= limit):
        return 'verdict'
    if messages[-1].propose:
        return 'decision'
    if last_speaker == 'prosecutor':
        return 'advocate'
    if last_speaker == 'advocate' and messages[-1].role != 'judge':
        return 'judge'
    return 'prosecutor'


def can_ask_judge(process, messages):
    """Кнопка «Спросить судью»: есть что оценивать, и судья ещё не высказался."""
    return (next_step(process, messages) in ('advocate', 'judge')
            and messages[-1].kind == 'speech')


def _system_prompt(process, role, output_rules):
    base = _prompts()[f'{process.prompt_version}_CLASSIC_{PROMPT_ROLES[role]}_PROMPT']
    person = personalities().get(getattr(process, f'{role}_personality'))
    parts = [base.strip()]
    if person:
        parts.append(f'ВТОРОЙ ПРОМПТ (ЛИЧНОСТЬ): {person["prompt"]}')
    parts.append(f'ФОРМАТ ОТВЕТА (важнее всего сказанного выше):\n{output_rules}\n'
                 'Пиши только на русском языке, обычным текстом без Markdown, списков и '
                 'заголовков. Это живая устная речь: не называй её части («Тезис», «Вывод»). '
                 'Не подписывай реплику своим именем и не говори за других участников.')
    return '\n\n'.join(parts)


def _user_prompt(process, messages, task):
    log = '\n\n'.join(f'{ROLE_NAMES[m.role]}: {m.text}' for m in messages)
    return f'МАТЕРИАЛЫ ДЕЛА:\n{process.case_text}\n\nСТЕНОГРАММА:\n{log}\n\nЗАДАНИЕ: {task}'


def _split_label(text, label, options):
    """Достаёт строку «ЛЕЙБЛ: ЗНАЧЕНИЕ». Возвращает (значение или None, остальной текст)."""
    match = re.search(rf'^[\W_]*{label}[\W_]*({"|".join(options)})[^\n]*$', text, re.M | re.I)
    if not match:
        return None, text.strip()
    rest = (text[:match.start()] + text[match.end():]).strip()
    return match.group(1).upper(), rest


def _tidy(text, role):
    text = re.sub(r'\*\*|__|^#+\s*|^[-*_]{3,}\s*$', '', text, flags=re.M)
    text = re.sub(rf'^\s*{ROLE_NAMES[role]}\s*:\s*', '', text)
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def make_speech(process, messages, role):
    words = VERSION_LIMITS[process.prompt_version]['words']
    first = not any(m.kind == 'speech' and m.role == role for m in messages)
    last = _rounds(messages) == MAX_ROUNDS - 1
    if last:
        task = 'Произнеси заключительную речь.'
    elif first:
        task = 'Изложи свою позицию по делу.'
    else:
        task = 'Ответь на последние доводы оппонента и приведи новый аргумент. Не повторяйся.'
    text = ask_model(
        getattr(process, f'{role}_model'),
        _system_prompt(process, role, f'Одна речь, не длиннее {words} слов.'),
        _user_prompt(process, messages, f'Ты — {ROLE_NAMES[role].lower()}. {task}'),
    )
    return _tidy(text, role)


def make_remark(process, messages):
    """Оценка судьи. Возвращает (текст, предлагает ли закончить)."""
    rules = ('Первая строка — ровно «РЕШЕНИЕ: ПРОДОЛЖИТЬ» или «РЕШЕНИЕ: ЗАВЕРШИТЬ». '
             'Затем с новой строки нейтральная оценка последних аргументов, не длиннее 45 слов. '
             'Победителя не называй.')
    task = ('Оцени последние выступления. Выбирай ЗАВЕРШИТЬ, только если одна из сторон уже '
            'явно победила или стороны перестали приводить новые аргументы.')
    text = ask_model(process.judge_model, _system_prompt(process, 'judge', rules),
                     _user_prompt(process, messages, task), temperature=0.3)
    decision, text = _split_label(text, 'РЕШЕНИЕ', ('ПРОДОЛЖИТЬ', 'ЗАВЕРШИТЬ'))
    # Пока защита не выступила, заканчивать нечего
    propose = decision == 'ЗАВЕРШИТЬ' and _rounds(messages) > 0
    text = _tidy(text, 'judge')
    if not text:
        raise ModelError('судья прислал пустую оценку')
    return text, propose


def make_verdict(process, messages):
    """Возвращает (текст, победитель)."""
    words = VERSION_LIMITS[process.prompt_version]['words']
    rules = ('Первая строка — ровно «ПОБЕДИТЕЛЬ: ПРОКУРОР» или «ПОБЕДИТЕЛЬ: АДВОКАТ». '
             f'Затем с новой строки мотивированный вердикт, не длиннее {words} слов: '
             'решающие аргументы сторон и итог.')
    task = 'Прения окончены, согласие игрока получено. Вынеси окончательный вердикт. Ничьей быть не может.'
    text = ask_model(process.judge_model, _system_prompt(process, 'judge', rules),
                     _user_prompt(process, messages, task), temperature=0.3)
    winner, text = _split_label(text, 'ПОБЕДИТЕЛЬ', ('ПРОКУРОР', 'АДВОКАТ'))
    text = _tidy(text, 'judge')
    if not winner or not text:
        # Не угадываем победителя за судью: пусть игрок повторит запрос
        raise ModelError('судья не назвал победителя')
    return text, 'prosecutor' if winner == 'ПРОКУРОР' else 'advocate'
