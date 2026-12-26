# -*- coding: utf-8 -*-
"""Telegram long-poll listener.

Writes each authorized message to telegram_kuyruk/gelen_mesajlar.jsonl the
moment it arrives, so the Claude Code loop can read it from disk instead of
polling the Bot API itself. Photos and documents are downloaded next to it.

Only ONE process may long-poll a given bot. A second one gets 409 Conflict.

Config: MCP_TELEGRAM_TOKEN and MCP_TELEGRAM_CHAT_ID, from the environment or from a .env file in the
repo root (see .env.example). No credentials live in this file.
"""
import json, os, sys, time
import requests

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KUYRUK = os.environ.get("TELEGRAM_KUYRUK") or os.path.join(BASE, "telegram_kuyruk")
OFFSET_F = os.path.join(KUYRUK, "tg_skill_offset.txt")
GELEN_F = os.path.join(KUYRUK, "gelen_mesajlar.jsonl")
LOG_F = os.path.join(KUYRUK, "tg_dinleyici.log")


def setting(name):
    if name in os.environ:
        return os.environ[name].strip()
    env_path = os.path.join(BASE, ".env")
    if os.path.exists(env_path):
        with open(env_path, encoding="utf-8") as f:
            for line in f:
                if line.startswith(name + "="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def owner_id():
    value = setting("MCP_TELEGRAM_CHAT_ID")
    if not (value.isascii() and value.isdecimal() and 0 < len(value) <= 19 and int(value) > 0):
        raise SystemExit("MCP_TELEGRAM_CHAT_ID must be a positive private user ID (env or .env)")
    return int(value)


def allowed(owner, sender, chat, kind):
    return (type(owner) is int and owner > 0 and kind == "private"
            and type(sender) is int and type(chat) is int and sender == chat == owner)


def authorized_message(update, owner):
    # Callback messages describe the bot's original post, not the caller.
    if "callback_query" in update:
        return None
    message = update.get("message") or update.get("edited_message") or {}
    sender = message.get("from") or {}
    chat = message.get("chat") or {}
    if allowed(owner, sender.get("id"), chat.get("id"), chat.get("type")):
        return message


def pending(lines, owner):
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if (isinstance(row, dict) and row.get("durum") == "bekliyor"
                and allowed(owner, row.get("from_id"), row.get("chat_id"), row.get("chat_type"))):
            yield row


def log(msg):
    with open(LOG_F, "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


def indir(tok, file_id, hedef_dir, ad):
    """Download a Telegram file into hedef_dir/ad, return the path."""
    fi = requests.get("https://api.telegram.org/bot%s/getFile" % tok,
                      params={"file_id": file_id}, timeout=30).json()
    yol = fi["result"]["file_path"]
    veri = requests.get("https://api.telegram.org/file/bot%s/%s" % (tok, yol),
                        timeout=120).content
    os.makedirs(hedef_dir, exist_ok=True)
    hedef = os.path.join(hedef_dir, ad)
    with open(hedef, "wb") as f:
        f.write(veri)
    return hedef, len(veri)


def main():
    owner = owner_id()
    if sys.argv[1:] == ["--pending"]:
        if os.path.exists(GELEN_F):
            with open(GELEN_F, encoding="utf-8") as lines:
                for row in pending(lines, owner):
                    print(json.dumps(row))
        return
    tok = setting("MCP_TELEGRAM_TOKEN")
    if not tok:
        raise SystemExit("MCP_TELEGRAM_TOKEN not set (env or .env)")
    os.makedirs(KUYRUK, exist_ok=True)
    offset = 0
    if os.path.exists(OFFSET_F):
        try:
            offset = int(open(OFFSET_F).read().strip())
        except Exception:
            pass
    log("listener started, offset=%s" % offset)
    while True:
        try:
            r = requests.get(
                "https://api.telegram.org/bot%s/getUpdates" % tok,
                params={"timeout": 50, "offset": offset or None}, timeout=60)
            if r.status_code == 409:
                log("409 CONFLICT - another process is polling the same bot")
                time.sleep(10)
                continue
            data = r.json()
            for u in data.get("result", []):
                offset = u["update_id"] + 1
                with open(OFFSET_F, "w") as f:
                    f.write(str(offset))
                m = authorized_message(u, owner)
                if m is None:
                    continue
                kayit = {
                    "update_id": u["update_id"],
                    "from_id": m["from"]["id"],
                    "chat_id": m["chat"]["id"],
                    "chat_type": m["chat"]["type"],
                    "text": m.get("text") or m.get("caption") or "",
                    "ts": m.get("date"),
                    "durum": "bekliyor",
                }
                if m.get("photo"):
                    try:
                        kayit["resim"], _ = indir(
                            tok, m["photo"][-1]["file_id"],
                            os.path.join(KUYRUK, "gelen_resimler"),
                            "%s.jpg" % u["update_id"])
                    except Exception as e:
                        log("photo download failed: %r" % e)
                # Documents matter as much as photos: a zip/csv/xlsx sent to the
                # bot is silently lost if only photos are handled.
                if m.get("document"):
                    try:
                        d = m["document"]
                        ad = d.get("file_name") or ("%s.bin" % u["update_id"])
                        kayit["dosya"], n = indir(
                            tok, d["file_id"],
                            os.path.join(KUYRUK, "gelen_dosyalar"),
                            "%s_%s" % (u["update_id"], ad))
                        log("document saved: %s (%d bytes)" % (ad, n))
                    except Exception as e:
                        log("document download failed: %r" % e)
                with open(GELEN_F, "a", encoding="utf-8") as f:
                    f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
                log("message received: %s" % kayit["text"][:80])
        except Exception as e:
            log("error: %r" % e)
            time.sleep(10)


if __name__ == "__main__":
    main()
