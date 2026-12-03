"""Conservative remembered launch identity; not a sandbox or malware check."""
import hashlib
import json


def trust_signature(files, prefix, arguments):
    return json.dumps([[(str(path), list(identity)) for path, identity in files],
                       str(prefix), arguments], ensure_ascii=True, separators=(",", ":"))

def environment_trust_signature(signature, environment):
    """Bind remembered trust to effective variables without storing values."""
    digest = hashlib.sha256(
        json.dumps(environment, sort_keys=True, ensure_ascii=True,
                   separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return json.dumps([signature, digest], separators=(",", ":"))
