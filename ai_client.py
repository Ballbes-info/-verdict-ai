"""Единая точка обращения к ИИ-моделям участников суда.

id модели из court_config имеет вид "<сервис>/<имя у провайдера>".
Все сервисы понимают формат OpenAI chat/completions, отличаются только
адрес и ключ; у GigaChat дополнительно нужен временный токен.
"""

import os
import re
import threading
import time
import uuid
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / '.env')

# сервис: (адрес, переменная с ключом)
PROVIDERS = {
    'groq': ('https://api.groq.com/openai/v1', 'GROQ_API_KEY'),
    'mistral': ('https://api.mistral.ai/v1', 'MISTRAL_API_KEY'),
    'cerebras': ('https://api.cerebras.ai/v1', 'CEREBRAS_API_KEY'),
    'openrouter': ('https://openrouter.ai/api/v1', 'OPENROUTER_API_KEY'),
    'github': ('https://models.github.ai/inference', 'GITHUB_API_KEY'),
    'gemini': ('https://generativelanguage.googleapis.com/v1beta/openai', 'GEMINI_API_KEY'),
    'cloudflare': ('https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1', 'CLOUDFLARE_API_KEY'),
    'gigachat': ('https://gigachat.devices.sberbank.ru/api/v1', 'GIGACHAT_AUTH_KEY'),
}

TIMEOUT = (10, 90)


class ModelError(Exception):
    """Модель не ответила. Текст исключения можно показывать игроку."""


def _giga_verify():
    # Сертификат Сбера подписан корневым центром Минцифры, которого нет в certifi.
    # Путь к его .pem задаётся в .env; отключать проверку TLS нельзя — утечёт ключ.
    return os.getenv('GIGACHAT_CA_BUNDLE') or True


_giga_token = {'value': None, 'expires': 0}
_giga_lock = threading.Lock()


def _gigachat_token(auth_key):
    with _giga_lock:
        if _giga_token['expires'] - 60 > time.time():
            return _giga_token['value']
        response = requests.post(
            'https://ngw.devices.sberbank.ru:9443/api/v2/oauth',
            headers={'Authorization': f'Basic {auth_key}', 'RqUID': str(uuid.uuid4())},
            data={'scope': 'GIGACHAT_API_PERS'},
            timeout=TIMEOUT,
            verify=_giga_verify(),
        )
        response.raise_for_status()
        data = response.json()
        _giga_token.update(value=data['access_token'], expires=data['expires_at'] / 1000)
        return _giga_token['value']


def _clean(text):
    """Убирает служебные размышления reasoning-моделей."""
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.S)
    text = text.split('</think>')[-1]   # открывающий тег иногда теряется
    text = text.split('<think>')[0]     # размышление оборвалось по лимиту
    return text.strip()


def _trim_to_sentence(text):
    """Ответ оборван лимитом: оставляем законченные предложения."""
    end = max(text.rfind(c) for c in '.!?…')
    return text[:end + 1] if end > len(text) // 3 else text.rstrip() + '…'


def _extra_params(service, model):
    """Скрытые размышления съедают весь max_tokens, и до ответа дело не доходит."""
    if service == 'cloudflare' and ('qwen' in model or 'gemma' in model):
        return {'chat_template_kwargs': {'enable_thinking': False}}
    if service == 'gemini':
        # Полностью размышления не отключить, поэтому ещё и запас по длине
        return {'reasoning_effort': 'low', 'max_tokens': 3000}
    return {}


def _retry_pause(response):
    """Сколько ждать перед повтором; None — повторять бессмысленно."""
    if response.status_code == 503:
        return 3
    if response.status_code == 429:
        try:
            pause = float(response.headers.get('retry-after', ''))
        except ValueError:
            return None
        # Минутный лимит переждём, суточный — нет
        return pause + 1 if pause <= 20 else None
    return None


def _post_with_retry(url, **kwargs):
    response = requests.post(url, **kwargs)
    pause = _retry_pause(response)
    if pause is not None:
        time.sleep(pause)
        response = requests.post(url, **kwargs)
    return response


def _http_message(status):
    if status == 429:
        return 'у модели исчерпан лимит запросов'
    if status == 402:
        return 'сервис требует оплаты'
    if status in (401, 403):
        return 'сервис не принял ключ доступа'
    if status in (400, 404, 410):
        return 'модель недоступна у провайдера'
    if status == 413:
        return 'дело слишком большое для этой модели'
    if status >= 500:
        return 'сервис перегружен, попробуйте чуть позже'
    return f'сервис ответил ошибкой {status}'


def ask_model(model_id, system, user, max_tokens=1500, temperature=0.7):
    """Возвращает текст ответа модели или бросает ModelError."""
    service, _, model = (model_id or '').partition('/')
    if service not in PROVIDERS or not model:
        raise ModelError('неизвестная модель')

    base, key_name = PROVIDERS[service]
    key = os.getenv(key_name)
    if not key:
        raise ModelError(f'не задан ключ {key_name}')

    try:
        if service == 'gigachat':
            key = _gigachat_token(key)
        elif service == 'cloudflare':
            base = base.format(account=os.getenv('CLOUDFLARE_ACCOUNT_ID', ''))

        response = _post_with_retry(
            f'{base}/chat/completions',
            headers={'Authorization': f'Bearer {key}'},
            json={
                'model': model,
                'messages': [
                    {'role': 'system', 'content': system},
                    {'role': 'user', 'content': user},
                ],
                'max_tokens': max_tokens,
                'temperature': temperature,
                **_extra_params(service, model),
            },
            timeout=TIMEOUT,
            verify=_giga_verify() if service == 'gigachat' else True,
        )
        response.raise_for_status()
        choice = response.json()['choices'][0]
        text = _clean(choice['message'].get('content') or '')
        cut = choice.get('finish_reason') == 'length'
    except requests.HTTPError as e:
        raise ModelError(_http_message(e.response.status_code)) from e
    except requests.exceptions.SSLError as e:
        raise ModelError('нет доверия к сертификату сервиса') from e
    except requests.Timeout as e:
        raise ModelError('модель слишком долго думает') from e
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise ModelError('модель прислала непонятный ответ') from e
    except requests.RequestException as e:
        raise ModelError('нет связи с сервисом') from e

    # Рассуждающая модель могла потратить весь лимит на мысли: даём ей ещё одну попытку
    if cut and len(text) < 200 and max_tokens < 3000:
        return ask_model(model_id, system, user, 3000, temperature)
    if not text:
        raise ModelError('модель прислала пустой ответ')
    if cut:
        text = _trim_to_sentence(text)
    return text
