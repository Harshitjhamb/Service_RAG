"""Run from settings-service/:  python -m unittest discover -s tests"""

import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import auth  # noqa: E402

PASSWORD = "correct horse"


class AuthTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name, value in {"DATABASE": os.path.join(folder.name, "settings.db"), "SCRYPT_N": 2 ** 4,
                            "throttle": auth.LoginThrottle()}.items():
            patcher = mock.patch.object(auth, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        auth.init_auth_tables()

    def assert_refused(self, status, action, *args):
        with self.assertRaises(auth.AuthError) as caught:
            action(*args)
        self.assertEqual(caught.exception.status, status)
        return caught.exception.message

    def test_sign_up_closes_after_the_first_account(self):
        self.assertIsNone(auth.account_name())
        token = auth.create_account(" asha ", PASSWORD)
        self.assertEqual(auth.session_user(token), "asha")
        self.assert_refused(409, auth.create_account, "intruder", PASSWORD)
        self.assertEqual(auth.account_name(), "asha")

    def test_simultaneous_sign_ups_create_one_account(self):
        results = []

        def sign_up(name):
            try:
                results.append(auth.create_account(name, PASSWORD))
            except auth.AuthError as e:
                results.append(e.status)

        threads = [threading.Thread(target=sign_up, args=(f"user{i}",)) for i in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(results.count(409), 7)

    def test_login(self):
        auth.create_account("Asha", PASSWORD)
        self.assertEqual(auth.session_user(auth.login("asha", PASSWORD)), "Asha")
        wrong_password = self.assert_refused(401, auth.login, "Asha", "wrong")
        wrong_name = self.assert_refused(401, auth.login, "someone", PASSWORD)
        self.assertEqual(wrong_password, wrong_name)  # does not say which one was wrong

    def test_login_without_an_account(self):
        self.assert_refused(401, auth.login, "", "")

    def test_weak_sign_ups_are_refused(self):
        self.assert_refused(400, auth.create_account, "asha", "short")
        self.assert_refused(400, auth.create_account, "asha", "x" * 129)
        self.assert_refused(400, auth.create_account, "  ", PASSWORD)
        self.assertIsNone(auth.account_name())

    def test_repeated_failures_pause_logins(self):
        auth.create_account("asha", PASSWORD)
        for _ in range(auth.MAX_FAILURES):
            self.assert_refused(401, auth.login, "asha", "wrong")
        self.assertIn("Try again in", self.assert_refused(429, auth.login, "asha", PASSWORD))
        with mock.patch.object(auth.time, "monotonic", return_value=auth.time.monotonic() + auth.LOCK_SECONDS + 1):
            self.assertTrue(auth.login("asha", PASSWORD))

    def test_a_successful_login_clears_the_failures(self):
        auth.create_account("asha", PASSWORD)
        for _ in range(3):
            for _ in range(auth.MAX_FAILURES - 1):
                self.assert_refused(401, auth.login, "asha", "wrong")
            auth.login("asha", PASSWORD)

    def test_logout_and_expiry_end_a_session(self):
        first, second = auth.create_account("asha", PASSWORD), auth.login("asha", PASSWORD)
        auth.logout(first)
        self.assertIsNone(auth.session_user(first))
        self.assertEqual(auth.session_user(second), "asha")
        with mock.patch.object(auth.time, "time", return_value=auth.time.time() + auth.SESSION_SECONDS + 1):
            self.assertIsNone(auth.session_user(second))
        self.assertIsNone(auth.session_user(""))

    def test_reset_password_logs_out_everywhere(self):
        self.assert_refused(404, auth.reset_password, PASSWORD)
        token = auth.create_account("asha", PASSWORD)
        auth.reset_password("a new password")
        self.assertIsNone(auth.session_user(token))
        self.assert_refused(401, auth.login, "asha", PASSWORD)
        self.assertTrue(auth.login("asha", "a new password"))

    def test_the_database_holds_no_usable_secrets(self):
        token = auth.create_account("asha", PASSWORD)
        with sqlite3.connect(auth.DATABASE) as conn:
            dump = "\n".join(conn.iterdump())
        self.assertNotIn(PASSWORD, dump)
        self.assertNotIn(token, dump)


if __name__ == "__main__":
    unittest.main()
