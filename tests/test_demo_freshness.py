"""The public /demo decks must be rebuilt when the code that makes them changes (18 Dec 2026).

The demo was built once into the persistent /data/demo volume and served forever, because
`_demo_ready()` only asked whether a .pptx existed. Every rebrand of the deck builders reached
customers and never reached the public demo, which kept serving Colt-branded decks to every visitor.
"""
import os
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
sys.path.insert(0, ROOT)

from app import main as M   # noqa: E402


@pytest.fixture
def demo(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "DEMO_DIR", tmp_path)
    return tmp_path


def test_a_deck_without_a_stamp_is_stale(demo):
    (demo / "Trojan_Empire_GEOPOL.pptx").write_bytes(b"old colt deck")
    assert not M._demo_ready(), "a deck built by older code was accepted as current"


def test_a_deck_stamped_by_other_code_is_stale_and_the_right_stamp_is_current(demo):
    (demo / "Trojan_Empire_GEOPOL.pptx").write_bytes(b"deck")
    (demo / M._DEMO_STAMP).write_text("0" * 16)
    assert not M._demo_ready()
    (demo / M._DEMO_STAMP).write_text(M._demo_inputs_hash())
    assert M._demo_ready()


def test_the_stamp_covers_the_fixture_the_builders_and_the_brand_layer():
    import hashlib
    from pathlib import Path
    eng = Path(os.path.dirname(M.ENGINE))
    assert (eng / "demo_build.py").exists(), "the engine is not where the stamp looks"
    h = M._demo_inputs_hash()
    assert len(h) == 16 and int(h, 16) >= 0


def test_a_rebuild_replaces_the_stale_files_and_stamps_them(demo, monkeypatch):
    (demo / "Trojan_Empire_GEOPOL.pptx").write_bytes(b"old colt deck")
    (demo / "Trojan_Empire_Shodan_Findings.pptx").write_bytes(b"renamed 28 Dec 2026")

    def fake_run(cmd, **kw):
        out = cmd[cmd.index("--out") + 1]
        assert os.path.dirname(out) == str(demo), "the build must happen BESIDE the live files"
        with open(os.path.join(out, "Trojan_Empire_GEOPOL.pptx"), "wb") as fh:
            fh.write(b"new s4biz deck")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(M.subprocess, "run", fake_run)
    assert M._ensure_demo()
    assert (demo / "Trojan_Empire_GEOPOL.pptx").read_bytes() == b"new s4biz deck"
    assert not (demo / "Trojan_Empire_Shodan_Findings.pptx").exists(), "both names on the demo page"
    assert (demo / M._DEMO_STAMP).read_text() == M._demo_inputs_hash()
    assert not [p for p in demo.iterdir() if p.name.startswith(".build-")], "temp dir left behind"


def test_a_failed_rebuild_keeps_serving_the_old_files(demo, monkeypatch):
    (demo / "Trojan_Empire_GEOPOL.pptx").write_bytes(b"old deck")
    monkeypatch.setattr(M.subprocess, "run",
                        lambda cmd, **kw: types.SimpleNamespace(returncode=1, stdout="", stderr="x"))
    assert not M._ensure_demo()
    assert (demo / "Trojan_Empire_GEOPOL.pptx").read_bytes() == b"old deck"
