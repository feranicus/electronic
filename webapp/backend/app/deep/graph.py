"""graph.py - the order of the steps. LangGraph when it is installed, otherwise the same steps in a loop.

# from jobhuntwow-app/agent/flows/people_graph.py (_run: the state stays in our hands, network retry)
    read -> web (three questions, one at a time) -> prove -> judge -> scan -> deliver

After each step the state is written to disk. A restart of the server goes on where it stopped and
pays for no search twice.
"""
import time

STEPS = ("read", "web", "prove", "judge", "scan", "deliver")


def run(steps, s, save, more, stop=lambda: False, note=print, wait=3.0):
    """steps: {name: fn(s)}. `more(s)` = the web has another question. Returns s."""
    def do(k):
        if stop():
            raise Stopped()
        if k in s["did"] and k != "web":
            return
        s["step"] = k
        save(s)
        steps[k](s)
        if k not in s["did"] and not (k == "web" and more(s)):
            s["did"].append(k)
        save(s)
    try:
        from typing import TypedDict

        from langgraph.graph import END, StateGraph
        from langgraph.types import RetryPolicy
    except ImportError:
        note("LangGraph is not installed here, the same steps run in a loop")
        for k in STEPS:
            again = True
            while again:
                for n in range(3):
                    try:
                        do(k)
                        break
                    except (ConnectionError, TimeoutError):
                        if n == 2:
                            raise
                        time.sleep(wait * (n + 1))
                again = k == "web" and more(s)
        return s

    class S(TypedDict, total=False):
        n: int
    g = StateGraph(S)
    net = RetryPolicy(max_attempts=3, initial_interval=max(wait, 0.01), backoff_factor=2.0, max_interval=30.0,
                      retry_on=(ConnectionError, TimeoutError))
    for k in STEPS:
        def node(st, k=k):
            do(k)
            return {"n": int(st.get("n") or 0) + 1}
        g.add_node(k, node, retry_policy=net)
    g.set_entry_point("read")
    g.add_edge("read", "web")
    g.add_conditional_edges("web", lambda _: "web" if more(s) else "prove", {"web": "web", "prove": "prove"})
    for a, b in zip(STEPS[2:], STEPS[3:]):
        g.add_edge(a, b)
    g.add_edge("deliver", END)
    g.compile().invoke({"n": 0}, {"recursion_limit": 40})
    return s


class Stopped(Exception):
    """A person pressed Stop."""
