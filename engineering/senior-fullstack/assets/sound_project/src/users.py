import os


def get_user(db, user_id):
    return db.execute("SELECT * FROM users WHERE id = %s", (user_id,))


def api_key():
    return os.environ["API_KEY"]
