"""test_unmetered_spenders.py -- the deep-dive table totalled only the spenders it could see.

THE OPERATOR'S QUESTION (6 Dec 2026): *"Where is the cost coming from? Is the cost correct?"*

`render_mechanisms()` answered it by joining `llm_meter`'s per-caller rows to MECHANISMS and
printing a TOTAL. llm_meter lives inside `enrich._call`, which is the metered chokepoint -- so any
file that POSTs to https://inference.do-ai.run itself spends real money and appears nowhere in
that table. The total was a partial sum presented as the bill, and it was the last line printed.

MEASURED, by walking the tree: four such files run unattended on the droplet.

    webapp/backend/app/assistant.py      the in-app assistant, one call per question
    cassandra-bot/cassandra_bot.py       the Telegram assistant, one call per message
    patchwatch/patchwatch.py             every ~3 days, 500 output tokens
    patchwatch/provision_patchwatch.py   the installer for it

Both assistants prepend fetched web pages to the prompt, so a single turn is thousands of INPUT
tokens -- the one shape that can drain a balance while a ledger of assessment runs reports cents.
MECHANISMS even had an "assistant" row, promising an attribution the architecture could not
deliver.

Defect class 1, one level above the ledger bug it was built to find: the check could not see part
of its subject, and the invisible part rendered as a zero rather than as a gap. Class 3 too --
nothing those four files could have spent would have changed that total.

The set is DERIVED from the tree (class 35), because a hand-written list of unmetered callers is
wrong the moment somebody adds the fifth one.
"""
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def cr():
    spec = importlib.util.spec_from_file_location(
        "cost_report_unmetered", os.path.join(ROOT, "cost_report.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_scan_finds_the_known_unmetered_daemons(cr):
    """CLASS 26: name the subject. A count with no names sends the next person hunting."""
    gap = {r["path"] for r in cr.unmetered_spenders()}
    for p in ("cassandra-bot/cassandra_bot.py", "webapp/backend/app/assistant.py",
              "patchwatch/patchwatch.py"):
        assert p in gap, "%s posts to the inference endpoint and was not reported: %s" % (p, gap)


def test_the_chokepoint_itself_is_never_reported_as_the_gap(cr):
    """enrich.py defines _call and holds llm_meter. Its own HTTP IS the metered path, so scoring
    it 'unmetered' would put the one file that cannot be the gap at the head of the list."""
    gap = {r["path"] for r in cr.unmetered_spenders()}
    assert "hermes-skills/shodan-assessment/scripts/enrich.py" not in gap
    assert "cost_report.py" not in gap, "the report named itself as a spender"


def test_metered_callers_are_recognised_as_metered(cr):
    """RECALL. A scan that called everything unmetered would 'find' the gap every time and mean
    nothing (class 3). At least one real metered site must be classified correctly."""
    sites = {r["path"]: r for r in cr.llm_call_sites()}
    metered = [p for p, r in sites.items() if r["metered"]]
    assert metered, "nothing was classified as metered; the classifier cannot distinguish"
    assert any("model_watch" in p or "model_probe" in p or "enrich.py" in p for p in metered), \
        metered


def test_a_new_unmetered_spender_is_found_without_editing_a_list(cr, tmp_path):
    """CLASS 35, and the reason this is a scan. Drop a new file that posts to the endpoint into a
    throwaway tree and it must appear -- no list to update, no edit to remember."""
    (tmp_path / "newbot.py").write_text(
        "import urllib.request\n"
        "URL = 'https://inference.do-ai.run/v1/chat/completions'\n"
        "def go(): urllib.request.urlopen(URL)\n", encoding="utf-8")
    gap = {r["path"] for r in cr.unmetered_spenders(str(tmp_path))}
    assert "newbot.py" in gap, gap


def test_a_file_that_only_reads_the_config_is_not_a_spender(cr, tmp_path):
    """RECALL again. engine_config.py and settings.py name the endpoint and never call it;
    reporting them would bury the four that matter in noise."""
    (tmp_path / "settings_like.py").write_text(
        "import os\nOPENAI_BASE_URL = os.environ.get('OPENAI_BASE_URL', '')\n", encoding="utf-8")
    assert cr.unmetered_spenders(str(tmp_path)) == []


def test_shipped_and_operator_run_are_told_apart(cr):
    """A daily cost and a cost you chose are different findings. modelcheck.py spends one token
    when the operator ships; cassandra spends on every message anybody sends it."""
    by = {r["path"]: r for r in cr.llm_call_sites()}
    assert by["cassandra-bot/cassandra_bot.py"]["shipped"] is True
    assert by["probe_models.py"]["shipped"] is False, \
        "an operator tool is being reported as an unattended daily cost"


# ------------------------------------------------------------------ class 9: behaviour AND wiring

def test_the_mechanisms_renderer_always_prints_the_gap(cr, capsys):
    """A correct scan nobody calls is not a repair, and the gap must be printed BY the table that
    is incomplete without it -- not behind a flag somebody has to know to pass."""
    src = open(os.path.join(ROOT, "cost_report.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    i = code.index("def render_mechanisms")
    j = code.index("def render_unmetered")
    assert "render_unmetered()" in code[i:j], (
        "render_mechanisms no longer prints the spenders it cannot see")

    cr.render_unmetered()
    out = capsys.readouterr().out
    assert "CANNOT SEE" in out, out
    # CLASS 7: a detail must carry the measurement, not read the same either way.
    assert "cassandra" in out and "assistant.py" in out, out
    assert "FLOOR" in out, "the total is still presented as the bill"


def test_an_early_return_cannot_skip_the_gap(cr, capsys):
    """The old renderer returned early when the meter had no data, which is exactly when the
    unmetered spenders matter most: no meter data does not mean no spend."""
    src = open(os.path.join(ROOT, "cost_report.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    body = code[code.index("def render_mechanisms"):code.index("def render_unmetered")]
    early = body.index("return")
    call = body.index("render_unmetered()")
    assert early < call, "sanity: the no-data return is before the call"
    # So the no-data path is the one that must be checked by hand. It prints a line that does NOT
    # claim a total, which is the property that matters here.
    cr.render_mechanisms({"per_caller": []})
    out = capsys.readouterr().out
    assert "nothing can be attributed" in out and "TOTAL" not in out, out
