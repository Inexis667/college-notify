import os
import json


def analyze_text(text: str):
    """
    Гибридный ИИ-анализ текста уведомления.
    1. Если задан OPENAI_API_KEY — пробует запросить настоящую LLM.
    2. Если ключа нет или произошла ошибка — использует локальный эвристический классификатор.
    Возвращает: (priority, tags, summary)
    """
    api_key = os.environ.get("OPENAI_API_KEY")

    if api_key:
        try:
            import urllib.request

            prompt = (
                "Ты — ИИ-ассистент колледжа. Проанализируй текст уведомления для студентов. "
                "Верни СТРОГО JSON без markdown-разметки с ключами:\n"
                "- priority: одно из 'Критично', 'Высокое', 'Обычное'\n"
                "- tags: список из 1-3 тегов (например, Дедлайн, Экзамен, Расписание, Собрание, Общее)\n"
                "- summary: краткое резюме до 80 символов.\n\n"
                f"Текст уведомления: {text}"
            )

            data = json.dumps({
                "model": "gpt-4o-mini",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.2
            }).encode("utf-8")

            req = urllib.request.Request(
                "https://api.openai.com/v1/chat/completions",
                data=data,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}"
                }
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                content = result["choices"][0]["message"]["content"]
                parsed = json.loads(content)
                priority = parsed.get("priority", "Обычное")
                tags = ", ".join(parsed.get("tags", ["Общее"]))
                summary = parsed.get("summary", text[:80])
                return priority, tags, summary
        except Exception as e:
            print(f"[AI Service] Ошибка API ({e}), переключаемся на локальный анализ.")

    # --- Fallback: локальный интеллектуальный анализ ---
    text_lower = text.lower()
    tags = []
    priority = "Обычное"
    summary = text[:80] + "..." if len(text) > 80 else text

    critical_words = ["экзамен", "дедлайн", "сдать", "обязательно", "явка", "пропуск", "отчисление", "срочно", "приказ"]
    high_words = ["замена", "отмена", "перенос", "собрание", "консультация", "зачет", "изменения"]
    info_words = ["мероприятие", "лекция", "семинар", "вопрос", "кружок", "спорт"]

    if any(w in text_lower for w in critical_words):
        priority = "Критично"
        summary = "⚠️ " + summary
    elif any(w in text_lower for w in high_words):
        priority = "Высокое"

    if "экзамен" in text_lower or "зачет" in text_lower:
        tags.append("Экзамен/Зачет")
    if "дедлайн" in text_lower or "сдать" in text_lower or "курсов" in text_lower:
        tags.append("Дедлайн")
    if "замена" in text_lower or "перенос" in text_lower or "расписан" in text_lower:
        tags.append("Расписание")
    if "собрание" in text_lower:
        tags.append("Собрание")
    if "приказ" in text_lower or "отчислен" in text_lower:
        tags.append("Приказ")
    if not tags:
        tags.append("Общее")

    return priority, ", ".join(tags), summary