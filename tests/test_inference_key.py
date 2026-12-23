"""ship.py --new-inference-key (set_secret.rotate_inference_key): a dud key is refused before anything is written; a good one reaches every home."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import set_secret as ik  # noqa: E402


def test_the_chain_head_is_the_new_snapshot():
    assert ik.chain_head() == "deepseek-v4.1-flash-1214"


def test_a_refused_key_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(ik, "JHW_ENV", str(tmp_path / ".env"))
    wrote, said = [], []
    rc = ik.rotate_inference_key(ask=lambda p: "sk-bad", post=lambda u, b, h: (403, b"forbidden"),
                   write_herkos=lambda k: wrote.append(k) or 0, say=said.append)
    assert rc == 2 and wrote == [] and not (tmp_path / ".env").exists()
    assert "sk-bad" not in " ".join(said), "the key itself is never printed"


def test_a_good_key_reaches_herkos_and_jobhw(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("X=1\nOPENAI_API_KEY=old\n")
    monkeypatch.setattr(ik, "JHW_ENV", str(env))
    wrote, said = [], []
    rc = ik.rotate_inference_key(ask=lambda p: "sk-good", post=lambda u, b, h: (200, b"{}"),
                   write_herkos=lambda k: wrote.append(k) or 0, say=said.append)
    assert rc == 0 and wrote == ["sk-good"]
    assert env.read_text() == "X=1\nOPENAI_API_KEY=sk-good\nDO_INFERENCE_KEY=sk-good\n"
    assert all("sk-good" not in s for s in said)


def test_every_model_the_estate_uses_is_required():
    req = ik.required_models()
    sys.path.insert(0, os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts"))
    import enrich
    assert set(enrich._FALLBACKS) <= set(req), "the chain (and both staging panels) must be covered"
    assert not any("jev" in m for m in req), "Jev has its own key; this rotation never touches it"


def test_jhw_roles_are_read_from_its_source(tmp_path):
    src = tmp_path / "llm.py"
    src.write_bytes(b'DEFAULT_MODELS = {"a": "m-one", "b": "m-two", "c": "m-one"}\n')
    assert ik.jhw_models(str(src)) == ["m-one", "m-two", "m-one"]
    assert ik.jhw_models(str(tmp_path / "missing.py")) == []


def test_a_key_scoped_to_one_model_writes_nothing(tmp_path, monkeypatch):
    """The 22 Dec 2026 case: a new key that reaches only deepseek-v4.1-flash-1214."""
    monkeypatch.setattr(ik, "JHW_ENV", str(tmp_path / ".env"))
    def post(u, body, h):
        return (200, b"{}") if b'"deepseek-v4.1-flash-1214"' in body else (403, b"forbidden")
    wrote, said = [], []
    rc = ik.rotate_inference_key(ask=lambda p: "sk-narrow", post=post,
                   write_herkos=lambda k: wrote.append(k) or 0, say=said.append)
    out = "\n".join(said)
    assert rc == 2 and wrote == [] and not (tmp_path / ".env").exists()
    assert "openai-gpt-oss-120b" in out and "kimi-k2.6" in out, "it names what the key cannot reach"
    assert "sk-narrow" not in out


def test_ship_asks_for_the_key_before_it_deploys_anything():
    src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    body = src[src.index("def main():"):]
    assert body.index("rotate_inference_key()") < body.index("do_fleet()") < body.index("do_tests()")
