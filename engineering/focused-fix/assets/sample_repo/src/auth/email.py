def normalize_email(raw: str) -> str:
    """Lower-case the domain and strip whitespace."""
    local, _, domain = raw.strip().partition("@")
    local = local.split("+")[0]
    return f"{local}@{domain.lower()}"
