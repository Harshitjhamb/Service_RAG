"""
Recognises passwords that are easy to guess.

common_passwords.txt.gz is the list of the 100,000 most used passwords by the UK's National Cyber Security Centre, in
lower case and without the entries that the check below can never match. It comes from SecLists
(https://github.com/danielmiessler/SecLists, Copyright (c) 2018 Daniel Miessler, MIT License).
"""
import gzip
import os
import re

with gzip.open(os.path.join(os.path.dirname(__file__), "common_passwords.txt.gz"), "rt", encoding="utf-8") as file:
    COMMON = frozenset(file.read().split("\n"))

MIN_DIFFERENT_CHARACTERS = 4
ENOUGH_ADDED = 8  # this many numbers and symbols make a common word a good password


def _word(text: str) -> str:
    """Without the numbers and symbols around it: "password" for "Password2027!" """
    return re.sub(r"^[\W\d_]+|[\W\d_]+$", "", text)


def is_easy_to_guess(password: str, username: str) -> bool:
    password, username = password.lower(), username.lower()
    if len(set(password)) < MIN_DIFFERENT_CHARACTERS:
        return True
    if password in COMMON or password == username:
        return True
    word = _word(password)
    return len(password) - len(word) < ENOUGH_ADDED and (word in COMMON or word == _word(username))
