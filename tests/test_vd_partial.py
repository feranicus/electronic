"""VideoDead's APP half comes off the droplet only where nothing else depends on it.

deploy/stackretire/partial.py decides per candidate from MEASURED facts (compose depends_on, names
in env/command, upstreams in the live Caddyfile, live inbound connections). These tests drive
decide() with inspect records in docker's own shape, and prove the removal can never reach the
proxy, Loki, Grafana, a volume, an image or the compose project.
"""
import ast
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_spec = importlib.util.spec_from_file_location("vd_partial", os.path.join(ROOT, "deploy", "stackretire", "partial.py"))
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)
import stackretire as sr  # noqa: E402


def ct(name, svc, project="videodead", ip="", env=(), deps="", running=True, aliases=()):
    return {"Name": "/" + name,
            "State": {"Running": running, "Status": "running" if running else "exited", "Pid": 0},
            "Config": {"Image": svc, "Env": list(env), "Cmd": [], "Entrypoint": [],
                       "Labels": {"com.docker.compose.service": svc, "com.docker.compose.project": project,
                                  "com.docker.compose.depends_on": deps}},
            "NetworkSettings": {"Networks": {"videodead_appnet": {"IPAddress": ip,
                                                                  "Aliases": [svc, name] + list(aliases)}}},
            "Mounts": []}


CADDY = """
herkos.net, www.herkos.net {
    handle /api/* { reverse_proxy colt-web:8000 }
    handle_path /observe/* { reverse_proxy grafana:3000 }
}
jobhw.org { reverse_proxy jhw-web:8000 }
"""
CANDS = sr.RETIRABLE["videodead-app"]["containers"]


def estate(**over):
    info = {
        "videodead-caddy-1": ct("videodead-caddy-1", "caddy", ip="172.19.0.2", deps="api:service_started:false"
                                if over.get("caddy_deps_api") else ""),
        "videodead-loki-1": ct("videodead-loki-1", "loki", ip="172.19.0.3"),
        "videodead-grafana-1": ct("videodead-grafana-1", "grafana", ip="172.19.0.4"),
        "videodead-prometheus-1": ct("videodead-prometheus-1", "prometheus", ip="172.19.0.5"),
        "videodead-api-1": ct("videodead-api-1", "api", ip="172.19.0.10", deps="redis:service_started:false"),
        "videodead-worker-1": ct("videodead-worker-1", "worker", ip="172.19.0.11",
                                 env=["REDIS_URL=redis://redis:6379/0"], deps="redis:service_started:false"),
        "videodead-browser-1": ct("videodead-browser-1", "browser", ip="172.19.0.12"),
        "videodead-cookie-exporter-1": ct("videodead-cookie-exporter-1", "cookie-exporter", ip="172.19.0.13",
                                          env=["CDP=http://browser:9222"]),
        "videodead-redis-1": ct("videodead-redis-1", "redis", ip="172.19.0.14"),
        "colt-web": ct("colt-web", "web", project="colt-stack", ip="172.19.0.20",
                       env=over.get("colt_env", ["PATH=/usr/local/bin", "MODE=web"])),
        "jhw-web": ct("jhw-web", "web", project="jhw", ip="172.19.0.21"),
    }
    return info


def test_the_whole_app_half_goes_when_nothing_else_needs_it():
    remove, keep = P.decide(estate(), CANDS, CADDY, {})
    assert sorted(remove) == sorted(CANDS), keep


def test_a_compose_dependency_from_a_kept_container_keeps_it():
    remove, keep = P.decide(estate(caddy_deps_api=True), CANDS, CADDY, {})
    assert "videodead-api-1" not in remove and "depends_on" in keep["videodead-api-1"]


def test_an_env_reference_from_another_project_keeps_it_and_its_chain():
    info = estate(colt_env=["CACHE=redis://redis:6379/1"])
    remove, keep = P.decide(info, CANDS, CADDY, {})
    assert "videodead-redis-1" in keep and "colt-web" in keep["videodead-redis-1"]
    # and then api + worker, which depend on redis, may still go (they are the dependents, not it)
    assert "videodead-api-1" in remove


def test_a_kept_candidate_protects_what_it_depends_on():
    """Iterated to a fixed point: if api must stay, redis (which api depends on) must stay too."""
    remove, keep = P.decide(estate(caddy_deps_api=True), CANDS, CADDY, {})
    assert "videodead-redis-1" in keep and "videodead-api-1" in keep["videodead-redis-1"]


def test_a_caddy_upstream_keeps_it_but_a_path_named_api_does_not():
    remove, keep = P.decide(estate(), CANDS, CADDY, {})
    assert "videodead-api-1" in remove, "'/api/*' in the Caddyfile is a PATH, not the api service"
    remove, keep = P.decide(estate(), CANDS, CADDY + "\ngodeyes.ai { reverse_proxy api:8000 }\n", {})
    assert "videodead-api-1" in keep and "Caddyfile" in keep["videodead-api-1"]


def test_a_live_inbound_connection_from_a_kept_container_keeps_it_but_prometheus_does_not():
    remove, keep = P.decide(estate(), CANDS, CADDY, {"videodead-browser-1": {"172.19.0.21"}})
    assert "videodead-browser-1" in keep and "jhw-web" in keep["videodead-browser-1"]
    remove, keep = P.decide(estate(), CANDS, CADDY, {"videodead-api-1": {"172.19.0.5"}})
    assert "videodead-api-1" in remove, "a Prometheus scrape breaks no site"


def test_a_connection_from_outside_any_container_means_in_use():
    remove, keep = P.decide(estate(), CANDS, CADDY, {"videodead-browser-1": {"172.19.0.1"}})
    assert "videodead-browser-1" in keep and "in use" in keep["videodead-browser-1"]


def test_ever_jobs_swagger_path_does_not_keep_videodead_api():
    info = estate()
    info["ever-jobs"] = ct("ever-jobs", "ever-jobs", project="jhw-everjobs", ip="172.19.0.30",
                           env=["SWAGGER_PATH=api", "PORT=3001", "API_KEYS=k"])
    remove, keep = P.decide(info, CANDS, CADDY, {"videodead-redis-1": {"172.19.0.10"}})
    assert sorted(remove) == sorted(CANDS), keep


def test_an_env_hit_names_the_variable_never_the_value():
    d = ct("ever-jobs", "ever-jobs", project="jhw-everjobs", env=["API_KEYS=k1", "UPSTREAM=http://api:8000"])
    assert P.where_named(d, "api") == "UPSTREAM"
    info = estate()
    info["ever-jobs"] = d
    remove, keep = P.decide(info, CANDS, CADDY, {})
    assert "videodead-api-1" in keep and "UPSTREAM" in keep["videodead-api-1"]
    assert "http://api:8000" not in keep["videodead-api-1"]


def test_the_group_talking_to_itself_is_not_use():
    """20 Dec run: redis read 'IN USE' because api and worker - candidates leaving with it - were
    connected. Only a peer OUTSIDE the group is use."""
    src = open(os.path.join(ROOT, "deploy", "stackretire", "partial.py"), encoding="utf-8").read()
    body = src[src.index("def main():"):]
    assert "ip_owner_all.get(ip) not in candidates" in body
    assert 'a["verdict"].startswith(("IN USE", "UNKNOWN"))' in body


def test_sites_are_probed_as_a_browser():
    """20 Dec run: 'herkos.net 404' was the bot gate answering curl's own user agent."""
    import check_bot_gate
    assert sr._ua() == check_bot_gate.BROWSER[1]
    for src in (open(os.path.join(ROOT, "deploy", "stackretire", "partial.py"), encoding="utf-8").read(), sr.REMOTE):
        assert '"-A"' in src
    args = sr.plan_args("videodead-app", False, ["herkos.net"])
    assert args[-1] == check_bot_gate.BROWSER[1]
    assert sr.plan_args("amnezia", False, ["herkos.net"])[-1] == check_bot_gate.BROWSER[1]


def test_idle_verdicts():
    assert P.idle_verdict({"log_lines_24h": 0, "log_lines_168h": 0}, set()).startswith("IDLE")
    assert P.idle_verdict({"log_lines_24h": 0, "log_lines_168h": 12}, set()).startswith("QUIET")
    assert P.idle_verdict({"log_lines_24h": 40, "log_lines_168h": 90}, set()).startswith("ACTIVE")
    assert P.idle_verdict({"log_lines_24h": None}, set()).startswith("UNKNOWN")
    assert P.idle_verdict({"log_lines_24h": 31, "log_lines_168h": 0}, set()).startswith("ACTIVE"), \
        "a day with log lines is never IDLE, whatever the week says"
    assert P.idle_verdict({"log_lines_24h": 0, "log_lines_168h": 0}, {"1.2.3.4"}).startswith("IN USE")


def test_a_busy_container_is_kept_and_keeps_what_it_depends_on():
    remove, keep = P.decide(estate(), CANDS, CADDY, {}, None, {"videodead-worker-1": "ACTIVE? (31 log lines)"})
    assert "videodead-worker-1" in keep and keep["videodead-worker-1"].startswith("not idle")
    assert "videodead-redis-1" in keep, "the worker stays, so the redis it depends on stays"
    assert "videodead-api-1" in remove


def test_the_activity_gate_is_wired_before_the_decision():
    src = open(os.path.join(ROOT, "deploy", "stackretire", "partial.py"), encoding="utf-8").read()
    i = src.index("def main():")
    body = src[i:]
    assert body.index('busy[c] = a["verdict"]') < body.index("remove, keep = decide(")
    assert "peer_notes, busy)" in body


def test_a_connection_check_that_could_not_run_keeps_it():
    remove, keep = P.decide(estate(), CANDS, CADDY, {}, {"videodead-api-1": "ss in netns failed: x"})
    assert "videodead-api-1" in keep


def test_the_estate_carriers_can_never_be_removed_even_if_listed():
    remove, keep = P.decide(estate(), CANDS + ["videodead-caddy-1", "videodead-loki-1", "videodead-grafana-1"],
                            CADDY, {})
    for n in P.KEEP_MUST_RUN:
        assert n not in remove and "never a candidate" in keep[n]


def test_host_mentions_are_host_shaped():
    assert P.mentions("REDIS_URL=redis://redis:6379", "redis")
    assert P.env_mentions("REDIS_HOST=redis", "redis")
    assert P.env_mentions("CACHE_URL=redis", "redis")
    assert not P.env_mentions("SWAGGER_PATH=api", "api"), "20 Dec: a URL path, not a host"
    assert not P.env_mentions("MODE=worker", "worker")
    assert not P.mentions("PATH=/usr/local/bin:/api/v1", "api")
    assert not P.mentions("X_API_KEY=1", "api")
    assert P.upstream("reverse_proxy api:8000", "api") and not P.upstream("handle /api/* {", "api")


def test_only_inbound_connections_count():
    ss = ("0 0 172.19.0.10:8000 172.19.0.2:51000\n"      # caddy -> api:8000   inbound
          "0 0 172.19.0.10:40000 172.19.0.3:3100\n")     # api -> loki         outbound
    assert P.inbound(ss, {"8000"}) == {"172.19.0.2"}


def test_the_removal_touches_containers_only():
    tree = ast.parse(open(os.path.join(ROOT, "deploy", "stackretire", "partial.py"), encoding="utf-8").read())
    cmds = [[c.value for c in n.elts if isinstance(c, ast.Constant)] for n in ast.walk(tree) if isinstance(n, ast.List)]
    docker = [c for c in cmds if c and c[0] == "docker"]
    verbs = {tuple(c[1:3]) for c in docker}
    assert ("rm",) in {v[:1] for v in verbs}
    for c in docker:
        assert c[1] in ("ps", "inspect", "stop", "rm", "stats", "logs"), c
        assert "-v" not in c and "--volumes" not in c and "-f" not in c, c
    flat = {w for c in cmds for w in c if isinstance(w, str)}
    for never in ("rmi", "down", "compose", "volume", "network", "prune", "iptables", "ufw"):
        assert never not in flat, never


def test_videodead_app_is_retirable_but_videodead_is_not():
    assert "videodead-app" in sr.RETIRABLE
    assert sr.run("videodead", apply=True, runner=lambda *a, **k: (_ for _ in ()).throw(AssertionError)) == 2
    assert not set(P.KEEP_MUST_RUN) & set(CANDS)


def test_jev_is_retirable_by_its_container_only():
    """21 Dec 2026: "retire all jev.best". Its vhosts are already off the proxy (estate.RETIRED);
    the container is the part still running."""
    import estate
    assert "jev.best" in estate.RETIRED
    assert sr.RETIRABLE["jev"]["containers"] == ["jev-api"]
    assert sr.plan_args("jev", False, ["herkos.net"])[4] == "jev-api"
    info = {"jev-api": ct("jev-api", "api", project="jev", ip="172.19.0.40"),
            "videodead-caddy-1": ct("videodead-caddy-1", "caddy", ip="172.19.0.2")}
    remove, keep = P.decide(info, ["jev-api"], CADDY, {})
    assert remove == ["jev-api"], keep
