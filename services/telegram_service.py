import urllib.request
import urllib.parse
import json

# ВСТАВЬ СЮДА ТОКЕН ОТ @BotFather
TELEGRAM_BOT_TOKEN = "9167035885:AAGj9cKhinqU1Wg63wTt22VcMkGO6TBi4Aw"


def send_telegram_notification(chat_id: str, text: str):
    """
    Реальная отправка сообщения в Telegram через Bot API.
    Возвращает True при успехе, False при ошибке.
    """
    if not TELEGRAM_BOT_TOKEN or "ВСТАВЬ" in TELEGRAM_BOT_TOKEN:
        print("[Telegram] ТОКЕН НЕ ЗАДАН! Вставь токен в telegram_service.py")
        return False

    if not chat_id or chat_id == "—":
        print("[Telegram] Пропуск: не указан chat_id")
        return False

    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        data = urllib.parse.urlencode({
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML"
        }).encode("utf-8")

        req = urllib.request.Request(url, data=data)
        with urllib.request.urlopen(req, timeout=10) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            if result.get("ok"):
                print(f"[Telegram] ✅ Отправлено chat_id={chat_id}")
                return True
            else:
                print(f"[Telegram] ❌ Ошибка API: {result}")
                return False
    except Exception as e:
        print(f"[Telegram] ❌ Исключение: {e}")
        return False