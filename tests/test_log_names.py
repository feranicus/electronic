"""What CodeQL will say about "clear-text logging of sensitive information", said here before the push.

31 Dec 2026, pull request 45: the gate was green, CodeQL said no, and the release stopped after four minutes. CodeQL exists only on
GitHub. Its rule is simple: whatever is assigned to a variable with a name like secret, password or api_key is a secret, and it must not
reach print() or a log. The words below are GitHub's own (codeql/shared/concepts, SensitiveDataHeuristics.qll, read that day). Names of
people and certificates are left out there too. This is a smaller reader than CodeQL: one file at a time.

A finding here has two honest answers: the value is a secret -> do not print it; it is not -> give it a name that says what it is.
"""
import ast
import os
import re
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
M = re.compile(r"(?is).*((?<!is)(?<!is_)secret|(?<!un)(?<!un_)(?<!is)(?<!is_)trusted(?!_iter|_?schema)|confidential"
               r"|pass(wd|word|code|.?phrase)(?!.*question)|(auth(entication|ori[sz]ation)?).?key|oauth|api.?(key|tok)|([_-]|\b)mfa([_-]|\b)"
               r"|social.?security|employer.?identification|national.?insurance|resident.?id|passport.?(num|no)|([_-]|\b)ssn([_-"
               r"]|\b)|post.?code|zip.?code|home.?addr|(mob(ile)?|home).?(num|no|tel|phone)|(tel|fax|phone).?(num|no)|telephone"
               r"|emergency.?contact|latitude|longitude|nationality|(credit|debit|bank|visa).?(card|num|no|acc(ou)?nt)|(card|ac"
               r"c(ou)?nt).?(no|num|credit)|routing.?num|salary|billing|beneficiary|credit.?(rating|score)|([_-]|\b)(ccn|cvv|ib"
               r"an)([_-]|\b)|security.?code|birth.?da(te|y)|da(te|y).?(of.?)?birth|gender|([_-]|\b)sex([_-]|\b)|medical|appoin"
               r"tment|prescription|employ(er|ee)|spouse|maiden.?name|mac.?addr"
               r").*")
N = re.compile(r"(?is).*([^\w$.-]|redact|censor|obfuscate|hash|md5|sha|random|(?<!unen)crypt|(?<!un)encode|certain|concert|secretar|wildcard"
               r"|coauthor|account(ant|ab|ing|ed)|(?<!pro)file|path|([_-]|\b)url).*")
#: looked at by hand on 31 Dec 2026: these print WHERE a key was found or its label, never the key; do_billing is our own bill. (file, name)
SEEN = {("cost_report.py", "DO_API_TOKEN"), ("cost_report.py", "do_billing"), ("recover.py", "DO_API_TOKEN"), ("shipflow.py", "SECRET")}


def s(name):
    return bool(name) and bool(M.match(name)) and not N.match(name)


def scan(src):
    tree=ast.parse(src); 
    par={}
    for n in ast.walk(tree):
        for c in ast.iter_child_nodes(n): par[c]=n
    def scope(n):
        while n in par:
            n=par[n]
            if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.Lambda)): return n
        return tree
    bind={}
    for n in ast.walk(tree):
        if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Store): bind.setdefault(scope(n),set()).add(n.id)
        if isinstance(n,ast.arg): bind.setdefault(scope(n),set()).add(n.arg)
    def key(n,at):
        sc=scope(at)
        while sc is not tree and n not in bind.get(sc,()): sc=scope(sc)
        return (sc,n)
    T={}; F={}
    def tainted(e):
        if e is None or isinstance(e,(ast.Compare,)): return None
        if isinstance(e,ast.Name): return T.get(key(e.id,e))
        if isinstance(e,ast.Attribute):
            if s(e.attr): return e.attr
            return tainted(e.value)
        if isinstance(e,ast.Subscript):
            if isinstance(e.slice,ast.Constant) and isinstance(e.slice.value,str) and s(e.slice.value): return e.slice.value
            return tainted(e.value)
        if isinstance(e,ast.Call):
            fn=e.func.id if isinstance(e.func,ast.Name) else e.func.attr if isinstance(e.func,ast.Attribute) else ""
            if fn in ("len","bool","type","isinstance","int","any","all","sum","exists","isfile"): return None
            if fn=="get" and e.args and isinstance(e.args[0],ast.Constant) and isinstance(e.args[0].value,str) and s(e.args[0].value): return e.args[0].value
            if isinstance(e.func,ast.Name) and s(fn): return fn
            if isinstance(e.func,ast.Name) and fn in F: return F[fn]
            pure=fn in ("str","repr","dumps","join","format","list","sorted","dict","set","tuple","fromkeys","reversed","strip","split","replace","encode","decode","lower","upper","items","values","keys","copy","rstrip","lstrip","splitlines","enumerate","zip")
            if pure:
                for a in list(e.args)+[k.value for k in e.keywords]:
                    r=tainted(a)
                    if r: return r
                if isinstance(e.func,ast.Attribute): return tainted(e.func.value)
            return None
        if isinstance(e,ast.IfExp): return tainted(e.body) or tainted(e.orelse)
        if isinstance(e,(ast.ListComp,ast.SetComp,ast.GeneratorExp)): return tainted(e.elt)
        if isinstance(e,(ast.Tuple,ast.List,ast.Set,ast.BinOp,ast.BoolOp,ast.Dict,ast.JoinedStr,ast.FormattedValue,ast.Starred,ast.Await,ast.NamedExpr)):
            for c in ast.iter_child_nodes(e):
                if isinstance(c,ast.expr):
                    r=tainted(c)
                    if r: return r
        return None
    for _ in range(8):
        before=(len(T),len(F))
        for n in ast.walk(tree):
            if isinstance(n,(ast.Assign,ast.AnnAssign,ast.AugAssign,ast.For,ast.comprehension,ast.NamedExpr)):
                tg=n.targets if isinstance(n,ast.Assign) else [n.target]; v=n.iter if isinstance(n,(ast.For,ast.comprehension)) else n.value
                r=tainted(v)
                if isinstance(n,ast.Assign) and len(tg)==1 and isinstance(tg[0],ast.Tuple) and isinstance(v,ast.Tuple) and len(v.elts)==len(tg[0].elts): pairs=list(zip(tg[0].elts,[tainted(x) for x in v.elts]))
                else: pairs=[(t,r) for t in tg]
                for t,r in pairs:
                    for x in ast.walk(t):
                        if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Store):
                            q=r or (x.id if s(x.id) and v is not None and not isinstance(v,(ast.Constant,ast.Lambda)) else None)
                            if q: T.setdefault(key(x.id,x),q)
            elif isinstance(n,ast.arg) and s(n.arg): T.setdefault((scope(n),n.arg),n.arg)
            elif isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr in("append","extend","add","update","insert") and isinstance(n.func.value,ast.Name):
                for a in n.args:
                    r=tainted(a)
                    if r: T.setdefault(key(n.func.value.id,n),r)
            elif isinstance(n,ast.Return):
                r=tainted(n.value); f=scope(n)
                if r and isinstance(f,(ast.FunctionDef,ast.AsyncFunctionDef)): F.setdefault(f.name,r)
        if (len(T),len(F))==before: break
    out=[]
    for n in ast.walk(tree):
        if isinstance(n,ast.Call):
            f=n.func
            if (isinstance(f,ast.Name) and f.id=="print") or (isinstance(f,ast.Attribute) and f.attr in("info","warning","error","debug","exception","critical") and isinstance(f.value,ast.Name) and "log" in f.value.id.lower()):
                for a in n.args:
                    r=tainted(a)
                    if r: out.append((n.lineno,r)); break
    return out


def test_no_new_line_prints_something_with_the_name_of_a_secret():
    r = subprocess.run(["git", "ls-files", "-z", "*.py"], cwd=ROOT, capture_output=True)
    files = [f for f in r.stdout.decode("utf-8").split("\0") if f and not f.startswith("tests/")]
    if r.returncode != 0 or not files:
        pytest.skip("no git repository here, so nobody knows which files are ours")
    assert len(files) > 100, "the list of files is broken"
    bad = []
    for f in files:
        p = os.path.join(ROOT, f)
        if os.path.exists(p):
            with open(p, encoding="utf-8", errors="replace") as fh:
                bad += ["%s:%d prints what is called %s" % (f, line, name) for line, name in scan(fh.read()) if (f, name) not in SEEN]
    assert not bad, "CodeQL will stop the release for this:\n  " + "\n  ".join(bad)


@pytest.mark.parametrize("src, hit", [
    ("import json\nSECRET_SWEEP = ['/.env']\ndef a():\n    rows = []\n    for p in ['/x'] + SECRET_SWEEP:\n        rows.append((p, 1))\n    return rows\ndef main():\n    rows = a()\n    print(json.dumps({'rows': rows}))\n", True),   # pull request 45
    ("FILE_SWEEP = ['/.env']\nfor p in FILE_SWEEP:\n    print(p)\n", False),
    ("import os\nk = os.environ.get('API_KEY')\nprint('key %s' % k)\n", True),
    ("import os\nk = os.environ.get('API_KEY')\nprint('key found' if k else 'no key')\n", False),
    ("def f(password):\n    print(len(password))\n", False),
    ("def f(password):\n    print(f'{password}')\n", True)])
def test_the_reader_reads(src, hit):
    assert bool(scan(src)) is hit


def test_the_audit_never_shows_what_a_page_answered():
    import authz_audit as Z
    for path, body in (("/.env", b"DO_KEY=abcdef-the-value"), ("/api/users", b'{"email": "someone@example.invalid"}'), ("/docs", b"<html>swagger abcdef</html>")):
        verdict, words = Z.classify(path, 200, body, [])
        assert verdict == "SERVED" and "abcdef" not in words and "example" not in words, words
