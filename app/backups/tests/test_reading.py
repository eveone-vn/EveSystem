import json
from urllib.parse import urlencode

from django.test import SimpleTestCase

from backups.reading import FAILED, OK, PARTIAL, UNREAD, read, text_of

# Câu thật của Active Backup for Business chưa lấy được từ NAS thật nên thử nhiều cách viết.
CASES = [
    ('Backup task "SRV-FILE" on NAS-TRUSO has been completed.', OK, "SRV-FILE"),
    ("The backup task [SRV-ESXI 01] on NAS-TRUSO was successfully completed.", OK, "SRV-ESXI 01"),
    ("Backup task SRV-AD hằng đêm on NAS-TRUSO has completed", OK, "SRV-AD hằng đêm"),
    ("SRV-WEB on NAS-TRUSO has been completed.\nBackup finished with 0 errors", OK, "SRV-WEB"),
    ("Task name: PC-KETOAN\nStatus: Successful\nBackup size: 2 GB", OK, "PC-KETOAN"),
    ('Backup task "SRV-FILE" on NAS-TRUSO was partially completed.', PARTIAL, "SRV-FILE"),
    ("Backup task SRV-ERP on NAS-TRUSO has failed. Not enough space", FAILED, "SRV-ERP"),
    ("Active Backup for Business: job 'Error-Log' completed", OK, "Error-Log"),
    ("Backup task SRV-ERP on NAS-TRUSO did not complete: canceled by user", FAILED, "SRV-ERP"),
    ("Backup task SRV-ERP on NAS-TRUSO has started.", UNREAD, ""),
    ("Restore task SRV-ERP on NAS-TRUSO has been completed.", UNREAD, ""),
    ("This is a test message from Synology", UNREAD, ""),
    ("Volume 1 on NAS-TRUSO has failed", UNREAD, ""),
    ("", UNREAD, ""),
]


class ReadingTests(SimpleTestCase):
    def test_words(self):
        for text, state, job in CASES:
            with self.subTest(text):
                report = read(text.encode())
                self.assertEqual((report.state, report.job), (state, job))

    def test_shapes(self):
        text = 'Backup task "SRV-FILE" on NAS has been completed.'
        payload = json.dumps({"text": text})
        for body in (
            text,
            json.dumps({"title": "NAS", "description": text}),
            json.dumps({"embeds": [{"value": text}]}),
            # DSM có bản đặt xuống dòng thật bên trong chuỗi JSON.
            '{"text": "[NAS]\nBackup task \\"SRV-FILE\\" on NAS has been completed."}',
            urlencode({"text": text}),
            urlencode({"payload": payload}),
        ):
            with self.subTest(body[:30]):
                report = read(body.encode())
                self.assertEqual((report.state, report.job), (OK, "SRV-FILE"))

    def test_strange_bytes_do_not_break(self):
        self.assertEqual(read(b"\xff\x00\xfe{[").state, UNREAD)
        self.assertEqual(read(("[" * 50000).encode()).state, UNREAD)
        self.assertEqual(text_of(b'{"a": 1, "b": null}'), "")
