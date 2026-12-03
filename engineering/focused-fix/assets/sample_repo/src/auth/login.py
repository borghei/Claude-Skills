from .email import normalize_email


def login(email: str, password: str) -> bool:
    user = find_user(normalize_email(email))
    return user is not None and user.check(password)
