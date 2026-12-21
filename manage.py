"""Server administrator commands.

  python manage.py init-secrets                 create AUTH_PEPPER and AUTH_ENC_KEY in .env (once; do not change them later)
  python manage.py create-admin                 first administrator: prints a one-time link used to set the login, password and 2FA
  python manage.py create-admin --generate NAME --out FILE
                                                administrator with a random password and 2FA; credentials are written to FILE (mode 600)
  python manage.py invite [admin|user]          one-time invitation link valid for 24 hours
  python manage.py reset USERNAME               password and 2FA reset link (all of the user's sessions are ended)
  python manage.py new-login USERNAME NEWNAME --out FILE
                                                forgot the password: new login, random password and new backup codes (the 2FA in the authenticator app stays the same)
  python manage.py users                        list users
  python manage.py block USERNAME | unblock USERNAME
  python manage.py logout-all                   end all sessions of all users
There are no default passwords.
"""
import base64
import json
import os
import secrets
import sys
import time
from pathlib import Path

BASE = Path(__file__).parent
sys.path.insert(0, str(BASE))


def _env_set(values):
    env = BASE / ".env"
    text = env.read_text(encoding="utf-8") if env.exists() else ""
    lines = text.splitlines()
    for key, value in values.items():
        if any(line.startswith(key + "=") for line in lines):
            continue
        lines.append(f"{key}={value}")
    env.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(env, 0o600)


def init_secrets():
    from dotenv import load_dotenv
    load_dotenv(BASE / ".env")
    new = {}
    if len(os.getenv("AUTH_PEPPER", "")) < 32:
        new["AUTH_PEPPER"] = secrets.token_urlsafe(48)
    if len(os.getenv("AUTH_ENC_KEY", "")) < 32:
        new["AUTH_ENC_KEY"] = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")
    _env_set(new)
    print("Secrets in .env: " + (", ".join(new) + " created" if new else "already present"))


def _base_url():
    return os.getenv("AUTH_PUBLIC_URL", "").rstrip("/") or "http://127.0.0.1:5050"


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "init-secrets":
        init_secrets()
        return 0
    import config  # noqa: F401  (loads .env)
    from auth import store
    store.db()
    if cmd == "create-admin":
        if "--generate" in argv:
            name = store.normalize_username(argv[argv.index("--generate") + 1])
            out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else None
            if not name or not out:
                print("Required: --generate LOGIN --out FILE")
                return 2
            if store.get_user(username=name):
                print("This user already exists.")
                return 1
            password = "-".join(secrets.token_urlsafe(5) for _ in range(4))
            secret = store.new_totp_secret()
            codes, hashes = store.new_backup_codes()
            with store.tx() as con:
                uid = con.execute("INSERT INTO users (username, role, created, active) VALUES (?, 'admin', ?, 1)", (name, int(time.time()))).lastrowid
                con.execute("UPDATE users SET pw_hash=?, totp_enc=?, backup=?, pw_changed=? WHERE id=?",
                            (store.hash_password(uid, password), store.encrypt_totp(uid, secret), json.dumps(hashes), int(time.time()), uid))
            store.log_event("admin_created_cli", True, uid, name, "cli")
            uri = store.totp_uri(secret, name)
            old = os.umask(0o077)
            out.write_text(json.dumps({"url": _base_url(), "username": name, "password": password, "totp_secret": secret,
                                       "otpauth": uri, "backup_codes": codes}, ensure_ascii=False, indent=1), encoding="utf-8")
            os.umask(old)
            print(f"Administrator {name} created. Login details: {out} (read it and delete the file).")
            return 0
        token = store.create_token("invite", role="admin", note="first administrator (cli)")
        print("Open the link (valid for 24 hours, single use) and set the login, password and 2FA:\n" + _base_url() + "/invite/" + token)
        return 0
    if cmd == "new-login":
        user = store.get_user(username=store.normalize_username(argv[1] if len(argv) > 1 else ""))
        new = store.normalize_username(argv[2] if len(argv) > 2 else "")
        out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else None
        if not user or not new or not out:
            print("Required: new-login OLD_LOGIN NEW_LOGIN --out FILE")
            return 2
        other = store.get_user(username=new)
        if other and other["id"] != user["id"]:
            print("This login is already taken.")
            return 1
        password = "-".join(secrets.token_urlsafe(5) for _ in range(4))
        codes, hashes = store.new_backup_codes()
        with store.tx() as con:
            con.execute("UPDATE users SET username=?, pw_hash=?, backup=?, pw_changed=?, fails=0, code_fails=0, next_try=0, blocked=0 WHERE id=?",
                        (new, store.hash_password(user["id"], password), json.dumps(hashes), int(time.time()), user["id"]))
        store.delete_user_sessions(user["id"])
        store.log_event("cli_new_login", True, user["id"], new, "cli", detail="from " + user["username"])
        old = os.umask(0o077)
        out.write_text(json.dumps({"url": _base_url(), "username": new, "password": password, "backup_codes": codes}, ensure_ascii=False, indent=1), encoding="utf-8")
        os.umask(old)
        print(f"Done: login {new}, details in {out} (read it and delete the file).")
        return 0
    if cmd == "invite":
        role = argv[1] if len(argv) > 1 else "user"
        if role not in store.ROLES:
            print("Role: admin or user")
            return 2
        print(_base_url() + "/invite/" + store.create_token("invite", role=role, note="cli"))
        return 0
    if cmd in ("reset", "block", "unblock"):
        user = store.get_user(username=store.normalize_username(argv[1] if len(argv) > 1 else ""))
        if not user:
            print("No such user.")
            return 1
        if cmd == "reset":
            store.delete_user_sessions(user["id"])
            with store.tx() as con:
                con.execute("UPDATE users SET fails=0, next_try=0 WHERE id=?", (user["id"],))
            print(_base_url() + "/reset/" + store.create_token("reset", role=user["role"], user_id=user["id"], note="cli"))
        else:
            with store.tx() as con:
                con.execute("UPDATE users SET blocked=? WHERE id=?", (1 if cmd == "block" else 0, user["id"]))
            if cmd == "block":
                store.delete_user_sessions(user["id"])
            print("Done.")
        store.log_event("cli_" + cmd, True, user["id"], user["username"], "cli")
        return 0
    if cmd == "users":
        for u in store.list_users():
            print(f"{u['id']:>3}  {u['username']:<20} {u['role']:<6} {'active' if u['active'] else 'not set up'}{'  BLOCKED' if u['blocked'] else ''}")
        return 0
    if cmd == "logout-all":
        with store._lock:
            store.db().execute("DELETE FROM sessions")
        print("All sessions ended.")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
