import time
import uuid
import bcrypt
import jwt
from dataclasses import dataclass

ALGO = "HS256"
ROLES = ("viewer", "analyst", "admin")


@dataclass(frozen=True)
class User:
    username: str
    role: str


class AuthError(Exception):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


class UserStore:
    def __init__(self, settings):
        self._users: dict[str, tuple[str, bytes]] = {}
        for role, pw in (("viewer", settings.seed_viewer_password),
                         ("analyst", settings.seed_analyst_password),
                         ("admin", settings.seed_admin_password)):
            if pw:  # no password configured -> account disabled
                self._users[role] = (role, bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=settings.bcrypt_rounds)))
        self._dummy = bcrypt.hashpw(b"x", bcrypt.gensalt(rounds=settings.bcrypt_rounds))

    def verify(self, username: str, password: str) -> User | None:
        rec = self._users.get(username)
        ok = bcrypt.checkpw(password.encode()[:72], rec[1] if rec else self._dummy)
        return User(username, rec[0]) if rec and ok else None

    def role_of(self, username: str) -> str | None:
        rec = self._users.get(username)
        return rec[0] if rec else None


def issue_token(settings, user: User) -> str:
    now = int(time.time())
    return jwt.encode({"sub": user.username, "role": user.role, "iat": now,
                       "exp": now + settings.jwt_ttl_minutes * 60, "jti": uuid.uuid4().hex},
                      settings.jwt_secret, algorithm=ALGO)


def decode_token(settings, token: str, users: UserStore) -> User:
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=[ALGO],
                            options={"require": ["exp", "sub", "role"]})
    except jwt.ExpiredSignatureError:
        raise AuthError("expired")
    except jwt.PyJWTError:
        raise AuthError("invalid")
    # role is re-checked against the server-side store; never trust the claim alone
    if users.role_of(claims["sub"]) != claims["role"]:
        raise AuthError("role_mismatch")
    return User(claims["sub"], claims["role"])
