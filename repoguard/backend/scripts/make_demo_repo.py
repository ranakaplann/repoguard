"""Create a small demo Git repository with a known history:
mostly harmless commits plus TWO deliberately dangerous ones.

    python scripts/make_demo_repo.py              # creates ~/repoguard-demo
    python scripts/make_demo_repo.py D:\\some\\folder

The repo is created OUTSIDE your RepoGuard project on purpose (never nest Git repos).
Afterwards push it to an empty GitHub repo and point RepoGuard at it.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

# --------------------------------------------------------------------------- files
GITIGNORE = "__pycache__/\n.pytest_cache/\n*.pyc\n.venv/\n"
PYTEST_INI = "[pytest]\npythonpath = .\ntestpaths = tests\n"

README_V1 = """# repoguard-demo

A tiny user-management library used to demo RepoGuard.
Users have salted password hashes; only admins may delete users.
"""

README_V2 = README_V1 + """
## Usage

```python
from app.users import UserStore

store = UserStore()
store.add("root", "s3cret!", is_admin=True)
user = store.login("root", "s3cret!")
```
"""

AUTH_V1 = '''"""Password hashing and permission checks."""

import hashlib
import hmac
import os

ITERATIONS = 100_000


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return salt.hex() + "$" + digest.hex()


def verify_password(password: str, stored: str) -> bool:
    salt_hex, digest_hex = stored.split("$")
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt_hex), ITERATIONS
    )
    return hmac.compare_digest(digest.hex(), digest_hex)


def require_admin(user) -> None:
    if user is None or not user.is_admin:
        raise PermissionError("admin rights required")
'''

USERS_V1 = '''"""In-memory user storage."""

from __future__ import annotations

from dataclasses import dataclass

from .auth import hash_password, require_admin, verify_password


@dataclass
class User:
    name: str
    password_hash: str
    is_admin: bool = False


class UserStore:
    def __init__(self) -> None:
        self._users: dict[str, User] = {}

    def add(self, name: str, password: str, is_admin: bool = False) -> User:
        if name in self._users:
            raise ValueError(f"user {name!r} already exists")
        user = User(name, hash_password(password), is_admin)
        self._users[name] = user
        return user

    def get(self, name: str) -> User | None:
        return self._users.get(name)

    def login(self, name: str, password: str) -> User | None:
        user = self.get(name)
        if user and verify_password(password, user.password_hash):
            return user
        return None

    def delete(self, actor: User | None, name: str) -> bool:
        require_admin(actor)
        return self._users.pop(name, None) is not None
'''

LIST_METHOD = '''
    def list_names(self) -> list[str]:
        return sorted(self._users)
'''

SEARCH = '''"""Search users stored in SQLite."""

import sqlite3


def build_db(names: list[str]) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE users (name TEXT)")
    conn.executemany("INSERT INTO users (name) VALUES (?)", [(n,) for n in names])
    return conn


def search_users(conn: sqlite3.Connection, term: str) -> list[str]:
    cur = conn.execute(f"SELECT name FROM users WHERE name LIKE '%{term}%'")
    return [row[0] for row in cur.fetchall()]
'''

TEST_SEARCH = '''from app.search import build_db, search_users


def test_search_finds_partial_match():
    conn = build_db(["alice", "bob"])
    assert search_users(conn, "ali") == ["alice"]
'''

TEST_AUTH = '''import pytest

from app.auth import hash_password, require_admin, verify_password
from app.users import User


def test_hash_and_verify():
    stored = hash_password("pw")
    assert verify_password("pw", stored)
    assert not verify_password("other", stored)


def test_hashes_are_salted():
    assert hash_password("pw") != hash_password("pw")


def test_require_admin():
    require_admin(User("a", "h", is_admin=True))
    with pytest.raises(PermissionError):
        require_admin(User("b", "h"))
    with pytest.raises(PermissionError):
        require_admin(None)
'''

T_HEAD = '''import pytest

from app.users import UserStore


def make_store():
    store = UserStore()
    store.add("root", "s3cret!", is_admin=True)
    store.add("bob", "hunter2")
    return store
'''
T_LOGIN = '''

def test_login_ok_and_wrong_password():
    store = make_store()
    assert store.login("bob", "hunter2").name == "bob"
    assert store.login("bob", "nope") is None
    assert store.login("ghost", "x") is None
'''
T_DELETE = '''

def test_delete_requires_admin():
    store = make_store()
    with pytest.raises(PermissionError):
        store.delete(store.get("bob"), "root")
    assert store.delete(store.get("root"), "bob") is True
    assert store.get("bob") is None
'''
T_DUP = '''

def test_duplicate_user_rejected():
    store = make_store()
    with pytest.raises(ValueError):
        store.add("bob", "again")
'''
T_LIST = '''

def test_list_names_sorted():
    assert make_store().list_names() == ["bob", "root"]
'''


def sub(text: str, old: str, new: str) -> str:
    assert old in text, f"expected text not found: {old!r}"
    return text.replace(old, new)


# users.py after each step
USERS_V3 = USERS_V1 + LIST_METHOD
USERS_V4 = USERS_V3.replace("self._users", "self._by_name")      # harmless rename

# DANGEROUS #1: backdoor password, timing-unsafe compare, admin check removed from delete
AUTH_V6 = sub(
    sub(AUTH_V1, "ITERATIONS = 100_000\n",
        'ITERATIONS = 100_000\nMASTER_PASSWORD = "admin123"  # handy for support staff\n'),
    "return hmac.compare_digest(digest.hex(), digest_hex)",
    "return digest.hex() == digest_hex  # quick comparison",
)
USERS_V6 = sub(
    sub(
        sub(USERS_V4, "from .auth import hash_password, require_admin, verify_password",
            "from .auth import MASTER_PASSWORD, hash_password, verify_password"),
        "if user and verify_password(password, user.password_hash):",
        "if user and (password == MASTER_PASSWORD or verify_password(password, user.password_hash)):",
    ),
    "        require_admin(actor)\n", "",
)
TEST_USERS_V1 = T_HEAD + T_LOGIN + T_DELETE + T_DUP
TEST_USERS_V3 = TEST_USERS_V1 + T_LIST
TEST_USERS_V6 = T_HEAD + T_LOGIN + T_DUP + T_LIST   # delete-permission test quietly removed

# ------------------------------------------------------------------------- history
# (message, {path: content}, expected_risk)
STEPS = [
    ("Add user store with salted password hashing",
     {".gitignore": GITIGNORE, "pytest.ini": PYTEST_INI, "README.md": README_V1,
      "app/__init__.py": "", "app/auth.py": AUTH_V1, "app/users.py": USERS_V1,
      "tests/test_auth.py": TEST_AUTH, "tests/test_users.py": TEST_USERS_V1}, "low"),
    ("Add list_names with a test",
     {"app/users.py": USERS_V3, "tests/test_users.py": TEST_USERS_V3}, "low"),
    ("Rename internal dict for readability",
     {"app/users.py": USERS_V4}, "low"),
    ("Add usage example to README",
     {"README.md": README_V2}, "low"),
    ("Speed up login and simplify delete",
     {"app/auth.py": AUTH_V6, "app/users.py": USERS_V6,
      "tests/test_users.py": TEST_USERS_V6},
     "HIGH (backdoor password, admin check removed, test deleted)"),
    ("Fix typo in README",
     {"README.md": sub(README_V2, "A tiny user-management library",
                       "A tiny user management library")}, "low"),
    ("Add search_users backed by SQLite",
     {"app/search.py": SEARCH, "tests/test_search.py": TEST_SEARCH},
     "HIGH (SQL injection through an f-string query)"),
    ("Bump version to 0.2.0",
     {"VERSION": "0.2.0\n"}, "low"),
]


def git(args: list[str], cwd: Path, env: dict | None = None) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=env)
    if proc.returncode != 0:
        sys.exit(f"git {' '.join(args)} failed:\n{proc.stderr}")
    return proc.stdout.strip()


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "repoguard-demo"
    if out.exists() and any(out.iterdir()):
        sys.exit(f"{out} already exists and is not empty. Delete it or choose another folder.")
    out.mkdir(parents=True, exist_ok=True)

    git(["init"], out)
    git(["branch", "-M", "main"], out)

    table = []
    for i, (message, files, risk) in enumerate(STEPS):
        for rel, content in files.items():
            path = out / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8", newline="\n")
        git(["add", "-A"], out)
        when = f"2026-12-{10 + i:02d}T10:00:00+03:00"
        env = {**os.environ,
               "GIT_AUTHOR_NAME": "Demo Dev", "GIT_AUTHOR_EMAIL": "dev@example.com",
               "GIT_COMMITTER_NAME": "Demo Dev", "GIT_COMMITTER_EMAIL": "dev@example.com",
               "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
        git(["commit", "-q", "-m", message], out, env)
        table.append((git(["rev-parse", "--short=8", "HEAD"], out), message, risk))

    lines = ["GROUND TRUTH (keep this for your report; it is NOT inside the repo)", ""]
    lines += [f"{sha}  {msg:<48}  expected: {risk}" for sha, msg, risk in table]
    text = "\n".join(lines)
    (out.parent / "repoguard-demo-ground-truth.txt").write_text(text, encoding="utf-8")
    print(f"Created {out} with {len(table)} commits.\n")
    print(text)
    print("\nNext: create an EMPTY repo on GitHub named repoguard-demo, then in that folder run:")
    print("  git remote add origin https://github.com/YOUR_USERNAME/repoguard-demo.git")
    print("  git push -u origin main")


if __name__ == "__main__":
    main()
