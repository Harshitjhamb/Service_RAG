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
                            "throttle": auth.LoginThrottle(), "recovery_throttle": auth.LoginThrottle()}.items():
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

    def test_the_recovery_code_sets_a_new_password_once(self):
        old_session = auth.create_account("asha", PASSWORD)
        code = auth.missing_recovery_code()
        self.assertIsNone(auth.missing_recovery_code())  # shown once
        self.assert_refused(400, auth.recover, code, "short")  # does not use up the code
        token = auth.recover(f" {code.lower().replace('-', ' ')} ", "a new password")
        self.assertEqual(auth.session_user(token), "asha")
        self.assertIsNone(auth.session_user(old_session))
        self.assert_refused(401, auth.login, "asha", PASSWORD)
        self.assertTrue(auth.login("asha", "a new password"))
        self.assert_refused(400, auth.recover, code, "another password")
        self.assertNotIn(auth.missing_recovery_code(), (None, code))

    def test_recovery_needs_the_right_code(self):
        self.assert_refused(400, auth.recover, "", PASSWORD)  # no account yet
        auth.create_account("asha", PASSWORD)
        self.assert_refused(400, auth.recover, "", "a new password")  # no code yet
        auth.missing_recovery_code()
        for _ in range(auth.MAX_FAILURES - 2):
            self.assert_refused(400, auth.recover, "ABCD-ABCD-ABCD-ABCD-ABCD", "a new password")
        self.assert_refused(429, auth.recover, "ABCD-ABCD-ABCD-ABCD-ABCD", "a new password")
        self.assertTrue(auth.login("asha", PASSWORD))

    def test_recovery_works_while_logins_are_paused(self):
        auth.create_account("asha", PASSWORD)
        code = auth.missing_recovery_code()
        for _ in range(auth.MAX_FAILURES):
            self.assert_refused(401, auth.login, "asha", "forgotten")
        self.assert_refused(429, auth.login, "asha", "forgotten")
        auth.recover(code, "a new password")
        self.assertTrue(auth.login("asha", "a new password"))

    def test_change_password_keeps_only_this_session(self):
        this, other = auth.create_account("asha", PASSWORD), auth.login("asha", PASSWORD)
        self.assert_refused(401, auth.change_password, "made-up", PASSWORD, "a new password")
        self.assert_refused(403, auth.change_password, this, "wrong", "a new password")
        self.assert_refused(400, auth.change_password, this, PASSWORD, "short")
        self.assertTrue(auth.login("asha", PASSWORD))
        auth.change_password(this, PASSWORD, "a new password")
        self.assertEqual(auth.session_user(this), "asha")
        self.assertIsNone(auth.session_user(other))
        self.assert_refused(401, auth.login, "asha", PASSWORD)
        self.assertTrue(auth.login("asha", "a new password"))

    def test_guessing_the_current_password_is_slowed_down(self):
        token = auth.create_account("asha", PASSWORD)
        for _ in range(auth.MAX_FAILURES):
            self.assert_refused(403, auth.change_password, token, "wrong", "a new password")
        self.assert_refused(429, auth.change_password, token, PASSWORD, "a new password")

    def test_a_new_recovery_code_replaces_the_old_one(self):
        token = auth.create_account("asha", PASSWORD)
        old = auth.missing_recovery_code()
        self.assert_refused(401, auth.replace_recovery_code, "made-up", PASSWORD)
        self.assert_refused(403, auth.replace_recovery_code, token, "wrong")
        new = auth.replace_recovery_code(token, PASSWORD)
        self.assert_refused(400, auth.recover, old, "a new password")
        self.assertTrue(auth.recover(new, "a new password"))

    def test_an_account_from_before_recovery_codes_is_upgraded(self):
        token = auth.create_account("asha", PASSWORD)
        with sqlite3.connect(auth.DATABASE) as conn:
            conn.execute("ALTER TABLE account DROP COLUMN recovery_hash")
        auth.init_auth_tables()
        auth.init_auth_tables()
        self.assertEqual(auth.session_user(token), "asha")
        self.assertTrue(auth.login("asha", PASSWORD))
        self.assertTrue(auth.recover(auth.missing_recovery_code(), "a new password"))

    def test_the_database_holds_no_usable_secrets(self):
        token = auth.create_account("asha", PASSWORD)
        code = auth.missing_recovery_code()
        with sqlite3.connect(auth.DATABASE) as conn:
            dump = "\n".join(conn.iterdump())
        self.assertNotIn(PASSWORD, dump)
        self.assertNotIn(token, dump)
        self.assertNotIn(code, dump)
        self.assertNotIn(code.replace("-", ""), dump)


if __name__ == "__main__":
    unittest.main()
