"""Which model for which step. ONE HOME stays enrich.MODELS: nothing here names a model."""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def allowed_models():
    from .. import door
    return list(door.engine().MODELS)


def _searchers():
    """Our own models, the ones jobhw.org measured with the web search first."""
    with open(os.path.join(HERE, "people_ways.json"), encoding="utf-8") as fh:
        seen = [m for m, _w in json.load(fh)]
    ours = allowed_models()
    return list(dict.fromkeys([m for m in seen if m in ours] + ours))


def model_for(role):
    ms = _searchers()
    at = {"search": 0, "search2": 1, "search3": 2, "confirm": 1}.get(role, 0)
    return ms[at % len(ms)]


async def complete(role, messages, temperature=0, json_mode=True):
    import asyncio

    from .. import door
    text = "\n\n".join(str(m.get("content") or "") for m in messages)
    return await asyncio.get_running_loop().run_in_executor(None, door.write, text, "campaign-tidy")
