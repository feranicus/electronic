"""products.py - the ONE table that names products: in a scan record, in CISA's list, and in a Shodan search.

Used by shodan_recon (one finding per product), radar.py (which circulating flaw concerns which product) and the Sales
campaign (which companies in a country run it). Every `find` was asked on shodan.io on 30 December 2026 and answered with
hosts; the number behind it is what the whole world had that day. A search that answers nothing is a wrong search, not a
rare product.

    match(record) -> [keys]     what this service shows. A reason to look, never "vulnerable".
"""
import re

GROUPS = ("Firewall and VPN", "Virtualisation", "Mail and office", "Web", "Storage and backup", "Development", "Telephony and print")


# How many servers of the whole world answered to the searches of a product on 30 and 31 December 2026, in thousands. A flaw in PHP concerns
# four million servers, one in Movable Type seven hundred: without this number the small one stood first and PHP was not on the list at all.
REACH = {"openssh": 36840, "mikrotik": 6220, "php": 3858, "synology": 913, "wordpress": 724, "sonicwall": 675, "nextjs": 560, "fortigate": 530, "tomcat": 386, "grafana": 206, "exchange": 179,
         "check_point": 140, "watchguard": 121, "cisco_asa": 117, "gitlab": 57, "drupal": 45, "citrix_netscaler": 43, "palo_alto": 40, "zimbra": 38, "ivanti_connect": 29, "confluence": 23,
         "f5_bigip": 20, "sharepoint": 17, "strapi": 16, "vite": 12, "onlyoffice": 11, "glpi": 11, "react_router": 10, "geoserver": 10}


class Product:
    def __init__(self, key, name, group, seen, kev, find):
        self.key, self.name, self.group, self.find = key, name, GROUPS[group], tuple(find)
        self.reach = REACH.get(key, 0)
        self.seen = re.compile(seen, re.I)
        self.kev = tuple((re.compile(v, re.I), re.compile(p, re.I)) for v, p in kev)

    def concerns(self, vendor, product):
        return any(v.search(str(vendor or "")) and p.search(str(product or "")) for v, p in self.kev)


_P = Product
TABLE = (
    _P("fortigate", "Fortinet FortiGate", 0, r"forti-?gate|forti-?os", [("fortinet", r"fortios|fortigate|fortiproxy|multiple")], ['product:"Fortinet FortiGate"']),                 # 530,391
    _P("fortimanager", "Fortinet FortiManager and FortiAnalyzer", 0, r"forti-?(manager|analyzer)", [("fortinet", r"fortimanager|fortianalyzer")], ['http.title:"FortiManager"', 'http.title:"FortiAnalyzer"']),  # 2,715 + 3,653
    _P("fortiweb", "Fortinet FortiWeb", 0, r"forti-?web", [("fortinet", "fortiweb")], ['http.title:"FortiWeb"']),                                                                      # 579
    _P("fortinet", "Fortinet device", 0, r"fortinet", [], []),
    _P("f5_bigip", "F5 BIG-IP", 0, r"big-?ip", [(r"\bf5\b", r"big-?ip")], ['http.title:"BIG-IP"', 'product:"F5 BIG-IP"']),                                                              # 19,689 + 628
    _P("palo_alto", "Palo Alto Networks PAN-OS", 0, r"global-?protect|pan-os|palo\s*alto", [("palo alto", "pan-os")], ['http.title:"GlobalProtect Portal"', 'product:"Palo Alto"']),       # 40,159 + 324
    _P("check_point", "Check Point gateway", 0, r"check\s*point", [("check ?point", r"gateway|quantum|vpn|multiple")], ['product:"Check Point"']),                                       # 140,194
    _P("citrix_netscaler", "Citrix NetScaler", 0, r"net-?scaler|citrix", [("citrix", r"netscaler|adc|gateway")], ['http.title:"Citrix Gateway"', 'http.title:"NetScaler AAA"', 'http.title:"NetScaler Gateway"']),  # 22,734 + 17,712 + 2,637
    _P("cisco_asa", "Cisco ASA and FTD firewall", 0, r"cisco\s*asa|adaptive security|\+cscoe\+|anyconnect", [("cisco", r"adaptive security|\basa\b|firepower|threat defense")], ['http.html:"/+CSCOE+/logon.html"', 'product:"Cisco ASA"']),  # 93,852 + 23,851
    _P("sonicwall", "SonicWall", 0, r"sonic-?wall|sonicos|\bsma\b", [("sonicwall", r"sonicos|sma|firewall")], ['http.title:"SonicWall"', 'product:"SonicWALL"']),                          # 97,280 + 578,551
    _P("ivanti_connect", "Ivanti Connect Secure", 0, r"connect secure|dana-na|pulse\s*secure", [("ivanti|pulse", r"connect secure|policy secure")], ['http.title:"Ivanti Connect Secure"', 'http.html:"dana-na"']),  # 7,899 + 21,559
    _P("ivanti_mobile", "Ivanti Endpoint Manager Mobile (MobileIron)", 0, r"mobile-?iron|/mifs/", [("ivanti|mobileiron", r"endpoint manager mobile|epmm|mobileiron|sentry")], ['http.html:"/mifs/"']),              # 6,185
    _P("watchguard", "WatchGuard Firebox", 0, r"watch-?guard|firebox|fireware", [("watchguard", r"firebox|fireware|xtm")], ['ssl.cert.issuer.cn:"Fireware web CA"', 'http.title:"WatchGuard"']),                  # 119,289 + 2,504
    _P("sophos", "Sophos Firewall", 0, r"sophos", [("sophos", r"firewall|utm|xg")], []),
    _P("barracuda", "Barracuda", 0, r"barracuda", [("barracuda", ".")], []),
    _P("zyxel", "Zyxel firewall", 0, r"zyxel", [("zyxel", r"firewall|usg|atp|vpn|multiple")], []),
    _P("trellix_hx", "Trellix (FireEye) HX", 0, r"\bfireeye\b|hx-dmz|trellix", [("trellix|fireeye", r"\bhx\b|endpoint")], []),
    _P("esxi", "VMware ESXi", 1, r"vmware esxi|id_eesx_welcome", [("vmware|broadcom", r"esxi|vsphere|multiple")], ['http.title:"ID_EESX_Welcome"', 'product:"VMware ESXi"']),            # 3,808 + 3,968
    _P("vcenter", "VMware vCenter", 1, r"vmware vcenter|id_vc_welcome", [("vmware|broadcom", r"vcenter|cloud foundation")], ['http.title:"ID_VC_Welcome"', 'product:"VMware vCenter Server"']),                    # 1,414 + 480
    _P("exchange", "Microsoft Exchange Server", 2, r"microsoft exchange|outlook web app|x-owa-version|\bowa\b", [("microsoft", "exchange server")], ['product:"Microsoft Exchange smtpd"', 'http.component:"Outlook Web App"']),  # 106,256 + 73,214
    _P("sharepoint", "Microsoft SharePoint", 2, r"sharepoint", [("microsoft", "sharepoint")], ['http.component:"Microsoft SharePoint"']),                                                  # 17,080
    _P("nextjs", "React and Next.js", 3, r"next\.js|x-powered-by: next", [("vercel|meta", r"next\.js|react")], ['http.component:"Next.js"']),                                              # 560,518
    _P("react_router", "React Router and Remix", 3, r"__reactroutercontext|__remixcontext", [(r"remix|react.?router|shopify", r"react.?router|remix")], ['http.html:"__reactRouterContext"', 'http.html:"__remixContext"']),  # 7,903 + 2,479
    _P("wordpress", "WordPress", 3, r"\bwordpress\b", [("wordpress", r"core|wordpress")], ['http.component:"WordPress"']),                                                              # 724,038
    _P("strapi", "Strapi", 3, r"\bstrapi\b", [("strapi", "strapi")], ['http.title:"Strapi"']),                                                                                          # 16,812
    _P("vite", "Vite test server", 3, r"/@vite/client", [("vite", "vite")], ['http.html:"/@vite/client"']),                                                                             # 12,690
    _P("geoserver", "GeoServer", 3, r"\bgeoserver\b", [("osgeo", "geoserver")], ['http.title:"GeoServer"']),                                                                            # 10,012
    _P("litellm", "LiteLLM", 3, r"\blitellm\b", [("berriai", "litellm")], ['http.title:"LiteLLM"']),                                                                                    # 7,744
    _P("onlyoffice", "ONLYOFFICE", 2, r"\bonlyoffice\b", [("onlyoffice", ".")], ['http.title:"ONLYOFFICE"']),                                                                          # 11,891
    _P("zimbra", "Zimbra", 2, r"\bzimbra\b", [("synacor|zimbra", "zimbra")], ['http.title:"Zimbra"', 'product:"Zimbra"']),                                                             # 36,324 + 1,946
    _P("zammad", "Zammad", 2, r"\bzammad\b", [("zammad", "zammad")], ['http.title:"Zammad"']),                                                                                          # 3,796
    _P("openssh", "OpenSSH", 5, r"\bopenssh\b", [("openbsd|openssh", "openssh")], ['product:"OpenSSH"']),                                                                             # 36,840,644
    _P("mikrotik", "MikroTik RouterOS", 0, r"\bmikrotik\b|\brouteros\b", [("mikrotik", "routeros")], ['product:"MikroTik"']),                                                         # 6,220,235
    _P("beyondtrust", "BeyondTrust Remote Support", 0, r"beyondtrust", [("beyondtrust", ".")], ['http.title:"BeyondTrust"']),                                                           # 853
    _P("php", "PHP", 3, r"\bphp/\d|x-powered-by: php", [(r"^php", r"^php$")], ['http.component:"PHP"']),                                                                                  # 3,858,715
    _P("drupal", "Drupal", 3, r"drupal", [("drupal", ".")], ['http.component:"Drupal"']),                                                                                                 # 45,390
    _P("typo3", "TYPO3", 3, r"typo3", [("typo3", ".")], ['http.component:"TYPO3 CMS"']),                                                                                                  # 6,492
    _P("liferay", "Liferay", 3, r"liferay", [("liferay", ".")], ['http.component:"Liferay"']),                                                                                            # 1,252
    _P("movable_type", "Movable Type", 3, r"movable type", [("six apart", "movable type")], ['http.component:"Movable Type"']),                                                           # 682
    _P("tomcat", "Apache Tomcat", 3, r"apache tomcat", [("apache", "tomcat")], ['product:"Apache Tomcat"']),                                                                              # 386,841
    _P("sap_netweaver", "SAP NetWeaver", 3, r"sap netweaver", [("sap", "netweaver")], ['http.title:"SAP NetWeaver"']),                                                                     # 3,798
    _P("grafana", "Grafana", 3, r"\bgrafana\b", [("grafana", "grafana")], ['http.title:"Grafana"']),                                                                                      # 206,207
    _P("glpi", "GLPI", 3, r"\bglpi\b", [("glpi", "glpi|generic")], ['http.title:"GLPI"']),                                                                                                # 11,078
    _P("netapp", "NetApp", 4, r"netapp|ontap", [("netapp", ".")], ['product:"NetApp"', 'http.title:"NetApp"']),                                                                            # 1,316 + 640
    _P("synology", "Synology", 4, r"synology|diskstation", [("synology", ".")], ['http.title:"Synology"']),                                                                               # 913,374
    _P("qnap", "QNAP", 4, r"\bqnap\b|\bqts\b", [("qnap", ".")], ['http.title:"QNAP"']),                                                                                                   # 4,384
    _P("veeam", "Veeam", 4, r"\bveeam\b", [("veeam", ".")], ['http.title:"Veeam"']),                                                                                                      # 8,262
    _P("acronis", "Acronis Backup", 4, r"\bacronis\b", [("acronis", ".")], ['http.title:"Acronis"']),                                                                                     # 172
    _P("moveit", "Progress MOVEit", 4, r"moveit", [("progress", "moveit")], ['http.title:"MOVEit"']),                                                                                     # 801
    _P("confluence", "Atlassian Confluence", 5, r"confluence", [("atlassian", "confluence")], ['http.component:"Atlassian Confluence"', 'http.title:"Confluence"']),                       # 7,863 + 15,905
    _P("gitlab", "GitLab", 5, r"\bgitlab\b", [("gitlab", ".")], ['http.title:"GitLab"']),                                                                                                 # 57,978
    _P("teamcity", "JetBrains TeamCity", 5, r"teamcity", [("jetbrains", "teamcity")], ['http.title:"TeamCity"']),                                                                          # 4,325
    _P("papercut", "PaperCut", 6, r"papercut", [("papercut", ".")], ['http.title:"PaperCut"']),                                                                                           # 8,942
    _P("mitel_micollab", "Mitel MiCollab", 6, r"micollab", [("mitel", r"micollab|mivoice")], []),
)
BY_KEY = {p.key: p for p in TABLE}
# A page that only MENTIONS a product is no such product. These are read from names the device gives itself.
_BODY = {"cisco_asa", "ivanti_connect", "ivanti_mobile", "php", "nextjs", "exchange", "react_router", "vite"}


def words(m, body=False):
    """What a record says about itself: banner product, certificate, title, server, components."""
    cert = (m.get("ssl") or {}).get("cert") or {}
    s, i, h = cert.get("subject") or {}, cert.get("issuer") or {}, m.get("http") or {}
    comp = h.get("components")
    out = [m.get("product"), s.get("CN"), s.get("O"), s.get("OU"), i.get("CN"), i.get("O"), h.get("server"), h.get("title"),
           " ".join(comp) if isinstance(comp, (dict, list)) else ""]
    if body:
        out += [str(m.get("data") or "")[:1500], str(h.get("html") or "")[:4000], str(h.get("location") or "")]
    return " | ".join(str(x) for x in out if x)


def match(m):
    """[keys], the most exact first. "Fortinet device" only when no exact family is named."""
    near, far = words(m), words(m, True)
    got = [p.key for p in TABLE if p.seen.search(far if p.key in _BODY else near)]
    if "nextjs" not in got and re.search(r"\| .*\bReact\b", near) and "Next.js" in far:
        got.append("nextjs")
    if len([k for k in got if k.startswith("forti")]) > 1 and "fortinet" in got:
        got.remove("fortinet")
    return got


def of_news(headline):
    """The product of our table that a headline names, or None. Long names first, so that "VMware vCenter" is not "VMware"."""
    t = " %s " % str(headline).lower()
    return next((p for p in sorted(TABLE, key=lambda p: -len(p.name)) if re.search(r"(?<![a-z0-9])" + re.escape(p.name.lower()) + r"(?![a-z0-9])", t)), None)


def of_flaw(vendor, product):
    """The product of our table that a row of CISA's or ENISA's list speaks of, or None."""
    return next((p for p in TABLE if p.concerns(vendor, product)), None)
