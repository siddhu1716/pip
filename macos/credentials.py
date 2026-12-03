"""Encrypt per-profile credential blobs with an application key in the login Keychain."""
import fcntl
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken
from keyring.backends.macOS import Keyring


def protect(value, decrypt=False):
    from desktop_paths import data_root
    root = data_root()
    root.mkdir(parents=True, exist_ok=True)
    store = Keyring()
    with (root / "keychain.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        key = store.get_password("app.pip.desktop", "profile encryption")
        if key is None:
            if decrypt:
                raise ValueError("Pip’s encryption key is missing from the login Keychain.")
            key = Fernet.generate_key().decode("ascii")
            store.set_password("app.pip.desktop", "profile encryption", key)
    cipher = Fernet(key)
    try:
        return cipher.decrypt(value.encode("ascii")).decode() if decrypt else cipher.encrypt(value.encode()).decode("ascii")
    except InvalidToken as error:
        raise ValueError("This credential could not be opened on this Mac. Reconnect it.") from error
