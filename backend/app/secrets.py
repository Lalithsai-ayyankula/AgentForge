import os
import re

TOKEN_PATTERN = re.compile(r"(?:github_pat_|gh[pousr]_|sk-)[A-Za-z0-9_-]{20,}")


def redact(value):
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    if not isinstance(value, str):
        return value
    for key, secret in os.environ.items():
        if len(secret) >= 8 and key.endswith(("_API_KEY", "_TOKEN", "_PRIVATE_KEY", "_SECRET", "_PASSWORD")):
            value = value.replace(secret, "[redacted]").replace(secret.replace("\\n", "\n"), "[redacted]")
    return TOKEN_PATTERN.sub("[redacted]", value)
