"""The live log of long jobs: bar, steps, time left, every line, the whole file, and never a job that "runs" for ever."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, "webapp", "backend"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
S = [("a", "Read", 10), ("b", "Ask", 90)]


@pytest.fixture()
def J(tmp_path, monkeypatch):
    monkeypatch.setenv("CAMPAIGN_DB", str(tmp_path / "c.sqlite"))
    from app import joblog
    return joblog


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


def test_the_bar_moves_with_the_steps_and_the_time_left_is_made_of_measured_times(J):
    c = Clock()
    j = J.start("mr-0001", "a@x.example", "Report", S, now=c)
    j.step("a"); c.t += 5
    v = J.view("mr-0001", now=c.t)
    assert v["state"] == "running" and v["percent"] == 5 and v["left"] == 95 and [s["state"] for s in v["steps"]] == ["now", "open"]
    c.t += 5; j.step("b"); c.t += 45
    v = J.view("mr-0001", now=c.t)
    assert v["percent"] == 55 and v["left"] == 45 and not v["late"] and v["steps"][0] == {"key": "a", "label": "Read", "state": "done", "seconds": 10.0}
    c.t += 400
    v = J.view("mr-0001", now=c.t)
    assert v["late"] and v["percent"] < 100, "a slow step never shows 100 percent"
    j.done("Ready"); v = J.view("mr-0001", now=c.t)
    assert v["state"] == "done" and v["percent"] == 100 and v["left"] == 0 and v["seconds"] == 455
    k = J.start("mr-0002", "a@x.example", "Report", S, now=c); k.step("a")
    assert J.view("mr-0002", now=c.t)["left"] == 455, "the second run knows how long the first one took"


def test_lines_come_once_and_the_file_holds_all_of_them(J):
    j = J.start("mr-0001", "a@x.example", "Report", S)
    j.step("a"); j.say("3 servers found"); j.say("FOUND: x", "bad")
    v = J.view("mr-0001")
    assert [x["text"] for x in v["lines"]] == ["Start: Report", "== Read", "3 servers found", "FOUND: x"] and v["last"] == 4
    assert J.view("mr-0001", after=4)["lines"] == [] and len(J.view("mr-0001", after=3)["lines"]) == 1
    j.fail("No answer")
    t = J.text("mr-0001")
    assert "3 servers found" in t and "BAD   No answer" in t and "state: failed, No answer" in t


def test_what_something_costs_us_never_stands_in_a_log(J):
    j = J.start("mr-0001", "a@x.example", "Report", S)
    j.say("today's money for the campaign is used ($1.20 of $2.00)"); j.wait("cost 0.04 USD today")
    t = J.text("mr-0001")
    assert "1.20" not in t and "2.00" not in t and "0.04" not in t and "money for the campaign is used" in t


def test_a_restart_ends_the_job_and_a_full_log_does_not(J, monkeypatch):
    j = J.start("mr-0001", "a@x.example", "Report", S); j.step("a")
    monkeypatch.setattr(J, "MOST_LINES", 10)
    for n in range(30):
        j.say("line %d" % n)
    v = J.view("mr-0001")
    assert v["state"] == "running" and len(v["lines"]) == 10 and "full" in v["lines"][-1]["text"]
    monkeypatch.setattr(J, "BOOT", "another")
    v = J.view("mr-0001")
    assert v["state"] == "stopped" and "restarted" in v["why"] and not any(s["state"] == "now" for s in v["steps"])


def test_a_broken_disk_costs_the_log_and_not_the_job(J, monkeypatch, capsys):
    j = J.start("mr-0001", "a@x.example", "Report", S)
    monkeypatch.setattr(J, "_home", lambda: (_ for _ in ()).throw(OSError("full")))
    j.step("a"); j.say("x"); j.done("y")
    assert "joblog_fault" in capsys.readouterr().out


def test_only_the_owner_and_his_house_read_it(J):
    from fastapi import FastAPI, Header
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(J.build_router(_who(Header), lambda u: u.split("@")[1]))
    c = TestClient(app)
    J.start("mr-0001", "a@x.example", "Mine", S).say("secret plan"); J.start("ra-0001", "", "House", S, org="x.example")
    get = lambda u, p: c.get("/api/joblog/" + p, headers={"x-user": u})                                       # noqa: E731
    assert get("a@x.example", "mr-0001").status_code == 200 and get("a@x.example", "mr-0001/file").text.count("secret plan") == 1
    assert get("b@x.example", "mr-0001").status_code == 404 and get("b@y.example", "mr-0001/file").status_code == 404
    assert get("b@x.example", "ra-0001").status_code == 200 and get("b@y.example", "ra-0001").status_code == 404
    assert get("a@x.example", "_times").status_code == 404 and get("a@x.example", "..%2Fmr-0001").status_code == 404


def _who(Header):
    def who(x_user: str = Header("")):
        return x_user
    return who


def test_every_page_with_a_long_job_shows_the_log():
    src = lambda *p: open(os.path.join(ROOT, "webapp", *p), encoding="utf-8").read()                          # noqa: E731
    for page in ("Alerts", "Mail", "Inside"):
        assert "<JobLog" in src("frontend", "src", "pages", page + ".jsx"), page
    for m in ("redalerts", "mailrep", "inside"):
        assert "joblog.start(" in src("backend", "app", m + ".py"), m
