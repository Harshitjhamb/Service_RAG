"""Forgotten password:  docker exec -it service_rag-settings python reset_password.py"""
import getpass
import sys

import auth

if __name__ == "__main__":
    password = getpass.getpass("New password: ")
    if password != getpass.getpass("Repeat it: "):
        sys.exit("The passwords do not match. Nothing was changed.")
    try:
        auth.reset_password(password)
    except auth.AuthError as e:
        sys.exit(e.message)
    print("Password changed. Log in again in the app.")
