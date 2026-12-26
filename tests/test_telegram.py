import json
import unittest
from unittest.mock import patch

from scripts import tg_dinleyici as listener

OWNER = 123456789


class TelegramTests(unittest.TestCase):
    def setUp(self):
        self.message = {"from": {"id": OWNER}, "chat": {"id": OWNER, "type": "private"}}

    def test_private_and_edited(self):
        for key in ("message", "edited_message"):
            self.assertIs(listener.authorized_message({key: self.message}, OWNER), self.message)

    def test_foreign_sender(self):
        self.message["from"]["id"] = OWNER + 1
        self.assertIsNone(listener.authorized_message({"message": self.message}, OWNER))

    def test_group_and_wrong_chat(self):
        for chat, kind in ((-OWNER, "group"), (OWNER, "group"), (OWNER + 1, "private")):
            self.message["chat"] = {"id": chat, "type": kind}
            self.assertIsNone(listener.authorized_message({"edited_message": self.message}, OWNER))

    def test_callback(self):
        update = {"callback_query": {"message": self.message, "from": {"id": OWNER + 1}}}
        self.assertIsNone(listener.authorized_message(update, OWNER))

    def test_missing_or_invalid_config(self):
        for value in ("", "0", "-1", "invalid"):
            with patch.object(listener, "setting", return_value=value):
                with self.assertRaisesRegex(SystemExit, "MCP_TELEGRAM_CHAT_ID"):
                    listener.main()

    def test_pending(self):
        row = dict(durum="bekliyor", from_id=OWNER, chat_id=OWNER, chat_type="private")
        rows = [row, dict(row, from_id=OWNER + 1), dict(row, chat_id=-OWNER),
                dict(row, durum="tamamlandi"), dict(durum="bekliyor", chat_id=OWNER)]
        self.assertEqual(list(listener.pending(map(json.dumps, rows), OWNER)), [row])
