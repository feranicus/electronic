#!/usr/bin/env python3
"""practices.py - the shoemaker's own shoes: does THIS repository do what the security trade asks of everybody?

    python practices.py [folder]        a table, for any repository of ours. Stdlib only, reads files, changes nothing

Every line names the standard it comes from, and is measured in the files: yes, no, or "not in the files" (then a person or a server must say it).
    OpenSSF Scorecard (Apache 2.0)      SLSA 1.x build and source      S2C2F (OpenSSF)      NIST SSDF SP 800-218      CIS Docker and GitHub Benchmarks
    ISO/IEC 27001:2022 Annex A          the control number, in our own words: the text of the standard is not ours to copy
The tools of the trade do the deep work (zizmor, Scorecard, Trivy, gitleaks, CodeQL). This file says whether they RUN here, and what is missing.
Home: deploy/estate/practices.py in feranicus/electronic. Copies carry a passport line. The server half and the plan: webapp/backend/app/assure.py
"""
import json
import os
import re
import sys

SKIP = re.compile(r"(^|/)(node_modules|dist|\.git|versions|__pycache__|\.venv|venv|preview|archive|jobhuntwow-app)(/|$)")


def read(root):
    """{path: text} of the files that matter."""
    out = {}
    for d, dirs, names in os.walk(root):
        rel = os.path.relpath(d, root).replace(os.sep, "/")
        rel = "" if rel == "." else rel + "/"
        dirs[:] = [x for x in dirs if not SKIP.search(rel + x)]
        for n in names:
            p = rel + n
            if re.search(r"(^|/)(Dockerfile[\w.-]*|docker-compose[\w.-]*\.ya?ml|CODEOWNERS|LICENSE[\w.]*|SECURITY\.md|security\.txt|\.gitignore|\.gitleaks\.toml|devcontainer\.json|requirements[\w.-]*\.txt|package\.json|package-lock\.json|dependabot\.ya?ml|renovate\.json5?|\.npmrc|pip\.conf|pull_request_template\.md)$", p) \
                    or (p.startswith(".github/") and p.endswith((".yml", ".yaml"))) or p.startswith("docs/") and p.endswith(".md"):
                try:
                    with open(os.path.join(d, n), encoding="utf-8", errors="replace") as fh:
                        out[p] = fh.read(2_000_000)
                except OSError:
                    continue
    return out


def _named(files, rx):
    return {p: t for p, t in files.items() if re.search(rx, p)}


def _code(t):
    return "\n".join(ln.split(" #")[0] for ln in t.splitlines() if not ln.strip().startswith("#"))


def measure(files):
    """[{id, title, ok, proof, std, iso, value, effort, fix}]. ok None = the files cannot say it. PURE"""
    out = []

    def say(i, title, ok, proof, std, iso, value, effort, fix):
        out.append({"id": i, "title": title, "ok": ok, "proof": str(proof)[:200], "std": std, "iso": iso.split(), "value": value, "effort": effort, "fix": fix})

    def none_of(bad, good):
        return "; ".join(bad[:4]) + (" and %d more" % (len(bad) - 4) if len(bad) > 4 else "") if bad else good
    wf = {p: _code(t) for p, t in _named(files, r"^\.github/(workflows|actions)/").items()}
    flows = {p: t for p, t in wf.items() if "/workflows/" in p}
    all_wf = "\n".join(wf.values())
    dock = {p: _code(t) for p, t in _named(files, r"(^|/)Dockerfile[\w.-]*$").items()}
    comp = {p: _code(t) for p, t in _named(files, r"(^|/)docker-compose[\w.-]*\.ya?ml$").items()}
    dep = "\n".join(_code(t) for t in _named(files, r"dependabot\.ya?ml$|renovate\.json").values())
    has = lambda rx, t=all_wf: bool(re.search(rx, t))                                                    # noqa: E731
    # ---- the road
    loose = ["%s: %s" % (os.path.basename(p), u) for p, t in wf.items() for u in re.findall(r"uses:\s*([\w./-]+@[\w.-]+)", t) if not re.search(r"@[0-9a-f]{40}$", u)]
    say("actions_pinned", "Foreign build steps are fixed to one commit", not loose if wf else None, none_of(loose, "all fixed"), "Scorecard Pinned-Dependencies, CIS GitHub", "8.28 5.21", 5, 1, "Write the full commit number behind each @.")
    wide = [os.path.basename(p) for p, t in flows.items() if not re.search(r"(?m)^permissions:", t) and len(re.findall(r"(?m)^    runs-on:", t)) > len(re.findall(r"(?m)^    permissions:", t))]
    say("token_small", "The build token can only read unless a job needs more", not wide if flows else None, none_of(wide, "every workflow starts small"), "Scorecard Token-Permissions", "8.2 5.15", 5, 1, "Add 'permissions: contents: read' at the top of the workflow.")
    keep = [os.path.basename(p) for p, t in flows.items() for m in re.finditer(r"uses:\s*actions/checkout@\S+[^\n]*\n((?:\s+.*\n){0,5})", t) if "persist-credentials: false" not in m.group(1).split("- uses:")[0]]
    say("token_not_left", "The token does not stay on the build machine", not keep if flows else None, none_of(sorted(set(keep)), "no checkout leaves it"), "zizmor artipacked", "8.28", 3, 1, "Add 'persist-credentials: false' to each checkout.")
    inj = [os.path.basename(os.path.dirname(p) if p.endswith("action.yml") else p) for p, t in wf.items() for m in re.finditer(r"(?m)^( *)(?:- )?run: *\|?[^\n]*\n((?:\1 +.*\n|\n)*)", t + "\n") if re.search(r"\$\{\{\s*(github\.event|inputs\.)", m.group(0))]
    say("no_injection", "A typed value never becomes part of a script", not inj if wf else None, none_of(sorted(set(inj)), "none found"), "Scorecard Dangerous-Workflow, zizmor", "8.28 8.26", 5, 1, "Hand the value over as an environment variable.")
    for i, title, rx, std, iso, v, e, fix in (
            ("zizmor", "The build road itself is checked by a tool", r"zizmor", "zizmor (MIT), Trail of Bits", "8.28 8.29", 4, 1, "Add the step zizmor to the security workflow."),
            ("scorecard", "The repository is measured against the OpenSSF list", r"scorecard", "OpenSSF Scorecard", "8.25 5.36", 3, 1, "Add the Scorecard step."),
            ("secrets_scan", "Every change is searched for passwords and keys", r"gitleaks|trufflehog|scanners \S*secret", "SSDF PW.8, CIS GitHub", "8.12 8.4", 5, 1, "Run gitleaks before the tests."),
            ("sast", "Own code is searched for flaws", r"codeql|semgrep|opengrep|bandit", "Scorecard SAST, SSDF PW.7", "8.28 8.29", 4, 2, "Add CodeQL, or Opengrep when the repository is private."),
            ("deps_scan", "Foreign parts are checked for known flaws", r"trivy|pip-audit|osv-scanner|npm audit|cvewatch", "Scorecard Vulnerabilities, S2C2F SCA-1", "8.8 5.21", 5, 1, "Add Trivy or OSV-Scanner."),
            ("sbom", "Each image carries its parts list", r"sbom:\s*true|syft|cyclonedx|--format cyclonedx", "SSDF PS.3, Scorecard SBOM", "5.9 8.8", 4, 1, "Set 'sbom: true' in the image build."),
            ("provenance", "Each image is signed with where it was built", r"attest-build-provenance|cosign|slsa-github-generator", "SLSA Build L2", "8.28 5.21", 4, 2, "Add the attestation step."),
            ("signature_checked", "The signature is checked before the image runs", r"attestation verify|cosign verify|slsa-verifier", "SLSA, S2C2F ENF-1", "8.19 5.21", 4, 2, "Verify before the first server takes the image."),
            ("staging", "A test server gets the release before the real one", r"staging|stagegate|twin", "SSDF PO.5", "8.31 8.29", 5, 3, "Give the release a test server."),
            ("person_says_yes", "A person says yes before production", r"environment:\s*(name:\s*)?(production|approve)|required_reviewers|may_release|name:\s*.*(owner|approve|yes)", "SLSA Source, CIS GitHub", "8.32 5.3", 4, 1, "Add an approval step.")):
        say(i, title, has("(?i)" + rx) if flows else None, "step found in a workflow" if has("(?i)" + rx) else "no workflow does it", std, iso, v, e, fix)
    moving = [os.path.basename(p) for p, t in wf.items() if re.search(r"curl[^\n|]*(main|master|latest)[^\n|]*\|\s*(sudo )?(ba)?sh", t)]
    say("no_moving_installer", "No installer from a moving address", not moving if wf else None, none_of(moving, "none"), "Scorecard Pinned-Dependencies", "8.19", 5, 1, "Take a fixed version and compare its checksum.")
    egress = has(r"harden-runner|--network none")
    say("egress", "Build steps cannot talk to everybody", egress if flows else None, "closed network or harden-runner in a workflow" if egress else "every build step may send data anywhere", "SLSA isolated, S2C2F", "8.22 8.23", 3, 2, "Run builds with a list of allowed addresses.")
    # ---- foreign parts
    eco = {"npm": bool(_named(files, r"package-lock\.json$")), "pip": bool(_named(files, r"requirements[\w.-]*\.txt$")), "github-actions": bool(flows), "docker": bool(dock)}
    miss = [k for k, need in eco.items() if need and not re.search(r"ecosystem:\s*[\"']?%s" % k, dep)]
    say("updates", "A tool proposes updates for every kind of foreign part", (not miss) if any(eco.values()) else None, "nobody watches: " + ", ".join(miss) if miss else "all kinds watched", "Scorecard Dependency-Update-Tool", "8.8", 4, 1, "Add the missing kinds to .github/dependabot.yml.")
    say("cooldown", "New versions wait some days before we take them", (bool(re.search(r"cooldown|minimumReleaseAge", dep)) if dep else None), "waiting time is set" if re.search(r"cooldown|minimumReleaseAge", dep) else "a poisoned version can arrive on its first days", "S2C2F ING, cooldowns.dev", "5.21 8.19", 5, 1, "Add 'cooldown: default-days: 7' to each entry.")
    floors = [p for p, t in _named(files, r"requirements[\w.-]*\.txt$").items() for ln in _code(t).splitlines() if re.match(r"\s*[A-Za-z]", ln) and "==" not in ln and " @ " not in ln]
    say("pins", "Python parts have one exact version", not floors if eco["pip"] else None, none_of(sorted(set(floors)), "all exact"), "Scorecard Pinned-Dependencies", "8.19", 4, 1, "Write == for each line.")
    hashes = [p for p, t in _named(files, r"requirements[\w.-]*\.txt$").items() if "--hash=sha256" not in t]
    say("hashes", "Python parts are checked against their fingerprint", not hashes if eco["pip"] else None, none_of(hashes, "all with fingerprint"), "S2C2F AUD, SLSA", "8.19 5.21", 3, 2, "Make the lists with 'uv pip compile --generate-hashes' and install with --require-hashes.")
    shelf = bool(re.search(r"(?i)nexus|index-url|registry\s*=\s*https?://(?!registry\.npmjs)", "\n".join(list(dock.values()) + list(_named(files, r"\.npmrc$|pip\.conf$").values()))))
    say("shelf", "Builds take foreign parts only from our own shelf", shelf if any(eco.values()) else None, "own shelf is set" if shelf else "builds load from PyPI, npm and Docker Hub directly", "S2C2F ING-1", "5.21 8.19", 4, 4, "Nexus Repository as the one source for PyPI, npm and Docker.")
    # ---- images and containers
    root = [p for p, t in dock.items() if not re.search(r"(?m)^USER\s+(?!root|0\b)\S+", t)]
    say("not_root", "Containers do not run as root", not root if dock else None, none_of(root, "every image names another user"), "CIS Docker 4.1", "8.2 8.9", 4, 3, "Add a user to the image and give it the data folder.")
    tags = ["%s: %s" % (p, m) for p, t in dock.items() for m in re.findall(r"(?m)^FROM\s+(?:--\S+\s+)?(\S+)", t) if "@sha256:" not in m and not re.search(r"(?mi)\bAS\s+%s\b" % re.escape(m), t) and m.lower() != "scratch"]
    say("base_fixed", "Base images are fixed by fingerprint", not tags if dock else None, none_of(tags, "all fixed"), "Scorecard Pinned-Dependencies, CIS Docker 4.2", "8.19 8.9", 3, 2, "Write @sha256 behind the tag, Dependabot keeps it fresh.")
    for i, title, rx, std, iso, v, e, fix in (
            ("no_new_rights", "A program in a container cannot gain rights", r"no-new-privileges", "CIS Docker 5.26", "8.2 8.9", 3, 1, "security_opt: [no-new-privileges:true]"),
            ("few_rights", "Containers give up the rights they do not need", r"cap_drop", "CIS Docker 5.4", "8.2 8.9", 3, 2, "cap_drop: [ALL] and add back what is proven necessary."),
            ("memory_wall", "Each container has a memory limit", r"mem_limit|memory:", "CIS Docker 5.11", "8.6", 4, 1, "Set mem_limit.")):
        svc = [(p, n, body) for p, t in comp.items() for n, body in _services(t)]
        bad = ["%s in %s" % (n, p) for p, n, b in svc if not re.search(rx, b)]
        say(i, title, not bad if svc else None, none_of(bad, "every container"), std, iso, v, e, fix)
    # ---- people and papers
    say("owners", "The files that release need a named owner", bool(_named(files, r"CODEOWNERS$")), "CODEOWNERS", "Scorecard Code-Review", "5.3 8.4", 3, 1, "Add .github/CODEOWNERS.")
    say("report_a_flaw", "Strangers know where to report a flaw", bool(_named(files, r"SECURITY\.md$|security\.txt$")), "SECURITY.md or security.txt", "Scorecard Security-Policy, ISO 29147", "5.5 6.8", 3, 1, "Add SECURITY.md and /.well-known/security.txt.")
    say("same_tools", "Everybody works with the same tools", bool(_named(files, r"devcontainer\.json$")), "dev container", "SSDF PO.3", "8.25 8.31", 3, 1, "Add .devcontainer.")
    docs = "\n".join(files[p][:4000] for p in files if p.startswith("docs/"))
    say("learns", "Every break ends in a written cause", bool(re.search(r"(?i)root cause|RCA", docs)), "docs", "SSDF RV.3", "5.27", 4, 1, "Write a root cause report after each break.")
    say("branch_protected", "Nobody writes past the gate", None, "stands in the settings of GitHub, not in the files", "Scorecard Branch-Protection", "8.4 8.32", 5, 1, "Look at Settings, Rules.")
    say("second_factor", "Everybody has a second factor at GitHub, cloud and mail", None, "stands in the settings of the accounts", "CIS GitHub 1.3", "8.5 5.17", 5, 1, "Require it for the organisation.")
    return out


def _services(text):
    """[(name, its lines)] of a compose file, without a YAML library. PURE"""
    out, on, name, buf = [], False, "", []
    for ln in text.splitlines() + ["end:"]:
        if re.match(r"^\S", ln):
            if name:
                out.append((name, "\n".join(buf)))
            on, name, buf = ln.startswith("services:"), "", []
        elif on and re.match(r"^  [\w.-]+:\s*$", ln):
            if name:
                out.append((name, "\n".join(buf)))
            name, buf = ln.strip()[:-1], []
        elif name:
            buf.append(ln)
    return out


def score(rows):
    """Percent, by value. What the files cannot say does not count. PURE"""
    known = [r for r in rows if r["ok"] is not None]
    return round(100.0 * sum(r["value"] for r in known if r["ok"]) / max(1, sum(r["value"] for r in known)))


def main(argv=None):
    a = (argv if argv is not None else sys.argv[1:]) or ["."]
    rows = measure(read(a[0]))
    if "--json" in a:
        print(json.dumps({"score": score(rows), "rows": rows}, indent=1))
        return 0
    for r in sorted(rows, key=lambda r: (r["ok"] is not False, r["ok"] is None, -r["value"] / r["effort"])):
        print("  [%s] %-58s %s" % ({True: "ok", False: "NO", None: "? "}[r["ok"]], r["title"], "" if r["ok"] else r["proof"]))
    print("  %d of 100 points, %d gaps, %d a person must say" % (score(rows), sum(r["ok"] is False for r in rows), sum(r["ok"] is None for r in rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
