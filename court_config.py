# id = "<сервис>/<точное имя модели у провайдера>", по нему ходит ai_client.
# Список сверен с сервисами 22.12.2026. "enabled": False — модель не показывается
# игроку; чтобы вернуть, устраните причину из комментария и уберите флаг.
ALL_COURT_MODELS = [
    # === Groq ===
    {"id": "groq/openai/gpt-oss-120b", "name": "GPT-OSS 120B", "service": "Groq", "strength": 5,
     "speed": "Мгновенно", "speed_cls": "instant", "russian": "good", "tokens": "Затратная"},
    {"id": "groq/qwen/qwen3.8-27b", "name": "Qwen 3.8 27B", "service": "Groq", "strength": 4,
     "speed": "Мгновенно", "speed_cls": "instant", "russian": "good", "tokens": "Средняя"},
    {"id": "groq/openai/gpt-oss-20b", "name": "GPT-OSS 20B", "service": "Groq", "strength": 3,
     "speed": "Мгновенно", "speed_cls": "instant", "russian": "good", "tokens": "Средняя"},

    # === Cloudflare ===
    {"id": "cloudflare/@cf/openai/gpt-oss-120b", "name": "GPT-OSS 120B", "service": "Cloudflare", "strength": 5,
     "speed": "Средне", "speed_cls": "mid", "russian": "good", "tokens": "Затратная"},
    {"id": "cloudflare/@cf/meta/llama-3.3-70b-instruct-fp8-fast", "name": "Llama 3.3 70B", "service": "Cloudflare", "strength": 5,
     "speed": "Быстро", "speed_cls": "fast", "russian": "good", "tokens": "Средняя"},
    {"id": "cloudflare/@cf/qwen/qwen3.8-27b", "name": "Qwen 3.8 27B", "service": "Cloudflare", "strength": 4,
     "speed": "Средне", "speed_cls": "mid", "russian": "good", "tokens": "Средняя"},
    {"id": "cloudflare/@cf/google/gemma-4-26b-a4b-it", "name": "Gemma 4 26B", "service": "Cloudflare", "strength": 4,
     "speed": "Средне", "speed_cls": "mid", "russian": "good", "tokens": "Средняя"},
    {"id": "cloudflare/@cf/mistralai/mistral-small-3.1-24b-instruct", "name": "Mistral Small 3.1", "service": "Cloudflare", "strength": 3,
     "speed": "Быстро", "speed_cls": "fast", "russian": "good", "tokens": "Экономная"},

    # === Gemini ===
    {"id": "gemini/gemini-3.8-flash", "name": "Gemini 3.8 Flash", "service": "Gemini", "strength": 5,
     "speed": "Средне", "speed_cls": "mid", "russian": "good", "tokens": "Средняя"},
    {"id": "gemini/gemini-3.5-flash", "name": "Gemini 3.5 Flash", "service": "Gemini", "strength": 4,
     "speed": "Средне", "speed_cls": "mid", "russian": "good", "tokens": "Средняя"},
    {"id": "gemini/gemini-2.5-flash", "name": "Gemini 2.5 Flash", "service": "Gemini", "strength": 3,
     "speed": "Быстро", "speed_cls": "fast", "russian": "good", "tokens": "Экономная"},
    {"id": "gemini/gemini-3.5-flash-lite", "name": "Gemini 3.5 Flash Lite", "service": "Gemini", "strength": 3,
     "speed": "Быстро", "speed_cls": "fast", "russian": "good", "tokens": "Экономная"},

    # === OpenRouter (бесплатные, часто упираются в общий лимит) ===
    {"id": "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free", "name": "Nemotron 3 Ultra", "service": "OpenRouter", "strength": 5,
     "speed": "Средне", "speed_cls": "mid", "russian": "mid", "tokens": "Затратная"},
    {"id": "openrouter/z-ai/glm-5.3:free", "name": "GLM 5.3", "service": "OpenRouter", "strength": 5,
     "speed": "Средне", "speed_cls": "mid", "russian": "good", "tokens": "Затратная"},
    {"id": "openrouter/google/gemma-4-31b-it:free", "name": "Gemma 4 31B", "service": "OpenRouter", "strength": 4,
     "speed": "Средне", "speed_cls": "mid", "russian": "good", "tokens": "Средняя"},

    # === Mistral: 402, у ключа нет подписки ===
    {"id": "mistral/mistral-medium-latest", "name": "Mistral Medium", "service": "Mistral", "strength": 4,
     "speed": "Быстро", "speed_cls": "fast", "russian": "good", "tokens": "Средняя", "enabled": False},
    {"id": "mistral/mistral-small-latest", "name": "Mistral Small", "service": "Mistral", "strength": 3,
     "speed": "Быстро", "speed_cls": "fast", "russian": "good", "tokens": "Экономная", "enabled": False},
    {"id": "mistral/ministral-14b-latest", "name": "Ministral 14B", "service": "Mistral", "strength": 3,
     "speed": "Быстро", "speed_cls": "fast", "russian": "good", "tokens": "Экономная", "enabled": False},

    # === Cerebras: 402, нужна оплата ===
    {"id": "cerebras/gpt-oss-120b", "name": "GPT-OSS 120B", "service": "Cerebras", "strength": 5,
     "speed": "Быстро", "speed_cls": "fast", "russian": "good", "tokens": "Затратная", "enabled": False},
    {"id": "cerebras/qwen-3.8-27b", "name": "Qwen 3.8 27B", "service": "Cerebras", "strength": 4,
     "speed": "Быстро", "speed_cls": "fast", "russian": "good", "tokens": "Средняя", "enabled": False},

    # === GigaChat: в .env нужен GIGACHAT_CA_BUNDLE — путь к корневому сертификату Минцифры ===
    {"id": "gigachat/GigaChat", "name": "GigaChat (Сбер)", "service": "GigaChat", "strength": 3,
     "speed": "Средне", "speed_cls": "mid", "russian": "native", "tokens": "Средняя", "enabled": False},
]

COURT_MODELS = [m for m in ALL_COURT_MODELS if m.get("enabled", True)]

CLASSIC_COURT_ROLES = [
    {"key": "prosecutor", "name": "Прокурор", "accent": "red"},
    {"key": "advocate", "name": "Адвокат", "accent": "blue"},
    {"key": "judge", "name": "Судья", "accent": "gold"},
]

PROMPT_VERSIONS = [
    {
        "key": "FULL",
        "name": "FULL — Максимальное качество",
        "tokens": "1500-4000",
        "icon": "⭐",
        "desc": "Детальные аргументы, глубокий анализ",
        "tags": ["Глубокий", "Качественный", "Premium"]
    },
    {
        "key": "MEDIUM",
        "name": "MEDIUM — Оптимальный баланс",
        "tokens": "400-1000",
        "icon": "⚖️",
        "desc": "Хорошее качество, экономия токенов",
        "tags": ["Баланс", "Основной", "Экономный"]
    },
    {
        "key": "COMPACT",
        "name": "COMPACT — Быстро и дёшево",
        "tokens": "100-400",
        "icon": "⚡",
        "desc": "Быстрые игры, минимальные затраты",
        "tags": ["Быстрый", "Экономичный", "Массовый"]
    },
]
