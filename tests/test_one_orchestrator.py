"""ONE ORCHESTRATOR. The operator runs `python ship.py` and nothing else (CLAUDE.md principle 7).

23 Dec 2026: in two days he was sent to perseus.py and critfix.py, and inference_key.py appeared as a
new root script. The rule was written down the whole time, so now the build holds it."""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# FROZEN. Do not add a name to make this pass: put the code in the module that owns the subject and
# reach it from a ship.py phase or flag. Removing names is welcome.
ROOT_SCRIPTS = set("""
    add_language agent_forensics analyse_attacks authz_audit caddyguard check_bot_gate check_enrich
    ci_gate_report ci_key cloudflare_setup colt_auth compare_models cost_report critfix crm
    cvewatch dbbackup decommission deploy deploy_jobhuntwow_caddy deploy_jobhuntwow_obs
    deploy_web_direct diagnose_engine docs_split domainmove enable_gmail_api estate finalize_public
    fix_smtp fleet forensics ghcr golive govern import_dashboard incident_report linkedin_verifier
    linkedin_verifier_old linkedin_verifier_old2 linkedin_verifier_old3 linkedin_verifier_old4
    logship mailsweep modelcheck momtasks pctask perseus preview probe_models publish_landing
    recover release_notes roles secaudit set_secret setup_github_cicd ship shipflow
    shiplog stackretire stagegate tasks teamlock ui_preview_stamp user_store
""".split())


def test_no_new_root_script():
    r = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.py"],
                       cwd=ROOT, capture_output=True)
    if r.returncode != 0:
        pytest.skip("not a git checkout")
    here = {p[:-3] for p in r.stdout.decode("utf-8").split("\0") if p.endswith(".py") and "/" not in p}
    assert "ship" in here, "the listing did not see the root"
    new = sorted(n for n in here - ROOT_SCRIPTS if os.path.exists(os.path.join(ROOT, n + ".py")))
    assert not new, "new root script(s) %s: fold them into an existing module behind ship.py" % new


def _ship(monkeypatch, argv, db_rc=0):
    import ship
    seen = []
    monkeypatch.setattr(ship, "GATES_OFFLINE", False)
    monkeypatch.setattr(ship, "DRY", False)
    monkeypatch.setattr(ship, "do_storage", lambda deliver=False: seen.append("storage") or 0)
    monkeypatch.setattr(ship, "do_databases", lambda: seen.append("databases") or db_rc)
    monkeypatch.setattr(ship, "do_fleet", lambda: seen.append("fleet") or 0)
    monkeypatch.setattr(ship, "do_road", lambda message: seen.append("road") or 0)

    def tests():
        seen.append("tests")
        raise SystemExit(9)          # far enough: nothing past the gate may run here
    monkeypatch.setattr(ship, "do_tests", tests)
    monkeypatch.setattr(sys, "argv", ["ship.py"] + argv)
    with pytest.raises(SystemExit) as e:
        ship.main()
    return seen, e.value.code


def test_a_plain_ship_looks_at_the_databases_first_and_carries_on(monkeypatch):
    assert _ship(monkeypatch, ["--no-preview", "--direct"], db_rc=3) == (["storage", "databases", "tests"], 9)


def test_a_plain_ship_takes_the_road_and_touches_no_server_from_the_pc(monkeypatch):
    """24 Dec 2026: one road for three developers. No ssh, no second test run, no second deploy from the PC."""
    assert _ship(monkeypatch, ["--no-preview"]) == (["road"], 0)
    assert _ship(monkeypatch, ["--no-preview", "--pr"]) == (["road"], 0), "the old flag means the same"


def test_a_flag_the_road_cannot_honour_is_refused_not_ignored(monkeypatch):
    seen, why = _ship(monkeypatch, ["--no-preview", "--retire-stack", "jev"])
    assert seen == [] and "--retire-stack" in why and "--direct" in why


def test_the_outage_flag_stops_after_the_databases(monkeypatch):
    assert _ship(monkeypatch, ["--databases"], db_rc=3) == (["storage", "databases"], 3)


def test_the_fleet_flag_repairs_first_and_ships_nothing_itself(monkeypatch):
    assert _ship(monkeypatch, ["--fleet"]) == (["storage", "databases", "fleet"], 0)


def test_the_gate_never_touches_the_droplet(monkeypatch):
    assert _ship(monkeypatch, ["--test", "--no-preview"]) == (["tests"], 9)


def test_a_refused_key_ships_nothing(monkeypatch):
    import set_secret
    monkeypatch.setattr(set_secret, "rotate_inference_key", lambda: 2)
    assert _ship(monkeypatch, ["--new-inference-key", "--fleet"]) == (["storage", "databases"], 2)


def test_a_full_production_disk_stops_the_ship_before_anything_is_built(monkeypatch):
    assert _ship(monkeypatch, ["--no-preview", "--direct"], db_rc=4) == (["storage", "databases"], 2)
    assert _ship(monkeypatch, ["--fleet"], db_rc=4) == (["storage", "databases"], 2)


def test_the_last_line_cannot_say_everything_is_live_over_a_recorded_failure():
    """22 Dec 2026: CRM FAILED and TASKS FAILED were printed, then "everything is live", exit 0."""
    import ast
    tree = ast.parse(open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read())
    body = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "aftercare").body
    text = [ast.unparse(n) for n in body]
    verdict = max(i for i, t in enumerate(text) if t == "ok = ok and (not VERIFY_FAILURES)")
    last_record = max(i for i, t in enumerate(text) if "VERIFY_FAILURES.append" in t)
    banner = next(i for i, t in enumerate(text) if "everything is live" in t)
    assert last_record < verdict < banner


def test_the_storage_flag_cleans_reports_and_stops(monkeypatch):
    assert _ship(monkeypatch, ["--storage"]) == (["storage"], 0)
