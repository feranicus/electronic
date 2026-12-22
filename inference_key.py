#!/usr/bin/env python3
"""inference_key.py - rotate the DigitalOcean inference key across the estate, once.

    python perseus.py --rollout --new-inference-key      (the operator's one command)

Called by perseus.py before the rollout, so the projects deploy WITH the new key. Never run alone in
normal use; it is runnable for debugging (`python inference_key.py --selftest`).

1. asks for the key once, hidden (getpass): never argv, never echoed, never logged
2. PROVES it before anything is written: a one-token chat call to EVERY model the shared key must
   reach (required_models(): herkos.net's chain + jobhw.org's roles). Any 401/403/404 = refused,
   nothing written: a key scoped to one model would replace a working key and silently cut the
   fallbacks and the four-model panels (s4biz.io refuses promotion below quorum)
3. writes every home:
   herkos.net  set_secret.run("DO_INFERENCE_KEY") - its twins (OPENAI_API_KEY) in every env file that
               holds them, locally and on the droplet, and recreates the consumers
   jobhw.org   jobhuntwow-app/.env (DO_INFERENCE_KEY + OPENAI_API_KEY where present); that ship, the
               first of the rollout, carries it to the droplet

Only the key's sha256 prefix is ever printed (the repo is public).
"""
import getpass
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
URL = "https://inference.do-ai.run/v1/chat/completions"
JHW_ENV = os.path.join(HERE, "jobhuntwow-app", ".env")


def chain_head():
    sys.path.insert(0, os.path.join(HERE, "hermes-skills", "shodan-assessment", "scripts"))
    import enrich
    return enrich._FALLBACKS[0]


JHW_LLM = os.path.join(HERE, "jobhuntwow-app", "backend", "app", "llm.py")


def jhw_models(path=None):
    """jobhw.org's role models, read from DEFAULT_MODELS by AST (that app's deps are not ours).
    Its fallback LADDERS are not required: they exist for when a model is missing."""
    import ast
    path = path or JHW_LLM
    try:
        tree = ast.parse(open(path, "rb").read())
    except OSError:
        return []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "DEFAULT_MODELS" for t in node.targets):
            return [v.value for v in node.value.values if isinstance(v, ast.Constant)]
    return []


def required_models():
    """Every model the SHARED key must reach, in first-seen order, DERIVED (class 35), never typed:
    herkos.net's chain (also the staging panels of herkos.net and s4biz.io) + jobhw.org's roles.
    Jev is NOT here: it has its own key (JEV_API_KEY), which this rotation never touches.
    DigitalOcean cannot widen a key's scope after creation (manage-model-access-keys, 15 Dec 2026),
    so a key that misses one of these must be refused BEFORE it replaces a working one."""
    sys.path.insert(0, os.path.join(HERE, "hermes-skills", "shodan-assessment", "scripts"))
    import enrich
    out = []
    for m in list(enrich._FALLBACKS) + jhw_models():
        if m not in out:
            out.append(m)
    return out


def fp(key):
    return hashlib.sha256(key.encode()).hexdigest()[:12]


def prove(key, model, post=None):
    """-> (ok|None, why). None = could not tell (network): written anyway, said so."""
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": "Reply with: ok"}],
                       "max_tokens": 5}).encode()
    if post is None:
        def post(url, data, headers):
            req = urllib.request.Request(url, data=data, method="POST", headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=40) as r:
                    return r.status, r.read()[:300]
            except urllib.error.HTTPError as e:
                return e.code, e.read()[:300]
    try:
        code, raw = post(URL, body, {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    except Exception as e:
        return None, "could not reach the inference API (%s) - not proved" % type(e).__name__
    if code == 200:
        return True, "%s answered with this key" % model
    if code in (401, 403):
        return False, "%s refused this key (HTTP %d)" % (model, code)
    if code == 404:
        return False, "%s is not a model this key can call (HTTP 404) - check the model id" % model
    return None, "HTTP %s from %s - not proved" % (code, model)


def store(path, names, key):
    """Replace NAME=... for every NAME already in the file (DO_INFERENCE_KEY is added if absent)."""
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except FileNotFoundError:
        lines = []
    seen = set()
    for i, ln in enumerate(lines):
        for n in names:
            if re.match(r"\s*%s\s*=" % re.escape(n), ln):
                lines[i] = "%s=%s" % (n, key)
                seen.add(n)
    if "DO_INFERENCE_KEY" not in seen:
        lines.append("DO_INFERENCE_KEY=%s" % key)
        seen.add("DO_INFERENCE_KEY")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    os.replace(tmp, path)
    return sorted(seen)


def rotate(ask=None, post=None, write_herkos=None, say=print):
    ask = ask or (lambda p: getpass.getpass(p))
    key = (ask("  New DigitalOcean inference key (hidden, Enter to skip): ") or "").strip()
    if not key:
        say("  inference key: skipped, nothing changed")
        return 0
    if any(c.isspace() for c in key):
        say("  [X] that is not a key (it contains whitespace) - nothing written")
        return 2
    models = required_models()
    say("  inference key %s: calling the %d models the estate uses" % (fp(key), len(models)))
    refused = []
    for model in models:
        ok, why = prove(key, model, post=post)
        say("    %-3s %s" % ({True: "OK", False: "NO", None: "?"}[ok], why))
        if ok is False:
            refused.append(model)
    if refused:
        say("  [X] nothing written: this key cannot call %s. The current key stays in place."
            % ", ".join(refused))
        say("      DigitalOcean cannot add models to an existing key. Create a new model access key with")
        say("      'All models', or 'Select models' ticking: %s" % ", ".join(models))
        return 2
    if write_herkos is None:
        import set_secret
        write_herkos = lambda k: set_secret.run("DO_INFERENCE_KEY", k)  # noqa: E731
    rc = write_herkos(key)
    say("  herkos.net: %s" % ("written to every home, consumers recreated" if rc == 0 else "set_secret rc %s" % rc))
    if os.path.isdir(os.path.dirname(JHW_ENV)):
        names = store(JHW_ENV, ("DO_INFERENCE_KEY", "OPENAI_API_KEY"), key)
        say("  jobhw.org: %s in jobhuntwow-app/.env (its ship in this rollout carries it to the droplet)"
            % ", ".join(names))
    return 0 if rc == 0 else 2


def _selftest():
    import tempfile
    fails = []
    d = tempfile.mkdtemp()
    p = os.path.join(d, ".env")
    with open(p, "w") as fh:
        fh.write("A=1\nOPENAI_API_KEY=old\n")
    if store(p, ("DO_INFERENCE_KEY", "OPENAI_API_KEY"), "NEW") != ["DO_INFERENCE_KEY", "OPENAI_API_KEY"] \
            or open(p).read() != "A=1\nOPENAI_API_KEY=NEW\nDO_INFERENCE_KEY=NEW\n":
        fails.append("store")
    if prove("k", "m", post=lambda u, b, h: (403, b"no"))[0] is not False:
        fails.append("403 must refuse")
    if prove("k", "m", post=lambda u, b, h: (200, b"{}"))[0] is not True:
        fails.append("200 must prove")
    print("inference_key selftest: %s" % ("OK" if not fails else "FAILED " + ", ".join(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(_selftest() if "--selftest" in sys.argv else rotate())
