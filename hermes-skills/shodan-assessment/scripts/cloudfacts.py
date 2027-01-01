"""cloudfacts.py - what the public records we hold already say about cloud services, AI servers, consoles, open storage and keys in pages.

    SERVICES OPEN   service(m)     AI servers, consoles of operations, open storage lists, keys in the stored copy of a page. From the record of the
                                   search engine only. A PORT ALONE PROVES NOTHING: the program has to name itself in the answer.
    SIGNED UP FOR   signed(...)    which online services the company has linked to its domain: proof texts in DNS, senders allowed to write in its
                                   name, mail servers, aliases. A proof text says that somebody linked the service once, not that it is used today.
    TENANT          tenant(...)    does the domain belong to a Microsoft organisation, and in which part of the world. Microsoft's public description
                                   document, no name of a person is asked for.
    LOADS FROM      loads(...)     cloud storage and cloud services the company's own pages point to.

A KEY IS NEVER STORED. Only its kind and the page. No key is tried out, no storage is opened.
"""
import json
import re

import clouds


def _text(m):
    h = m.get("http") or {}
    return "\n".join(str(x or "") for x in (m.get("product"), h.get("title"), h.get("server"), str(m.get("data") or "")[:6000], str(h.get("html") or "")[:400000]))


def _title(m):
    return str((m.get("http") or {}).get("title") or "") + "\n" + str(m.get("product") or "")


# (name, where: t = title or product, a = anywhere in the answer, pattern, has it a login of its own?)
AI = [(n, w, re.compile(rx, re.I), login) for n, w, rx, login in (
    ("Ollama", "a", r"Ollama is running", False), ("vLLM", "a", r'"owned_by"\s*:\s*"vllm"', False), ("LiteLLM", "a", r"LiteLLM (API|Proxy)", True), ("Open WebUI", "t", r"^Open WebUI", True),
    ("ComfyUI", "t", r"^ComfyUI", False), ("Gradio", "a", r"window\.gradio_config", False), ("Stable Diffusion", "t", r"^Stable Diffusion", False), ("Jupyter", "t", r"^(Jupyter|JupyterLab|Home Page - Select or create a notebook)", True),
    ("MLflow", "t", r"^MLflow", False), ("Ray", "t", r"^Ray Dashboard", False), ("Langflow", "t", r"^Langflow", True), ("Flowise", "t", r"^Flowise", True), ("Dify", "t", r"^Dify\b", True), ("n8n", "t", r"^n8n(\.io)?\b", True),
    ("Qdrant", "a", r'"title"\s*:\s*"qdrant', False), ("Weaviate", "a", r'"links"\s*:.{0,200}weaviate|^weaviate', False), ("Kubeflow", "t", r"^Kubeflow", True), ("TensorBoard", "t", r"^TensorBoard", False), ("Label Studio", "t", r"^Label Studio", True),
    ("AnythingLLM", "t", r"^AnythingLLM", True), ("LibreChat", "t", r"^LibreChat", True))]
OPS = [(n, w, re.compile(rx, re.I), login) for n, w, rx, login in (
    ("Grafana", "t", r"^Grafana\b", True), ("Kibana", "t", r"^(Kibana|Elastic)$", True), ("Prometheus", "t", r"^Prometheus( Time Series| Server)?\b", False), ("Alertmanager", "t", r"^Alertmanager", False), ("Node Exporter", "t", r"^Node Exporter", False),
    ("Jenkins", "t", r"\bJenkins\b", True), ("GitLab", "t", r"GitLab\b", True), ("Gitea", "a", r"Powered by Gitea", True), ("TeamCity", "t", r"TeamCity", True), ("Argo CD", "t", r"^Argo CD", True), ("Rancher", "t", r"^Rancher", True), ("Portainer", "t", r"^Portainer", True),
    ("Harbor", "t", r"^Harbor$", True), ("Docker Registry", "a", r"Docker-Distribution-Api-Version:", False), ("MinIO", "t", r"^MinIO", True), ("Nexus Repository", "t", r"Nexus Repository", True), ("Artifactory", "t", r"Artifactory", True), ("SonarQube", "t", r"^SonarQube", True),
    ("Airflow", "t", r"Airflow", True), ("RabbitMQ", "t", r"^RabbitMQ Management", True), ("Consul", "t", r"^Consul( by HashiCorp)?$", False), ("Nomad", "t", r"^Nomad$", False), ("Traefik", "t", r"^Traefik\b", False), ("Kubernetes Dashboard", "t", r"^Kubernetes Dashboard", True),
    ("Redis Commander", "t", r"^Redis (Commander|Insight)", False), ("pgAdmin", "t", r"^pgAdmin", True), ("phpMyAdmin", "t", r"phpMyAdmin", True), ("Adminer", "t", r"Adminer", True), ("Spark", "t", r"^Spark (Master|Worker|History)", False),
    ("Hadoop", "t", r"^(All Applications|Namenode information)$", False), ("Flink", "t", r"Apache Flink", False), ("Zabbix", "t", r"Zabbix", True), ("Jaeger", "t", r"^Jaeger UI", False), ("Kafka UI", "t", r"^(UI for Apache Kafka|Kafdrop)", False), ("Terraform", "t", r"Terraform Enterprise", True))]
BUCKET = re.compile(r"<(ListBucketResult|EnumerationResults)\b")
ONLY_LOOK = {"Grafana", "GitLab", "Zabbix", "Node Exporter", "Jaeger", "Alertmanager", "SonarQube", "Prometheus"}        # shows or asks for a login, steers nothing
# An AWS key NUMBER without its second half and a signed link with an end date open little by themselves: HALF. The others open the door alone.
HALF = {"AWS access key number", "Azure storage link with signature"}
KEYS = [(n, re.compile(rx)) for n, rx in (
    ("AWS access key number", r"\b(?:AKIA|ASIA)(?![0-9A-Z]{9}EXAMPLE)[0-9A-Z]{16}\b"), ("Azure storage key", r"AccountKey=[A-Za-z0-9+/]{60,}={0,2}"), ("Azure storage link with signature", r"[?&](?:amp;)?sig=[A-Za-z0-9%+/]{40,}"),
    ("GitHub token", r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"), ("Slack token", r"\bxox[baprs]-[0-9]{8,}-[A-Za-z0-9-]{10,}"), ("OpenAI key", r"\bsk-proj-[A-Za-z0-9_-]{40,}"), ("Anthropic key", r"\bsk-ant-[A-Za-z0-9_-]{40,}"),
    ("private key", r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), ("Google service account", r'"type"\s*:\s*"service_account"[\s\S]{0,400}"private_key"'))]


def service(m):
    """[(severity, kind, words for the evidence line)] of one record. PURE."""
    text, title, out = _text(m), _title(m), []
    for table, kind in ((AI, "ai_exposed"), (OPS, "ops_console")):
        for name, where, rx, login in table:
            if any(rx.search(ln.strip()) for ln in title.split("\n")) if where == "t" else rx.search(text):
                out.append(("MEDIUM" if name in ONLY_LOOK else "HIGH", kind, name + ("" if login else ", has no login of its own")))
                break
    if BUCKET.search(text):
        out.append(("HIGH", "bucket_open", "the list of files answers to everybody"))
    found = [n for n, rx in KEYS if rx.search(text)]
    if found:
        out.append(("CRITICAL" if set(found) - HALF else "MEDIUM", "key_in_page", ", ".join(found) + " in the page"))
    return out


# ---------------------------------------------------------------- what the company has signed up for
GROUPS = ("Mail and office", "AI services", "Identity and access", "Documents and signatures", "Development", "Customers and marketing", "Security", "Other")
TOKENS = [(re.compile(rx, re.I), name, grp) for rx, name, grp in (
    (r"^MS=|^ms-domain-verification", "Microsoft 365", 0), (r"^google-site-verification=", "Google", 0), (r"^zoho-verification=", "Zoho", 0), (r"^(ZOOM_verify_|zoom-domain-verification)", "Zoom", 0), (r"^(webexdomainverification|cisco-ci-domain-verification)", "Cisco Webex", 0),
    (r"^slack-domain-verification=", "Slack", 0), (r"^apple-domain(-verification)?=", "Apple Business", 0), (r"^dropbox-domain-verification=", "Dropbox", 0), (r"^box-domain-verification=", "Box", 0), (r"^(miro-verification=|canva-site-verification=)", "Miro or Canva", 0), (r"^notion[-_]?(domain)?[-_]?verification", "Notion", 0),
    (r"^openai-domain-verification=", "OpenAI ChatGPT", 1), (r"^anthropic-domain-verification", "Anthropic Claude", 1), (r"^(cursor-domain-verification|cursor-verification)", "Cursor", 1), (r"^(perplexity|mistral|huggingface)-?(ai-)?domain-?verification", "AI service", 1),
    (r"^okta-verification", "Okta", 2), (r"^onelogin", "OneLogin", 2), (r"^duo_sso_verification", "Cisco Duo", 2), (r"^(1password-site-verification|lastpass-verification-code|keeper-)", "Password manager", 2), (r"^teamviewer-sso-verification", "TeamViewer", 2), (r"^jamf-site-verification", "Jamf", 2), (r"^citrix-verification-code", "Citrix Cloud", 2),
    (r"^docusign=", "DocuSign", 3), (r"^adobe-(idp-site|sign)-verification", "Adobe", 3), (r"^(dropbox-sign|hellosign)", "Dropbox Sign", 3),
    (r"^atlassian-(domain|sending-domain)-verification", "Atlassian Jira and Confluence", 4), (r"^(docker-verification|dockerhub)", "Docker Hub", 4), (r"^postman(-domain)?-verification", "Postman", 4), (r"^mongodb-site-verification", "MongoDB Atlas", 4), (r"^heroku-domain-verification", "Heroku", 4), (r"^(sentry|datadog|newrelic)", "Monitoring service", 4),
    (r"^facebook-domain-verification=", "Meta Facebook", 5), (r"^(hubspot|hs)-", "HubSpot", 5), (r"^pardot", "Salesforce Pardot", 5), (r"^stripe-verification=", "Stripe", 5), (r"^(tiktok|pinterest|linkedin)-", "Social media", 5), (r"^shopify-verification", "Shopify", 5), (r"^(mailchimp|klaviyo|brevo)-", "Newsletter service", 5),
    (r"^(knowbe4-site-verification|hoxhunt)", "Phishing training", 6), (r"^(sophos-domain-verification|trendmicro|mimecast|proofpoint)", "Security provider", 6), (r"^have-i-been-pwned-verification", "Have I Been Pwned", 6), (r"^onetrust-domain-verification", "OneTrust", 6), (r"^(drift|workplace|status-page)-domain-verification", "Other service", 7), (r"^(globalsign|_globalsign|digicert)", "Certificate provider", 6))]
SENDERS = [(s, n, g) for s, n, g in (
    ("spf.protection.outlook.com", "Microsoft 365", 0), ("_spf.google.com", "Google Workspace", 0), ("zoho", "Zoho", 0), ("amazonses.com", "Amazon SES", 4), ("sendgrid.net", "Twilio SendGrid", 5), ("mailgun.org", "Mailgun", 5), ("mcsv.net", "Mailchimp", 5), ("mandrillapp.com", "Mailchimp Transactional", 5),
    ("salesforce.com", "Salesforce", 5), ("zendesk.com", "Zendesk", 5), ("freshdesk.com", "Freshdesk", 5), ("freshemail.io", "Freshworks", 5), ("hubspotemail.net", "HubSpot", 5), ("mktomail.com", "Adobe Marketo", 5), ("brevo.com", "Brevo", 5), ("sendinblue.com", "Brevo", 5), ("mtasv.net", "Postmark", 5), ("sparkpostmail.com", "SparkPost", 5),
    ("atlassian.net", "Atlassian Jira and Confluence", 4), ("pphosted.com", "Proofpoint", 6), ("mimecast", "Mimecast", 6), ("hornetsecurity.com", "Hornetsecurity", 6), ("barracudanetworks.com", "Barracuda", 6), ("messagelabs.com", "Broadcom Email Security", 6), ("servicenowservices.com", "ServiceNow", 7), ("workday.com", "Workday", 7), ("successfactors", "SAP SuccessFactors", 7))]
ALIASES = (("enterpriseregistration", "windows.net", "Microsoft Entra ID", 2), ("enterpriseenrollment", "manage.microsoft.com", "Microsoft Intune", 2), ("lyncdiscover", "lync.com", "Microsoft Teams", 0), ("sip", "lync.com", "Microsoft Teams", 0), ("autodiscover", "outlook.com", "Microsoft 365", 0))


def signed(domain, txt, mx=(), aliases=None):
    """{"rows": [{group, name, how}], "tenant_name"}.  txt: the TXT records of the domain, None = nobody could say. aliases(name) -> [..] or None"""
    rows, org = {}, ""

    def put(name, grp, how):
        rows.setdefault((GROUPS[grp], name), set()).add(how)
    for t in txt or []:
        for rx, name, grp in TOKENS:
            if rx.search(t.strip()):
                put(name, grp, "proof text")
                break
        if t.lower().startswith("v=spf1"):
            inc = re.findall(r"(?i)\b(?:include|redirect)[:=]([^\s]+)", t)
            for s, name, grp in SENDERS:
                if any(s in i.lower() for i in inc):
                    put(name, grp, "may send mail in your name")
    for h in mx or []:
        for s, name, grp in SENDERS + [("mail.protection.outlook.com", "Microsoft 365", 0), ("aspmx.l.google.com", "Google Workspace", 0), ("google.com", "Google Workspace", 0)]:
            if s in str(h).lower():
                put(name, grp, "receives your mail")
                break
    if aliases:
        for label, end, name, grp in ALIASES:
            if any(c == end or c.endswith("." + end) for c in aliases("%s.%s" % (label, domain)) or []):
                put(name, grp, "alias in DNS")
        for c in aliases("selector1._domainkey.%s" % domain) or []:
            k = re.search(r"\._domainkey\.([a-z0-9-]+)\.onmicrosoft\.com$", c) or re.search(r"\._domainkey\.([a-z0-9-]+)\.[a-z]-v\d\.dkim\.mail\.microsoft$", c)
            if k:
                org = k.group(1)
                put("Microsoft 365", 0, "signs your mail")
    return {"rows": [{"group": g, "name": n, "how": sorted(h)} for (g, n), h in sorted(rows.items(), key=lambda x: (GROUPS.index(x[0][0]), x[0][1]))], "tenant_name": org}


def tenant(domain, get=None):
    """{"id", "region"} of the Microsoft organisation that holds this domain, {} = none, None = nobody could say."""
    if get is None:
        import requests

        def get(u):
            r = requests.get(u, timeout=10, headers={"User-Agent": "Herkos-Assessment/1.0 (+https://herkos.net)"})
            return r.status_code, r.text
    try:
        code, body = get("https://login.microsoftonline.com/%s/v2.0/.well-known/openid-configuration" % domain)
        d = json.loads(body)
        k = re.search(r"/([0-9a-f-]{36})/", str(d.get("issuer") or ""))
        return {"id": k.group(1), "region": str(d.get("tenant_region_scope") or "")} if code == 200 and k else {} if code == 400 else None
    except Exception:
        return None


_HOST = re.compile(r"(?i)https?:(?:\\?/){2}([a-z0-9][a-z0-9.-]{3,200}\.[a-z]{2,})(?:\\?/([a-z0-9][a-z0-9._-]{2,62})\b)?")


def loads(hosts):
    """Cloud names in the stored copies of the company's own pages -> [{name, provider, service, on}]. Names only, nothing is opened."""
    out = {}
    for ip, recs in (hosts or {}).items():
        for m in recs or []:
            for h, path in _HOST.findall(str((m.get("http") or {}).get("html") or "")[:400000]):
                h = h.lower()
                who, _r, svc, _f, _a = clouds.alias([h, "x." + h])
                if not who or svc not in ("File storage", "Programming interface", "Container", "Web app", "Database"):
                    continue
                name = h + "/" + path if path and re.match(r"^(s3[.-][a-z0-9.-]*amazonaws\.com|storage\.googleapis\.com)$", h) else h
                out.setdefault(name, {"name": name, "provider": clouds.WHO[who][0], "service": svc, "on": []})["on"].append(str(ip))
    for r in out.values():
        r["on"] = sorted(set(r["on"]))
    return sorted(out.values(), key=lambda r: (r["service"] != "File storage", r["name"]))[:60]


def of_run(domain, hosts, mx=()):
    """What goes beside the clouds into findings.json. Each part may fail alone."""
    import email_auth
    import names
    out = {"services": [], "tenant": {}, "loads": []}
    try:
        txt = email_auth._txt(domain)
        s = signed(domain, txt, mx, names.aliases)
        out.update(services=s["rows"], asked=txt is not None, tenant=dict(tenant(domain) or {}, name=s["tenant_name"]))
    except Exception as e:
        out["why"] = type(e).__name__
    out["loads"] = loads(hosts)
    return out
