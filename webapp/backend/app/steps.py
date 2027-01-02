"""steps.py - a row of steps as a LangGraph graph, for jobs that run by themselves (redalerts.py, assure.py).

Each step gets the state, a plain dict, and may change it. After each step the state can be saved, so a restart goes on where it stopped and pays for
nothing twice. Without LangGraph the same steps run in a loop: the order and the result are the same.
"""


def _engine():
    try:
        from importlib.metadata import version
        return "LangGraph " + version("langgraph")
    except Exception:
        return "plain loop, LangGraph is not installed here"


def run(steps, s, save=lambda s: None, log=None):
    """steps = [(name, fn)], s["did"] = the names that are finished, log = a joblog.Job that shows each step. -> s"""
    s.setdefault("did", [])
    if log:
        log.say("Engine: %s, %d steps in a row. After each step the state is saved, a restart goes on there." % (_engine(), len(steps)))

    def do(name, fn):
        if name not in s["did"]:
            s["step"] = name
            if log:
                log.step(name)
            save(s)
            fn(s)
            s["did"].append(name)
            save(s)
    try:
        from typing import TypedDict

        from langgraph.graph import END, StateGraph
    except ImportError:
        for name, fn in steps:
            do(name, fn)
        return s

    class N(TypedDict, total=False):
        n: int
    g = StateGraph(N)
    for name, fn in steps:
        def node(st, name=name, fn=fn):
            do(name, fn)
            return {"n": int(st.get("n") or 0) + 1}
        g.add_node(name, node)
    g.set_entry_point(steps[0][0])
    for (a, _f), (b, _g) in zip(steps, steps[1:]):
        g.add_edge(a, b)
    g.add_edge(steps[-1][0], END)
    g.compile().invoke({"n": 0}, {"recursion_limit": len(steps) + 5})
    return s
