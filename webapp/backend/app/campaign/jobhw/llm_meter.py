"""The purse. Every call of the campaign is asked for BEFORE it is made and written down after."""
PEOPLE_ID = "sales-campaign"


class BudgetExceeded(RuntimeError):
    """Today's money for the campaign is spent."""


def set_current_user(user):
    return None


def gate(caller="", model="", user="", estimate_usd=0.0):
    from .. import door
    no = door.no_money(estimate_usd)
    if no:
        raise BudgetExceeded(no)


def record(caller, model, usage, ms=0, status="ok", user="", extra_usd=0.0):
    from .. import door
    u = usage if isinstance(usage, dict) else {}
    door.paid(caller, model, u.get("prompt_tokens") or u.get("input_tokens") or 0,
              u.get("completion_tokens") or u.get("output_tokens") or 0, ms, status, extra_usd)
