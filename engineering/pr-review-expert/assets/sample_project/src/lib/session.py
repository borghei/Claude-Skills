from lib.auth import check

def open_session(token):
    return check(token)
