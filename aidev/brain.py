"""brain.py - which model does what, and the purse. All models are ours already, all calls go through enrich._call (one door, one ledger).

The one who writes is never the one who checks: planner and critic come from other makers than the coder. Jev gives a probability, code sets the limit.
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "hermes-skills", "shodan-assessment", "scripts")
ROLES = {"plan": ("openai-gpt-oss-120b", "deepseek-v4.1-flash-1214"),          # long thinking, few calls
         "code": ("deepseek-v4.1-flash-1214", "openai-gpt-oss-120b"),          # many short steps
         "review": ("kimi-k2.6", "mistral-3-14B"),                             # never an author
         "short": ("mistral-3-14B", "deepseek-v4.1-flash-1214")}               # puts a long history into a few lines
MOST_TOKENS = int(os.environ.get("AGENT_TOKENS") or 1_500_000)


class Empty(Exception):
    """The budget of this run is used up, or no model answers."""


class Brain:
    def __init__(self, call=None, judge=None, most=MOST_TOKENS):
        self.used, self.tokens, self.most, self._call, self._judge, self.resting = [], 0, most, call, judge, {}

    def _door(self):
        if self._call is None:
            if SCRIPTS not in sys.path:
                sys.path.insert(0, SCRIPTS)
            import enrich

            def go(prompt, model):
                with enrich.as_caller("dev-agent"):
                    text, u = enrich._call(prompt, model, timeout=170)
                return text, u, enrich.cost_of(model, u.get("prompt_tokens"), u.get("completion_tokens"))
            self._call = go
        return self._call

    def ask(self, role, prompt):
        """-> (answer as a dict, model). Two tries for each model, three faults in a row and a model rests for this run."""
        last = ""
        for model in ROLES[role]:
            for _try in (1, 2):
                if self.resting.get(model, 0) >= 3:
                    break
                if self.tokens >= self.most:
                    raise Empty("the budget of %d tokens is used up" % self.most)
                t0 = time.time()
                try:
                    text, u, usd = self._door()(prompt, model)
                    tin, tout = int(u.get("prompt_tokens") or len(prompt) // 4), int(u.get("completion_tokens") or len(text or "") // 4)
                    self.tokens += tin + tout
                    self.used.append({"model": model, "tin": tin, "tout": tout, "usd": usd, "ms": int((time.time() - t0) * 1000)})
                    d = json.loads(text[text.index("{"):text.rindex("}") + 1])
                    if isinstance(d, dict):
                        self.resting[model] = 0
                        return d, model
                    last = "no object"
                except Empty:
                    raise
                except Exception as e:
                    last = type(e).__name__
                    self.tokens += len(prompt) // 4
                self.resting[model] = self.resting.get(model, 0) + 1
                time.sleep(0 if self._judge else 3)
        raise Empty("no model answered for %s (%s)" % (role, last))

    def likely(self, state, statements):
        """{name: probability}. {} when Jev is off: then the critic alone decides."""
        if self._judge is None:
            if SCRIPTS not in sys.path:
                sys.path.insert(0, SCRIPTS)
            import jev
            return jev.yes(state, statements, "dev-agent") or {}
        return self._judge(state, statements) or {}
