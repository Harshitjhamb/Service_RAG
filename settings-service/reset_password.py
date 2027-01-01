"""For whoever runs the server, when a user can neither log in nor answer their security question:
docker exec -it service_rag-settings python reset_password.py
"""
import getpass
import sys

import auth

if __name__ == "__main__":
    username = input("Username: ")
    password = getpass.getpass("New password: ")
    if password != getpass.getpass("Repeat it: "):
        sys.exit("The passwords do not match. Nothing was changed.")
    try:
        auth.reset_password_as_host(username, password)
    except auth.AuthError as e:
        sys.exit(e.message)
    print("Password changed. The next login asks for a new security question.")
