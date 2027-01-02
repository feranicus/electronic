"""mail_lists.py - what we know about the lists that mail servers ask, written by people. No code decides here.

Read at the lists themselves on 1 Jan 2027: Spamhaus (fair use, return codes, CSS, PBL, DBL), SpamCop, PSBL, UCEPROTECT, DroneBL, blocklist.de, SURBL, URIBL, Gmail's rules
for senders, t-online.de, GMX, Yahoo, Microsoft's delist portal. Not opened by their own page: Barracuda and Mailspike (second-hand), GBUdb and s5h.
SORBS closed in June 2024 and is not asked. Terms: Spamhaus and URIBL are free for small, non-commercial use, SURBL is free but not inside a service that costs money.
Before the first paying customer these three need a contract; the switch is MAIL_LISTS_OFF="spamhaus,dbl,surbl,uribl", and a list that is off is named as not asked.

A list counts only when it passes its own test first (RFC 5782): it must know the test address and must not know the clean one. So a closed list, a refusal and
a list that says yes to everything are never read as a finding.
"""
IP, NAME = "ip", "domain"
# code -> (kind of cause, what it means). Codes are the last part of the answer 127.0.x.y.
LISTS = {
    "spamhaus": {"name": "Spamhaus ZEN", "zone": "zen.spamhaus.org", "about": IP, "weight": 3, "codes": {
        "2": ("spam", "SBL: known source or host of spam"), "3": ("spam", "CSS: this server was seen sending mail of low reputation"), "4": ("bot", "XBL: an infected or misused computer sends from this address"),
        "9": ("network", "DROP: the whole network belongs to criminals"), "10": ("policy", "PBL: the provider says that no mail should come from here directly"), "11": ("policy", "PBL: a network for end users, no mail should come from here directly")},
        "who": "Used by very many mail servers. A listing here stops mail.", "url": "https://check.spamhaus.org/", "time": "CSS ends about 3 days after the last bad mail. PBL: about 15 minutes after the request.", "cost": "Always free. Who asks for money is a fraud.",
        "how": ["Repair the cause first. A second listing takes longer.", "Open check.spamhaus.org, type the address, press \"show details\" and follow the steps.", "Use a mail address of the same domain as the mail server. Gmail, Hotmail and the like are refused for PBL.",
                "PBL only: the address must be fixed, must be your mail server, and its name must lead to it and back."]},
    "spamcop": {"name": "SpamCop", "zone": "bl.spamcop.net", "about": IP, "weight": 2, "codes": {"2": ("spam", "People or traps have reported spam from this address in the last hours")},
        "who": "Used by many filters as one sign among others.", "url": "https://www.spamcop.net/bl.shtml", "time": "Ends by itself 24 hours after the last report, up to 4 hours more until all know it.", "cost": "Free.",
        "how": ["Stop the spam. Then wait: the entry goes away by itself.", "Do not write to ask for an early removal, SpamCop does not answer that.", "Write only when the report is wrong, with the proof that the person had signed up."]},
    "barracuda": {"name": "Barracuda", "zone": "b.barracudacentral.org", "about": IP, "weight": 2, "codes": {"2": ("spam", "Bad reputation at Barracuda")},
        "who": "Used by Barracuda mail filters, often in middle-sized companies.", "url": "https://www.barracudacentral.org/rbl/removal-request", "time": "Usually within 12 hours.", "cost": "Free.",
        "how": ["Repair the cause first.", "Fill in the removal form once: server address, mail address, telephone number, a true reason. Double requests are ignored."]},
    "mailspike": {"name": "Mailspike", "zone": "bl.mailspike.net", "about": IP, "weight": 1, "codes": {"2": ("spam", "Spam in the last hours"), "10": ("spam", "Worst reputation"), "11": ("spam", "Very bad reputation"), "12": ("spam", "Bad reputation")},
        "who": "Used by some filters, mostly in Southern Europe.", "url": "https://mailspike.org/iplookup.html", "time": "About one hour after the request.", "cost": "Free.", "how": ["Look up the address and press \"Request Delist\"."]},
    "psbl": {"name": "PSBL", "zone": "psbl.surriel.com", "about": IP, "weight": 1, "codes": {"2": ("spam", "Mail from here went to a trap address that nobody has ever used")},
        "who": "Small list, one sign among others.", "url": "https://psbl.org/remove", "time": "At once, some hours until all know it.", "cost": "Free.", "how": ["Anybody can remove the address on the page. Repair the cause first, otherwise it is back soon."]},
    "uce1": {"name": "UCEPROTECT level 1", "zone": "dnsbl-1.uceprotect.net", "about": IP, "weight": 1, "codes": {"2": ("spam", "This single address has sent mail to a trap")},
        "who": "Used by few servers, mostly in Germany, Austria and Switzerland.", "url": "https://www.uceprotect.net/en/rblcheck.php", "time": "Ends by itself about 7 days after the last hit.", "cost": "Waiting is free. Do not pay for a faster removal: it changes nothing at the cause.",
        "how": ["Repair the cause, then wait 7 days."]},
    "uce2": {"name": "UCEPROTECT level 2", "zone": "dnsbl-2.uceprotect.net", "about": IP, "weight": 0, "codes": {"2": ("neighbours", "Neighbours in the same network have sent spam. It is not about you")},
        "who": "Hardly any large mailbox provider uses it.", "url": "https://www.uceprotect.net/en/index.php?m=7&s=7", "time": "Ends when the provider has cleaned his network.", "cost": "Do not pay.", "how": ["You can do nothing at the list. Ask your provider to stop the abuse in his network."]},
    "uce3": {"name": "UCEPROTECT level 3", "zone": "dnsbl-3.uceprotect.net", "about": IP, "weight": 0, "codes": {"2": ("neighbours", "The whole provider is listed. It is not about you")},
        "who": "Hardly any large mailbox provider uses it.", "url": "https://www.uceprotect.net/en/index.php?m=7&s=8", "time": "Ends when the provider has cleaned his network.", "cost": "Do not pay.", "how": ["You can do nothing at the list. It matters only when a partner refuses your mail because of it."]},
    "dronebl": {"name": "DroneBL", "zone": "dnsbl.dronebl.org", "about": IP, "weight": 1, "codes": {c: ("bot", t) for c, t in (
        ("3", "Infected computer"), ("5", "Automatic misuse"), ("6", "Spam robot"), ("7", "Takes part in overload attacks"), ("8", "Open SOCKS proxy"), ("9", "Open web proxy"), ("10", "Chain of proxies"), ("11", "Web page proxy"), ("12", "Open name server"),
        ("13", "Tries passwords"), ("14", "Open proxy"), ("15", "Broken-in router"), ("16", "Worm that spreads by itself"), ("17", "Found as part of a robot network"))},
        "who": "Used by chat networks and some mail servers. Says a lot about infected machines.", "url": "https://dronebl.org/lookup", "time": "Volunteers check the request, up to a week.", "cost": "Free.", "how": ["Clean the machine or close the proxy.", "Ask for the removal on the lookup page, best from the same address."]},
    "blocklistde": {"name": "blocklist.de", "zone": "bl.blocklist.de", "about": IP, "weight": 1, "codes": {"*": ("attack", "Attacks on other servers were reported from this address in the last 48 hours")},
        "who": "Used by administrators, mostly in Germany.", "url": "https://www.blocklist.de/en/delist.html", "time": "Ends by itself after 48 hours, or within 60 minutes after the request.", "cost": "Free.", "how": ["Find the machine that attacks others. This is more than a mail problem.", "Then delete the address on the page."]},
    "gbudb": {"name": "GBUdb Truncate", "zone": "truncate.gbudb.net", "about": IP, "weight": 1, "codes": {"2": ("spam", "Almost everything from this address is spam")},
        "who": "Small list, one sign among others.", "url": "http://www.gbudb.com/truncate/", "time": "Ends by itself when good mail comes from the address.", "cost": "Free.", "how": ["Repair the cause. There is no form, the numbers decide."]},
    "s5h": {"name": "s5h.net", "zone": "all.s5h.net", "about": IP, "weight": 1, "codes": {"2": ("spam", "Spam or attacks from this address")},
        "who": "Small list, one sign among others.", "url": "http://www.usenix.org.uk/content/rbl.html", "time": "Not published.", "cost": "Free.", "how": ["Repair the cause, then ask on the page of the list."]},
    "dbl": {"name": "Spamhaus DBL", "zone": "dbl.spamhaus.org", "about": NAME, "weight": 3, "test": ("dbltest.com", "test"), "codes": {
        "2": ("spam", "Domain with a bad reputation: seen in spam"), "4": ("phish", "Domain used for stealing passwords"), "5": ("malware", "Domain that spreads harmful programs"), "6": ("malware", "Domain that controls infected computers"),
        "102": ("hacked", "A normal domain that criminals misuse for spam"), "103": ("hacked", "Your forwarding links are misused for spam"), "104": ("hacked", "A normal domain that criminals misuse for stealing passwords"),
        "105": ("hacked", "A normal domain that criminals misuse to spread harmful programs"), "106": ("hacked", "A normal domain that criminals misuse to control infected computers")},
        "who": "Used by very many mail servers and filters. Every mail with your domain in it suffers, also from other servers.", "url": "https://check.spamhaus.org/", "time": "Some minutes after the yes, up to 24 hours until all know it. Ends by itself when the signs end.", "cost": "Always free. Who asks for money is a fraud.",
        "how": ["Clean the website and the DNS records first: look for pages and subdomains that you did not make.", "Open check.spamhaus.org, type the domain and follow the steps."]},
    "surbl": {"name": "SURBL", "zone": "multi.surbl.org", "about": NAME, "weight": 2, "test": ("test.surbl.org", "surbl-org-permanent-test-point.com", "2.0.0.127"), "bits": {
        4: ("policy", "Domain for throw-away mail addresses"), 8: ("phish", "Domain used for stealing passwords"), 16: ("malware", "Domain that spreads harmful programs"), 32: ("spam", "Click counter in mail that people did not ask for"), 64: ("spam", "Domain seen in spam"), 128: ("hacked", "Broken-in website")},
        "who": "Used by SpamAssassin and many filters for the links in a mail.", "url": "https://surbl.org/surbl-analysis", "time": "Not published.", "cost": "Free.", "how": ["Clean the website, the computers that fill it, and the DNS access.", "Look up the domain and fill in the removal form."]},
    "uribl": {"name": "URIBL", "zone": "multi.uribl.com", "about": NAME, "weight": 2, "test": ("test.uribl.com", "2.0.0.127"), "bits": {
        2: ("spam", "Black: domain used by senders of spam"), 4: ("spam", "Grey: domain in mass mail that not everybody asked for"), 8: ("new", "Red: very new domain, or under watch")},
        "who": "Used by SpamAssassin and other filters for the links in a mail.", "url": "https://admin.uribl.com/", "time": "Not published.", "cost": "Free.", "how": ["Make a free account at URIBL, it is needed for the request.", "Look up the domain and send the delist request with a true reason."]},
}

# The cause in plain words: how it comes, how to find it, how to repair it.
CAUSES = {
    "spam": {"name": "Somebody sends spam through your mail", "why": "Most often one stolen mailbox password, a contact form that robots use, or a newsletter to people who never signed up.",
             "find": ["Count the sent mails for each mailbox and each hour in the log of the mail server. One mailbox with hundreds of mails at night is the answer.", "Look for forwarding rules and sign-ins from foreign countries in that mailbox.", "Check the contact form and the shop on the website: how many mails did they send?", "Ask marketing: what was sent in the last days, to which list, and where does the list come from?"],
             "fix": ["Change the password, end all open sessions, switch on a second factor for all mailboxes.", "Empty the queue of the mail server before you let it send again.", "Put a limit on mails for each mailbox and hour.", "Newsletter: only to people who have confirmed. Delete addresses that bounce.", "Send newsletters from an own subdomain, so that a mistake there does not stop the invoices."]},
    "bot": {"name": "An infected machine sends through your address", "why": "A computer, a camera, a router or a guest in the WiFi sends by itself. It uses the same public address as your mail server.",
            "find": ["Look in the firewall log: which inner address opens connections to port 25 outside? Only the mail server may do that.", "Look at routers, cameras, printers and the guest WiFi too, not only at PCs.", "Check if a proxy is open to the internet."],
            "fix": ["Close port 25 outbound for everything but the mail server. This alone stops most cases.", "Take the infected machine off the net, install it new.", "Give the mail server its own public address, and the guest WiFi another one."]},
    "policy": {"name": "Mail leaves from an address that is not meant for mail", "why": "The address belongs to a network for homes or changing addresses, or the provider has registered it as \"no mail from here\". Nobody has done anything wrong.",
               "find": ["Is this really your mail server? Or does a device send directly, for example a scanner or an old program?"],
               "fix": ["Best: send through the mail service of your provider, with user name and password on port 587 or 465.", "Own mail server: get a fixed address, let the provider set the name for it, then ask for the removal from the PBL."]},
    "phish": {"name": "Your domain is used to steal passwords", "why": "A page on your website or on a forgotten subdomain is not yours. Often an old WordPress part, or a DNS record that leads to a server you gave back.",
              "find": ["Compare all DNS records with the list of what you really use.", "Look for new files and pages on the web server.", "Look up the domain at Google Safe Browsing."], "fix": ["Take the page off the net, keep a copy for the investigation.", "Update the website and all its parts, change all passwords for website, hosting and DNS.", "Delete DNS records that nobody needs."]},
    "malware": {"name": "Your domain spreads harmful programs", "why": "Somebody has put files on your web server, or uses a subdomain.", "find": ["Look for new files on the web server and for records in the DNS that nobody knows."], "fix": ["Take the server off the net, restore it from a clean backup, close the hole that was used.", "This is a security incident: save the logs, think of the duty to report."]},
    "hacked": {"name": "Criminals misuse your website", "why": "Old software, a stolen password of the website, or an open DNS record. Your own pages still look normal.", "find": ["Search Google for site:yourdomain with words like casino or pharmacy.", "Look for users you do not know in the website's administration.", "Compare the DNS records with the list of what you use, look for a * record."],
               "fix": ["Take the website off the net while you clean it, if you can.", "Remove foreign files, update the website and all its parts, change all passwords, switch on a second factor.", "Delete DNS records that nobody needs."]},
    "attack": {"name": "Attacks on others come from your address", "why": "A machine behind this address tries passwords on other people's servers. So it is broken in.", "find": ["Look in the firewall log for many connections to ports 22, 25, 80 and 443 of foreign servers."], "fix": ["Take the machine off the net and install it new. Save the logs first.", "This is a security incident, think of the duty to report."]},
    "neighbours": {"name": "Others in the same network send spam", "why": "The list punishes the whole provider, not you.", "find": ["Nothing to find at your side."], "fix": ["Write to the provider. If it happens again and again, move the mail server to a better network."]},
    "network": {"name": "The network belongs to criminals", "why": "The network of this address is listed as a whole.", "find": ["Ask who rents this address to you."], "fix": ["Move to another provider now."]},
    "new": {"name": "The domain is very new", "why": "Young domains are watched, because criminals use a domain only for days.", "find": ["How old is the domain?"], "fix": ["Start with few mails a day and grow slowly over some weeks."]},
}

# The large mailbox providers keep own lists that nobody outside can ask. So we name the door of each.
BOXES = [
    ("Gmail", "Postmaster Tools shows your spam rate and your reputation. Keep the spam rate under 0.1 %, never reach 0.3 %. Needed: SPF or DKIM, a server name that leads back, TLS. From 5,000 mails a day also DMARC and one-click unsubscribe.", "https://postmaster.google.com/", "https://support.google.com/mail/answer/81126"),
    ("Microsoft 365", "Refused with the code 5.7.606 to 5.7.649: use the delist portal, it needs a mail address and the server address.", "https://sender.office.com/", ""),
    ("Outlook.com and Hotmail", "From 5,000 mails a day SPF, DKIM and DMARC are needed, otherwise 550 5.7.515. SNDS shows how Microsoft sees your server.", "https://substrate.office.com/ip-domain-management-snds/Postmaster/Policies", ""),
    ("Yahoo and AOL", "Sender Hub: rules, error codes, complaint reports and a contact form.", "https://senders.yahooinc.com/", "https://senders.yahooinc.com/smtp-error-codes/"),
    ("GMX and WEB.DE", "Rules, error codes and a contact form.", "https://postmaster.gmx.net/en/", "https://postmaster.gmx.net/en/error-messages"),
    ("t-online.de", "Code 554 means: this server address is blocked, also when it is new to them. Write to the contact in the error text. The name of the server must lead to a website with an imprint.", "https://postmaster.t-online.de/index.en.html", "https://postmaster.t-online.de/kontakt.en.php"),
]

# The text of a refused mail says more than every list. (pattern, who, what it means, what to do, link). First match wins, all matches are shown.
BOUNCES = [
    (r"spamhaus|\bzen\.|\bpbl\b|\bsbl\b|\bxbl\b", "Spamhaus list", "The server of the other side asks Spamhaus, and your sending address or domain is listed there.", "Look which part is named: PBL is the wrong way of sending, XBL an infected machine, SBL or CSS spam, DBL the domain.", "https://check.spamhaus.org/"),
    (r"spamcop", "SpamCop list", "Your sending address was reported in the last hours.", "Stop the cause and wait 24 hours.", "https://www.spamcop.net/bl.shtml"),
    (r"barracuda", "Barracuda filter", "The other side uses a Barracuda filter, and it does not like your address or this mail.", "Ask for the removal once. Is the address not listed there, the content of the mail was the reason.", "https://www.barracudacentral.org/rbl/removal-request"),
    (r"5\.7\.(?:60[6-9]|6[1-4]\d)\b", "Microsoft 365", "Microsoft has blocked the address of your mail server.", "Repair the cause, then use the delist portal.", "https://sender.office.com/"),
    (r"5\.7\.511\b", "Microsoft 365", "Your sending address is banned by Microsoft. The portal does not help here.", "Forward the whole refusal to delist@microsoft.com.", "https://sender.office.com/"),
    (r"5\.7\.515\b", "Outlook.com", "You send many mails, and SPF, DKIM and DMARC do not all pass.", "Repair the mail setup, see the chapter about it.", "https://substrate.office.com/ip-domain-management-snds/Postmaster/Policies"),
    (r"5\.7\.26\b", "Gmail", "The mail has no valid proof of its sender: neither SPF nor DKIM pass, or DMARC refuses.", "Add the service that sends this mail to SPF and switch on DKIM there.", "https://support.google.com/mail/answer/81126"),
    (r"4\.7\.28\b", "Gmail", "Too many mails in a short time, or too many complaints.", "Stop for 10 minutes, then start with one connection.", "https://support.google.com/mail/answer/81126"),
    (r"5\.7\.25\b|ptr record|reverse dns|rdns", "Name of the server", "Your server address has no name, or the name does not lead back to it.", "Ask your provider to set the reverse entry (PTR) to the name of your mail server.", "https://support.google.com/mail/answer/81126"),
    (r"(?:rx\.)?t-online\.de|554 ip[=:]", "t-online.de", "The address of your mail server is blocked there, or is new to them.", "Write to the contact in the error text, or use their form.", "https://postmaster.t-online.de/kontakt.en.php"),
    (r"gmx|web\.de|mail\.com|kundenserver", "GMX, WEB.DE or IONOS", "Their filter refuses the mail. The link in the error text names the reason.", "Open the list of error messages, then use the contact form.", "https://postmaster.gmx.net/en/error-messages"),
    (r"yahoo|aol\.com|\bTSS0\d|\bTS0\d", "Yahoo or AOL", "Too many complaints or an unusual amount of mail.", "Look up the code, then slow down.", "https://senders.yahooinc.com/smtp-error-codes/"),
    (r"dmarc", "DMARC", "The mail does not fit to the rule of the sender domain.", "The service that sends it must sign with DKIM for your own domain.", ""),
    (r"\bspf\b|not authorized to send|sender policy", "SPF", "The server that sent this mail is not in your SPF record.", "Add the service to the SPF record, or send through your normal mail server.", ""),
    (r"dkim", "DKIM", "The signature is missing or broken.", "Switch on DKIM at the service that sends. Is it on, something changes the mail on its way.", ""),
    (r"greylist|try again later|4\.[27]\.\d+ .*(?:temporar|later)", "Waiting line", "No refusal yet. The other side wants a second try.", "Nothing. Your server tries again by itself.", ""),
    (r"5\.1\.1\b|user unknown|no such user|does not exist|unknown recipient", "Wrong address", "This mailbox does not exist. It has nothing to do with lists.", "Delete the address. Many of these hurt your reputation.", ""),
    (r"5\.2\.2\b|mailbox (?:is )?full|over quota|quota exceeded", "Full mailbox", "The mailbox of the other side is full. It has nothing to do with lists.", "Try another way to reach the person.", ""),
    (r"blocked|blacklist|blocklist|reputation|spam|5\.7\.1\b", "Filter of the other side", "Their filter does not want this mail. The text does not say which list.", "Check the lists in this report. If all are clean, ask the administrator of the other side and send him this text.", ""),
]

# The registrable domain behind an SPF include or a mail host -> the name people know. Their servers serve thousands of companies: a listing there is their work, not the customer's.
SERVICES = {"outlook.com": "Microsoft 365", "office365.us": "Microsoft 365", "google.com": "Google Workspace", "googlemail.com": "Google Workspace", "amazonses.com": "Amazon SES", "sendgrid.net": "SendGrid", "mailgun.org": "Mailgun", "mandrillapp.com": "Mailchimp", "mcsv.net": "Mailchimp", "mcdlv.net": "Mailchimp",
            "mailchimp.com": "Mailchimp", "hubspotemail.net": "HubSpot", "hubspot.com": "HubSpot", "salesforce.com": "Salesforce", "exacttarget.com": "Salesforce Marketing Cloud", "zoho.com": "Zoho", "zoho.eu": "Zoho", "zohomail.com": "Zoho", "zohomail.eu": "Zoho", "kundenserver.de": "IONOS", "ionos.com": "IONOS", "ionos.de": "IONOS",
            "rzone.de": "STRATO", "strato.de": "STRATO", "ovh.net": "OVH", "ovh.com": "OVH", "gandi.net": "Gandi", "infomaniak.ch": "Infomaniak", "protonmail.ch": "Proton", "sendinblue.com": "Brevo", "brevo.com": "Brevo", "mailjet.com": "Mailjet", "mimecast.com": "Mimecast", "pphosted.com": "Proofpoint", "ppe-hosted.com": "Proofpoint",
            "hornetsecurity.com": "Hornetsecurity", "antispameurope.com": "Hornetsecurity", "retarus.com": "Retarus", "retarus.de": "Retarus", "zendesk.com": "Zendesk", "freshdesk.com": "Freshdesk", "freshemail.io": "Freshworks", "sophos.com": "Sophos", "barracudanetworks.com": "Barracuda", "messagelabs.com": "Broadcom", "trendmicro.com": "Trend Micro",
            "trendmicro.eu": "Trend Micro", "atlassian.net": "Atlassian", "postmarkapp.com": "Postmark", "mtasv.net": "Postmark", "sparkpostmail.com": "SparkPost", "cleverreach.com": "CleverReach", "rapidmail.com": "rapidmail", "emsecure.net": "Selligent", "secureserver.net": "GoDaddy", "yandex.net": "Yandex", "yandex.ru": "Yandex", "mail.ru": "Mail.ru",
            "apple.com": "iCloud", "icloud.com": "iCloud", "shopify.com": "Shopify", "stripe.com": "Stripe", "docusign.net": "DocuSign", "personio.de": "Personio", "klaviyo.com": "Klaviyo", "activecampaign.com": "ActiveCampaign", "emsd1.com": "ActiveCampaign", "constantcontact.com": "Constant Contact", "one.com": "one.com", "hostinger.com": "Hostinger", "locaweb.com.br": "Locaweb"}
