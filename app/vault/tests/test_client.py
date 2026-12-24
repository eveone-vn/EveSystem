import json
from io import BytesIO
from unittest import mock
from urllib.error import HTTPError, URLError

from django.test import SimpleTestCase, TestCase

from accounts.models import User
from core.models import JobRun
from plans.models import Plan
from vault import reminder
from vault.client import Client, VaultProblem


class ClientTests(SimpleTestCase):
    def setUp(self):
        self.calls, self.answers = [], []
        self.client_ = Client("http://kho", "web", "bi-mat")
        self.enterContext(mock.patch("vault.client.urlopen", side_effect=self.answer))

    def answer(self, request, timeout):
        self.calls.append((request.method, request.full_url.split("/v1/")[1], request.data))
        if request.full_url.endswith("login"):
            body, status = {"auth": {"client_token": "t"}}, 200
        else:
            body, status = self.answers.pop(0)
        if status >= 400:
            raise HTTPError(request.full_url, status, "x", {}, BytesIO())
        answer = BytesIO(json.dumps(body).encode())
        answer.status = status
        return answer

    def test_reads_and_missing(self):
        self.answers = [({"data": {"data": {"value": "x"}}}, 200), ({}, 404)]
        self.assertEqual(self.client_.get("a"), "x")
        self.assertIsNone(self.client_.get("b"))
        self.assertEqual(
            [call[1] for call in self.calls], ["auth/approle/login", "eve/data/a", "eve/data/b"]
        )

    def test_old_token_is_renewed_once_and_refusal_names_no_secret(self):
        self.answers = [({}, 200), ({}, 403), ({}, 200), ({}, 403), ({}, 403)]
        self.client_.put("a", "mat-khau")
        self.client_.put("a", "mat-khau")
        with self.assertRaises(VaultProblem) as caught:
            self.client_.put("a", "mat-khau")
        self.assertNotIn("mat-khau", str(caught.exception))
        self.assertEqual(sum("login" in call[1] for call in self.calls), 3)

    def test_only_new_does_not_overwrite(self):
        self.answers = [({}, 400)]
        self.assertFalse(self.client_.put("a", "x", only_new=True))
        self.assertEqual(json.loads(self.calls[-1][2])["options"], {"cas": 0})

    def test_not_answering_or_no_account(self):
        with (
            mock.patch("vault.client.urlopen", side_effect=URLError("x")),
            self.assertRaises(VaultProblem),
        ):
            self.client_.get("a")
        with self.assertRaises(VaultProblem):
            Client("http://kho", "", "").get("a")


class ReminderTests(TestCase):
    def test_planned_once_when_there_is_a_super_admin(self):
        reminder.plan_key_check()
        self.assertFalse(Plan.objects.exists())
        User.objects.create_superuser("chu", password="x")
        for _ in range(2):
            reminder.plan_key_check()
        plan = Plan.objects.get()
        self.assertEqual((plan.cycle, plan.procedure.current.required_count), ("quarter", 4))
        Plan.objects.all().delete()
        reminder.plan_key_check()
        self.assertFalse(Plan.objects.exists())
        self.assertTrue(JobRun.objects.filter(name=reminder.DONE).exists())
