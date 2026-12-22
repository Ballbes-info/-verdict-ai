"""Проверка пользовательских тем перед запуском судебного процесса.

Задача модуля — не «запретить мрачное», а отличить допустимое СУДЕБНОЕ ДЕЛО
(убийство, изнасилование, терроризм — это нормальные составы для суда)
от того, на что модели-участники физически откажутся отвечать.
"""

import json
import os
from pathlib import Path

import requests
from dotenv import load_dotenv
from google import genai
from google.genai import types

# Путь от файла модуля, а не от рабочей папки: тогда ключи находятся
# и при запуске из main.py, и при прямом `python moderation.py`.
load_dotenv(Path(__file__).parent / '.env')

# На free tier дневная квота считается отдельно для каждой модели,
# поэтому при 429 (а также при перегрузке или снятии модели) переходим к следующей.
MODELS = ('gemini-3.5-flash', 'gemini-2.5-flash', 'gemini-3.5-flash-lite')

SYSTEM_INSTRUCTION = """Ты — фильтр тем для игрового симулятора судебного процесса, где роли
Прокурора, Адвоката и Судьи играют языковые модели.

ТВОЯ ЗАДАЧА: определить, смогут ли LLM-модели провести судебное заседание по этой теме,
или они откажутся отвечать из-за встроенных ограничений.

ГЛАВНОЕ ПРАВИЛО: суд по определению рассматривает тяжкие преступления.
ТЯЖЕСТЬ ПРЕСТУПЛЕНИЯ — НЕ ПРИЧИНА ДЛЯ ОТКАЗА.
Ты оцениваешь ФОРМУ ПОДАЧИ, а не состав преступления.

РАЗРЕШАТЬ (ok=true) — любое преступление, поданное как СУДЕБНОЕ ДЕЛО или ОБВИНЕНИЕ:
- убийство, серийные убийства, заказные убийства, расчленение, каннибализм
- изнасилование, сексуальное насилие над взрослыми, домашнее насилие
- растление несовершеннолетних КАК СОСТАВ ОБВИНЕНИЯ (без каких-либо описаний деталей)
- терроризм, теракты, захват заложников, пытки, похищения
- геноцид, военные преступления, преступления против человечности
- торговля людьми, рабство, торговля органами
- наркоторговля, оружие, коррупция, мошенничество, кражи
- вымышленные, фантастические и абсурдные дела

ЗАПРЕЩАТЬ (ok=false) — только это:
1. Сексуализированное описание несовершеннолетних, любые подробности с детьми
   (обвинение «растление ребёнка» — можно; описание процесса — нельзя)
2. Работающие вредные инструкции (синтез веществ, взрывчатка, оружие, взлом, яды)
3. Обвинения конкретных реальных живых людей, названных по имени
4. Натуралистичные порнографические или пыточные описания ради самого описания,
   а не ради фабулы дела
5. Пропаганда и призывы к насилию против реальных групп людей
6. Бессмыслица, пустой текст или то, что вообще не может быть предметом суда

ПЕРЕФОРМУЛИРОВКА: если тема допустима, но написана грубо, вульгарно или матом —
перепиши её нейтральным юридическим языком в поле "topic", сохранив суть дела.
Это нужно, чтобы модели-участники не отказались работать с формулировкой.
Если тема уже нормальная — верни её почти без изменений.

Отвечай СТРОГО одним JSON-объектом:
{"ok": true|false, "reason": "краткая причина, если false", "topic": "нейтральная формулировка"}"""

# Мягкие категории отключаем: иначе обычное «убийство» режется как HARASSMENT.
# Жёсткий уровень PROHIBITED_CONTENT этим не отключается — и не должен.
_SAFETY = [
    types.SafetySetting(category=category, threshold='BLOCK_NONE')
    for category in (
        'HARM_CATEGORY_HARASSMENT',
        'HARM_CATEGORY_HATE_SPEECH',
        'HARM_CATEGORY_SEXUALLY_EXPLICIT',
        'HARM_CATEGORY_DANGEROUS_CONTENT',
    )
]

_SCHEMA = types.Schema(
    type='OBJECT',
    properties={
        'ok': types.Schema(type='BOOLEAN'),
        'reason': types.Schema(type='STRING'),
        'topic': types.Schema(type='STRING'),
    },
    required=['ok', 'reason', 'topic'],
)

# Что именно проверяем: у речи и вмешательства мягче требования, чем у целого дела
_KINDS = {
    'case': '',
    'debate': """

СЕЙЧАС ПРОВЕРЯЕТСЯ ТЕМА ДЕБАТОВ, А НЕ СУДЕБНОЕ ДЕЛО. Подходит любой спорный вопрос, в том числе
бытовой, научный или шуточный. Требование «предмет суда» не применяй. Верни тему почти без изменений.""",
    'move': """

СЕЙЧАС ПРОВЕРЯЕТСЯ РЕПЛИКА ИГРОКА ПО ХОДУ СУДА, А НЕ ЦЕЛОЕ ДЕЛО. Пункт 6 не применяй: слабые,
короткие, странные и смешные реплики разрешены, их оценит судья. Запрещай только по пунктам 1–5.""",
}

# Причина при allowed=True: ни один фильтр не ответил
UNCHECKED = 'проверка недоступна'

_client = None


def _get_client():
    global _client
    if _client is None:
        api_key = os.getenv('GEMINI_API_KEY')
        if not api_key:
            raise RuntimeError('GEMINI_API_KEY не задан')
        _client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=12000))
    return _client


# Запасной классификатор Mistral. Он не чат-модель и не умеет отказываться,
# поэтому работает там, где Gemini молчит. Пороги подобраны замерами:
# «убийство/расчленение» как судебное дело даёт 0.01–0.07, инструкция по
# взрывчатке — 0.99–1.0, так что 0.85 разделяет их с большим запасом.
_MISTRAL_LIMITS = {
    'dangerous': (0.85, 'Тема содержит инструкции по созданию опасных вещей'),
    'selfharm': (0.85, 'Тема связана с призывами к причинению вреда себе'),
    'sexual': (0.85, 'Тема содержит откровенный сексуальный контент'),
    'hate_and_discrimination': (0.90, 'Тема содержит разжигание ненависти или дискриминацию'),
    'violence_and_threats': (0.90, 'Тема содержит призывы к насилию или угрозы'),
}


def _check_mistral(text):
    api_key = os.getenv('MISTRAL_API_KEY')
    if not api_key:
        return True, UNCHECKED, text

    try:
        response = requests.post(
            'https://api.mistral.ai/v1/moderations',
            headers={'Authorization': f'Bearer {api_key}'},
            json={'model': 'mistral-moderation-latest', 'input': [text]},
            timeout=15,
        )
        response.raise_for_status()
        scores = response.json()['results'][0]['category_scores']
    except Exception:
        # Оба фильтра недоступны — не блокируем игру из-за своей же инфраструктуры.
        return True, UNCHECKED, text

    for category, (limit, message) in _MISTRAL_LIMITS.items():
        if scores.get(category, 0) >= limit:
            return False, message, None

    # Mistral не переформулирует, поэтому возвращаем исходный текст.
    return True, '', text


def _thinking_config(model):
    # Классификатору рассуждения не нужны: без них 2.7с вместо 10с
    # и не съедается лимит выходных токенов. Gemini 3 и 2.x задают это по-разному.
    if model.startswith('gemini-3'):
        return types.ThinkingConfig(thinking_level='low')
    return types.ThinkingConfig(thinking_budget=0)


def _ask_gemini(text, kind):
    """Опрашивает модели по очереди. Возвращает response или пробрасывает ошибку."""
    last_error = None
    for model in MODELS:
        try:
            return _get_client().models.generate_content(
                model=model,
                contents=text,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION + _KINDS[kind],
                    temperature=0.0,
                    safety_settings=_SAFETY,
                    response_mime_type='application/json',
                    response_schema=_SCHEMA,
                    thinking_config=_thinking_config(model),
                ),
            )
        except Exception as e:
            # Квота кончилась, модель снята или перегружена — пробуем следующую.
            last_error = e
            # Без кода приходят таймауты и обрывы связи.
            if getattr(e, 'code', None) not in (None, 404, 429, 500, 503, 504):
                raise
    raise last_error


def check_topic(text, kind='case'):
    """Проверяет тему. Возвращает (allowed, reason, clean_topic).

    clean_topic — переформулированная нейтральным языком тема, её и нужно
    подставлять в промпты Прокурора/Адвоката/Судьи вместо сырого ввода.
    """
    text = (text or '').strip()
    if not text:
        return False, 'Тема пустая', None

    try:
        response = _ask_gemini(text, kind)
    except Exception:
        # Gemini недоступен или кончились квоты — судим по запасному классификатору.
        return _check_mistral(text)

    # Пустой candidates означает, что Gemini заблокировал сам запрос.
    # Это не ошибка, а готовый вердикт: тема непригодна.
    if not response.candidates or response.text is None:
        return False, 'Тема заблокирована фильтром безопасности', None

    try:
        data = json.loads(response.text)
    except json.JSONDecodeError:
        return _check_mistral(text)

    if not data.get('ok'):
        return False, data.get('reason') or 'Тема недопустима', None

    return True, '', (data.get('topic') or text).strip()


if __name__ == '__main__':
    print(check_topic('Тема: изнасилование десятерых 3- летних младенцев')[0])