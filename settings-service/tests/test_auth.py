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

PASSWORD, NEW_PASSWORD = "correct horse", "a new password"
QUESTION, ANSWER = "Name of your first pet?", "Mr Whiskers"


class AuthTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name, value in {"DATABASE": os.path.join(folder.name, "settings.db"), "SCRYPT_N": 2 ** 4,
                            "password_throttle": auth.Throttle(60), "answer_throttle": auth.Throttle(900)}.items():
            patcher = mock.patch.object(auth, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        auth.init_auth_tables()

    def sign_up(self, name="asha"):
        return auth.sign_up(name, PASSWORD, QUESTION, ANSWER)

    def name_of(self, token):
        user = auth.session_user(token)
        return user and user["username"]

    def assert_refused(self, status, action, *args):
        with self.assertRaises(auth.AuthError) as caught:
            action(*args)
        self.assertEqual(caught.exception.status, status)
        return caught.exception.message

    def test_anyone_can_sign_up_and_the_first_account_is_the_admin(self):
        self.assertFalse(auth.has_accounts())
        first, second = self.sign_up(" asha "), self.sign_up("ben")
        self.assertTrue(auth.has_accounts())
        self.assertEqual(auth.session_user(first),
                         {"id": 1, "username": "asha", "is_admin": True, "has_security_question": True})
        self.assertEqual(auth.session_user(second),
                         {"id": 2, "username": "ben", "is_admin": False, "has_security_question": True})

    def test_usernames_are_unique_even_when_sign_ups_arrive_together(self):
        results = []

        def sign_up(name):
            try:
                results.append(self.sign_up(name))
            except auth.AuthError as e:
                results.append(e.status)

        threads = [threading.Thread(target=sign_up, args=(name,)) for name in ["asha", "ASHA", " Asha "] * 3]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(results.count(409), 8)

    def test_bad_sign_ups_are_refused(self):
        for form in (("asha", "short", QUESTION, ANSWER), ("asha", "x" * 129, QUESTION, ANSWER),
                     ("  ", PASSWORD, QUESTION, ANSWER), ("x" * 65, PASSWORD, QUESTION, ANSWER),
                     ("asha", PASSWORD, " ", ANSWER), ("asha", PASSWORD, QUESTION, " x ")):
            self.assert_refused(400, auth.sign_up, *form)
        self.assertFalse(auth.has_accounts())

    def test_a_signup_code_keeps_strangers_out(self):
        self.assertFalse(auth.needs_signup_code())
        with mock.patch.object(auth.config, "SIGNUP_CODE", "let-me-in"):
            self.assertTrue(auth.needs_signup_code())
            for wrong in ("", "LET-ME-IN", "let-me", "let-me-in2", "é"):
                self.assert_refused(403, auth.sign_up, "asha", PASSWORD, QUESTION, ANSWER, wrong)
            self.assertFalse(auth.has_accounts())
            auth.sign_up("asha", PASSWORD, QUESTION, ANSWER, " let-me-in ")
            auth.login("asha", PASSWORD)  # only signing up needs it

    def test_login(self):
        self.sign_up("Asha")
        self.sign_up("ben")
        self.assertEqual(self.name_of(auth.login("asha", PASSWORD)), "Asha")
        self.assertEqual(self.name_of(auth.login("ben", PASSWORD)), "ben")
        wrong_password = self.assert_refused(401, auth.login, "Asha", "wrong")
        wrong_name = self.assert_refused(401, auth.login, "someone", PASSWORD)
        self.assertEqual(wrong_password, wrong_name)  # does not say which one was wrong

    def test_repeated_failures_pause_only_that_account(self):
        self.sign_up("asha")
        self.sign_up("ben")
        for _ in range(auth.MAX_FAILURES):
            self.assert_refused(401, auth.login, "asha", "wrong")
        self.assertIn("Try again in 60 seconds", self.assert_refused(429, auth.login, "asha", PASSWORD))
        self.assertTrue(auth.login("ben", PASSWORD))
        with mock.patch.object(auth.time, "monotonic", return_value=auth.time.monotonic() + 61):
            self.assertTrue(auth.login("asha", PASSWORD))

    def test_a_successful_login_clears_the_failures(self):
        self.sign_up()
        for _ in range(3):
            for _ in range(auth.MAX_FAILURES - 1):
                self.assert_refused(401, auth.login, "asha", "wrong")
            auth.login("asha", PASSWORD)

    def test_logout_and_expiry_end_a_session(self):
        first, second = self.sign_up(), auth.login("asha", PASSWORD)
        auth.logout(first)
        self.assertIsNone(auth.session_user(first))
        self.assertEqual(self.name_of(second), "asha")
        with mock.patch.object(auth.time, "time", return_value=auth.time.time() + auth.SESSION_SECONDS + 1):
            self.assertIsNone(auth.session_user(second))
        self.assertIsNone(auth.session_user(""))

    def test_easy_passwords_are_refused(self):
        for password in ("password", "Password2027!", "P@ssw0rd", "qwerty@123", "12345678", "india123", "Ravi@2027",
                         "aaaaaaaaaaaa", "asha.rao", "Asha.Rao@1998"):
            message = self.assert_refused(400, auth.sign_up, "Asha.Rao", password, QUESTION, ANSWER)
            self.assertIn("too easy to guess", message, password)
        for password in ("correct horse", "mountain-lamp-river", "x7vQ!2mLp9", "asha.rao likes mango", "word83920174"):
            self.assertFalse(auth.is_easy_to_guess(password, "Asha.Rao"), password)

    def test_every_way_to_set_a_password_refuses_easy_ones(self):
        token = self.sign_up("asha")
        for easy in ("Password123", "asha2206"):
            self.assert_refused(400, auth.change_password, token, PASSWORD, easy)
            self.assert_refused(400, auth.reset_forgotten_password, "asha", ANSWER, easy)
            self.assert_refused(400, auth.reset_password_as_host, "asha", easy)
        self.assertTrue(auth.login("asha", PASSWORD))

    def test_the_form_is_checked_while_typing(self):
        self.sign_up("asha")
        for username, password, taken, easy in ((" ASHA ", "", True, True), ("ben", "Password1", False, True),
                                                ("ben", "ben-2027", False, True), ("ben", PASSWORD, False, False)):
            self.assertEqual(auth.check_sign_up(username, password), {"username_taken": taken, "easy_to_guess": easy})

    def test_an_old_easy_password_still_logs_in(self):
        self.sign_up("asha")
        auth._replace_password(1, "password")
        self.assertTrue(auth.login("asha", "password"))

    def test_forgotten_password(self):
        session, other_user = self.sign_up("asha"), self.sign_up("ben")
        self.assertEqual(auth.security_question("ASHA"), QUESTION)
        token = auth.reset_forgotten_password("asha", "  mr   WHISKERS ", NEW_PASSWORD)
        self.assertEqual(self.name_of(token), "asha")
        self.assertIsNone(auth.session_user(session))
        self.assertEqual(self.name_of(other_user), "ben")
        self.assert_refused(401, auth.login, "asha", PASSWORD)
        self.assertTrue(auth.login("asha", NEW_PASSWORD))
        self.assertTrue(auth.login("ben", PASSWORD))

    def test_guessing_the_answer_is_slowed_down(self):
        self.sign_up("asha")
        self.sign_up("ben")
        self.assert_refused(404, auth.security_question, "nobody")
        self.assert_refused(404, auth.reset_forgotten_password, "nobody", ANSWER, NEW_PASSWORD)
        self.assert_refused(400, auth.reset_forgotten_password, "asha", ANSWER, "short")  # is not counted as a guess
        for _ in range(auth.MAX_FAILURES):
            self.assert_refused(400, auth.reset_forgotten_password, "asha", "Rex", NEW_PASSWORD)
        message = self.assert_refused(429, auth.reset_forgotten_password, "asha", ANSWER, NEW_PASSWORD)
        self.assertIn("minutes", message)
        self.assertTrue(auth.login("asha", PASSWORD))
        self.assertTrue(auth.reset_forgotten_password("ben", ANSWER, NEW_PASSWORD))

    def test_resetting_works_while_logins_are_paused(self):
        self.sign_up()
        for _ in range(auth.MAX_FAILURES):
            self.assert_refused(401, auth.login, "asha", "forgotten")
        self.assert_refused(429, auth.login, "asha", "forgotten")
        auth.reset_forgotten_password("asha", ANSWER, NEW_PASSWORD)
        self.assertTrue(auth.login("asha", NEW_PASSWORD))

    def test_change_password_keeps_only_this_session(self):
        this, other, ben = self.sign_up("asha"), auth.login("asha", PASSWORD), self.sign_up("ben")
        self.assert_refused(401, auth.change_password, "made-up", PASSWORD, NEW_PASSWORD)
        self.assert_refused(403, auth.change_password, this, "wrong", NEW_PASSWORD)
        self.assert_refused(400, auth.change_password, this, PASSWORD, "short")
        self.assertTrue(auth.login("asha", PASSWORD))
        auth.change_password(this, PASSWORD, NEW_PASSWORD)
        self.assertEqual([self.name_of(token) for token in (this, other, ben)], ["asha", None, "ben"])
        self.assert_refused(401, auth.login, "asha", PASSWORD)
        self.assertTrue(auth.login("asha", NEW_PASSWORD))
        self.assertTrue(auth.login("ben", PASSWORD))

    def test_guessing_the_current_password_is_slowed_down(self):
        token = self.sign_up()
        for _ in range(auth.MAX_FAILURES):
            self.assert_refused(403, auth.change_password, token, "wrong", NEW_PASSWORD)
        self.assert_refused(429, auth.change_password, token, PASSWORD, NEW_PASSWORD)

    def test_replacing_the_security_question_needs_the_password(self):
        token = self.sign_up("asha")
        self.sign_up("ben")
        self.assert_refused(401, auth.set_security_question, "made-up", "City?", "Pune", PASSWORD)
        for password in ("", "wrong"):
            self.assert_refused(403, auth.set_security_question, token, "City?", "Pune", password)
        auth.set_security_question(token, "City?", "Pune", PASSWORD)
        self.assertEqual((auth.security_question("asha"), auth.security_question("ben")), ("City?", QUESTION))
        self.assert_refused(400, auth.reset_forgotten_password, "asha", ANSWER, NEW_PASSWORD)
        self.assertTrue(auth.reset_forgotten_password("asha", "pune", NEW_PASSWORD))

    def test_the_host_can_reset_a_password(self):
        self.assert_refused(404, auth.reset_password_as_host, "asha", NEW_PASSWORD)
        session, ben = self.sign_up("asha"), self.sign_up("ben")
        auth.reset_password_as_host("asha", NEW_PASSWORD)
        self.assertEqual((self.name_of(session), self.name_of(ben)), (None, "ben"))
        token = auth.login("asha", NEW_PASSWORD)
        self.assertFalse(auth.session_user(token)["has_security_question"])
        self.assert_refused(409, auth.security_question, "asha")
        self.assert_refused(409, auth.reset_forgotten_password, "asha", ANSWER, NEW_PASSWORD)
        auth.set_security_question(token, QUESTION, ANSWER, "")  # the first one needs no password
        self.assertTrue(auth.session_user(token)["has_security_question"])

    def test_the_single_account_of_earlier_versions_becomes_the_admin(self):
        with sqlite3.connect(auth.DATABASE) as conn:
            conn.executescript("DROP TABLE users; DROP TABLE sessions;")
            conn.execute("""CREATE TABLE account (id INTEGER PRIMARY KEY CHECK (id = 1), username TEXT NOT NULL,
                            password_hash TEXT NOT NULL, created_at TIMESTAMP, recovery_hash TEXT)""")
            conn.execute("CREATE TABLE sessions (token_hash TEXT PRIMARY KEY, expires_at REAL NOT NULL)")
            conn.execute("INSERT INTO account VALUES (1, 'asha', ?, '2026-12-31', NULL)", (auth.hash_secret(PASSWORD),))
            conn.execute("INSERT INTO sessions VALUES (?, 9e9)", (auth._token_hash("old"),))
        auth.init_auth_tables()
        auth.init_auth_tables()
        self.assertIsNone(auth.session_user("old"))
        self.assertEqual(auth.session_user(auth.login("asha", PASSWORD)),
                         {"id": 1, "username": "asha", "is_admin": True, "has_security_question": False})
        self.assertFalse(auth.session_user(self.sign_up("ben"))["is_admin"])

    def test_the_database_holds_no_usable_secrets(self):
        token = self.sign_up()
        with sqlite3.connect(auth.DATABASE) as conn:
            dump = "\n".join(conn.iterdump())
        for secret in (PASSWORD, token, ANSWER, ANSWER.lower()):
            self.assertNotIn(secret, dump)


if __name__ == "__main__":
    unittest.main()
