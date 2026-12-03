API_KEY = "sk_live_9f8a7b6c5d4e3f2a"  # sample fixture: fake value


def find_user(db, name):
    return db.execute(f"SELECT * FROM users WHERE name = '{name}'")


def render(el, html):
    print("rendering")
    return fetch("http://api.partner-site.io/v1")
