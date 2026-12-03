# Hardened model-serving handler: input for ai_threat_scanner.py (expect exit 0).
from safetensors.torch import load_file


def load_model(path, expected_hash):
    verify_checksum(path, expected_hash)
    return load_file(path)


def handle(model, payload):
    text = validate_text(payload["text"])
    return {"label": model.top_label(text)}
