"""Where a person's contact list lies (network.py asks for the folder of `path_for`)."""
import hashlib
import os


def path_for(owner):
    from ...settings import DATA_DIR
    who = hashlib.sha256(str(owner or "").strip().lower().encode()).hexdigest()[:24]
    return os.path.join(os.environ.get("CAMPAIGN_DIR") or os.path.join(str(DATA_DIR), "campaign"),
                        "contacts", who, "x")
