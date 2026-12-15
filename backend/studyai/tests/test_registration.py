"""Registration error-code contract (2026-12-15 regression): a valid
username was rejected with a misleading username-format message when the
real problem was the password. Each failure now carries a distinct
stable code so the frontend localizes the actual problem."""
import json

from django.test import TestCase


class RegistrationCodeTests(TestCase):
    def _register(self, username, password):
        self.client.get("/api/auth/csrf/")
        return self.client.post(
            "/api/auth/register/",
            data=json.dumps({"username": username, "password": password}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=self.client.cookies["csrftoken"].value,
        )

    def test_valid_username_with_strong_password_succeeds(self):
        res = self._register("sidimed4", "xK9!mQ2vLp8z")
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.json()["username"], "sidimed4")

    def test_surrounding_whitespace_is_trimmed(self):
        res = self._register("  sidimed4  ", "xK9!mQ2vLp8z")
        self.assertEqual(res.status_code, 201, res.content)

    def test_password_too_similar_to_username_has_own_code(self):
        res = self._register("sidimed4", "sidimed4pw")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "password_similar")

    def test_common_password_code(self):
        res = self._register("learner99", "password123")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "password_common")

    def test_short_password_code(self):
        res = self._register("learner99", "abc1")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "password_short")

    def test_numeric_password_code(self):
        res = self._register("learner99", "84729103")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "password_numeric")

    def test_invalid_username_code(self):
        res = self._register("bad name!", "xK9!mQ2vLp8z")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "username_invalid")

    def test_taken_username_code(self):
        self.assertEqual(self._register("learner99", "xK9!mQ2vLp8z").status_code, 201)
        self.client.post("/api/auth/logout/", HTTP_X_CSRFTOKEN=self.client.cookies["csrftoken"].value)
        res = self._register("Learner99", "xK9!mQ2vLp8z")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error"]["code"], "username_taken")


class InvisibleCharacterTests(TestCase):
    """iOS keyboards/autofill can insert zero-width format characters
    that are invisible in the field but failed username validation and
    login (production incident 2026-12-15, phone-only failures)."""

    def test_register_with_zero_width_characters_succeeds(self):
        self.client.get("/api/auth/csrf/")
        res = self.client.post(
            "/api/auth/register/",
            data=json.dumps({"username": "ro\u200bro\u200b", "password": "xK9!mQ2vLp8z"}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=self.client.cookies["csrftoken"].value,
        )
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.json()["username"], "roro")

    def test_login_with_zero_width_and_case_difference_succeeds(self):
        self.client.get("/api/auth/csrf/")
        tok = self.client.cookies["csrftoken"].value
        res = self.client.post(
            "/api/auth/register/",
            data=json.dumps({"username": "CaseUser9", "password": "xK9!mQ2vLp8z"}),
            content_type="application/json", HTTP_X_CSRFTOKEN=tok)
        self.assertEqual(res.status_code, 201, res.content)
        self.client.post("/api/auth/logout/", HTTP_X_CSRFTOKEN=self.client.cookies["csrftoken"].value)
        tok = self.client.cookies["csrftoken"].value
        res = self.client.post(
            "/api/auth/login/",
            data=json.dumps({"username": "\u200bcaseuser9", "password": "xK9!mQ2vLp8z"}),
            content_type="application/json", HTTP_X_CSRFTOKEN=tok)
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["username"], "CaseUser9")
