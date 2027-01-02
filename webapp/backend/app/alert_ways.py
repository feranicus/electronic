"""alert_ways.py - what a company does about an incident, by kind of incident. Written by people, the same for everybody, no model touches it.

redalerts.py puts the proven facts of the incident in front of it. Every step is something the reader can do on his own systems. NIST SP 800-61r3 and
the CISA playbooks are the base for the order: keep evidence, stop, clean, come back, learn.
"""
NIS2 = "If your company falls under NIS2: early warning to the authority within 24 hours after you know of a significant incident, full notice within 72 hours. Personal data: 72 hours under GDPR, article 33."
WAYS = {
    "supplier": {
        "name": "A supplier was broken into",
        "prevent": ["Every internal tool that can read customer data needs single sign-on, a second factor that cannot be phished, and no exception for reporting tools.",
                    "An account sees only the rows it needs. A reporting tool must not read fields that can hold keys or passwords.",
                    "Look for keys and passwords in configuration data and remove them before they reach a data warehouse.",
                    "Raise an alarm when one account reads far more records than usual, and review these alarms every week."],
        "affected": ["You have, or had, an account at this supplier. Closed accounts and old test accounts count.",
                     "You gave this supplier a key, a token or a password for one of your own systems.",
                     "One of your other suppliers uses this supplier to handle your data. Ask them in writing."],
        "check": ["Search invoices, single sign-on logs, the password manager and the DNS text records for the name of the supplier.",
                  "List every connection: keys, tokens, webhooks and OAuth apps that this supplier can use in your systems.",
                  "Open the log of each connected system for the whole time window of the incident. Look for new addresses, new countries, large exports, new users and new keys."],
        "forensics": ["Save the logs first. Many services delete them after 30 or 90 days, so export them today.",
                      "Write down for each key: who made it, what it may do, where it was stored, when it was last used and from where.",
                      "Keep the message of the supplier with date and time. It starts your own legal clock.",
                      NIS2],
        "fix": ["Make a new key, put it in, then switch off the old one. Deleting the connection at the supplier does not switch off the key in your system.",
                "Give the new key only the rights it needs and an end date.",
                "Change the password at the supplier and everywhere else it was used, and switch on the second factor."],
        "work": ["Cannot change a key today? Limit it: read only, only from fixed addresses, or switch the connection off until it is changed.",
                 "Warn staff and customers about false mails that use the stolen names and support cases."]},
    "flaw": {
        "name": "A flaw that attackers use now",
        "prevent": ["Management pages do not belong on the open internet. Put them behind a VPN or an access service.",
                    "Keep a list of every device and program with its version that renews itself. Without the list nobody knows within an hour whether he is affected.",
                    "Install updates for systems on the internet within days, and within hours when attacks are known."],
        "affected": ["You run the named product in a version the maker lists as affected.",
                     "A supplier or a hosting company runs it for you.",
                     "The product is built into another product. Ask the maker for its parts list (SBOM)."],
        "check": ["Compare your version with the list on the maker's page, not with a news article.",
                  "Look from outside: does the login page or the service answer on the internet?",
                  "Search the logs since the first known attack for the signs the maker or the authority has published."],
        "forensics": ["Before the update: save memory, disk image and logs. An update can destroy the traces.",
                      "An update closes the door, it does not put out somebody who is already inside. Look for new users, new jobs, changed files and unknown programs.",
                      "Change the passwords and keys that were stored on the system.",
                      NIS2],
        "fix": ["Install the fixed version named by the maker.", "Check the version again after the restart."],
        "work": ["No update yet? Take the system off the internet or let in only known addresses.",
                 "Switch off the affected function when the maker says how."]},
    "package": {
        "name": "A poisoned package or tool",
        "prevent": ["Fix every version in a lock file and install only from it.",
                    "Wait some days before a new version is taken. Most poisoned versions are found within days.",
                    "Use your own package shelf (for example Nexus Repository) as the only source for builds.",
                    "Build machines get short-lived keys and may talk only to known addresses."],
        "affected": ["A lock file, an image or a developer's computer holds the named package in the named version.",
                     "A build ran in the time window, even when the package is gone today."],
        "check": ["Search all lock files, images and SBOM files for the name and the version.",
                  "Look at the build logs of the time window: which version was really installed?",
                  "Check the computers of developers too."],
        "forensics": ["Treat every key the build machine could read as stolen.",
                      "Keep the build log, the image and the package file.",
                      "Look for new releases, new keys and new public repositories in your own accounts.",
                      NIS2],
        "fix": ["Go back to the last clean version and build again from an empty cache.", "Change all keys the build could read."],
        "work": ["Stop builds that take new versions by themselves until the list of clean versions is final.", "Block the named version on your package shelf."]},
    "extortion": {
        "name": "Data theft or encryption with a demand for money",
        "prevent": ["Keep one copy of the backup that nobody can change or delete, and practise the way back.",
                    "A second factor for every access from outside, VPN and mail first.",
                    "Separate networks, so that one computer does not open all others.",
                    "Watch for large uploads at night and for new remote access tools."],
        "affected": ["You are a customer, a supplier or an employee of the named company.",
                     "You share a network connection or a login with it."],
        "check": ["Ask which of your data they hold, and since when.",
                  "Look for logins from the named company in your own systems since the start of the incident.",
                  "Expect false invoices and mails that quote real orders. Check changes of bank accounts by phone with a known number."],
        "forensics": ["Close shared connections until the other side gives the all-clear in writing.",
                      "Keep the logs of these connections.",
                      "Do not look for the stolen data on criminal pages yourself.",
                      NIS2],
        "fix": ["Change shared passwords and keys.", "Bring connections back one by one, with a second factor."],
        "work": ["Use another channel for urgent orders and payments until the systems are clean."]},
    "login": {
        "name": "Stolen logins or tricked people",
        "prevent": ["Use passkeys or security keys. A code by text message or app can be tricked out of people.",
                    "The help desk calls back on a known number before it resets an account.",
                    "Logins end after hours, not after months, and a stolen session stops when the device changes."],
        "affected": ["Your staff use the named service, or the same trick works on your help desk.",
                     "Your people use the same password at work and at the named service."],
        "check": ["Look for logins from new countries, new devices and new mail forwarding rules.",
                  "Check which outside apps have access to mail and files, and remove what nobody knows."],
        "forensics": ["Save the login logs for 90 days back.",
                      "Write down what the account could read in this time.",
                      NIS2],
        "fix": ["End all sessions of the account, then change password and second factor.", "Remove unknown apps and forwarding rules."],
        "work": ["Block logins from countries where nobody of you works.", "Tell everybody in one short mail how the trick works."]},
}

DORA = ("Banks, insurers and other financial companies in the EU (DORA, Delegated Regulation 2025/301): first notice about a major incident within 4 hours after it is classified and at most 24 hours after they know of it, "
        "the next report within 72 hours, the final one within a month.")
WAYS["sector"] = {
    "name": "Several companies of one industry are attacked at the same time",
    "prevent": ["Know which supplier you share with others. One broken supplier stops many companies on the same day.",
                "A second way for everything that must not stop for five days: payments, orders, messages.",
                "Updates for systems on the internet within hours, not weeks. Attackers now search for holes with machines.",
                "Decide before the day who may switch a service off, and practise how it comes back."],
    "affected": ["You are a customer of one of the named companies: what you need from them may stop, and your data may be among the stolen.",
                 "You work in the same industry: the same attackers and the same suppliers may reach you next.",
                 "You deliver IT to this industry: you can be the way in."],
    "check": ["Write down what runs through the named companies in the next ten days, and what happens when it does not.",
              "Same industry: ask every IT supplier you share with others, in writing, if he is affected and since when.",
              "Compare the systems you show to the internet with the list of flaws that are used in attacks now."],
    "forensics": ["Customers: keep the messages of the company with date and time, and note every failed transaction. You need it for claims.",
                  "Same industry: keep logs of remote access, suppliers' access and the mail system longer than usual, from two weeks before the first case.",
                  DORA, NIS2],
    "fix": ["Customers cannot repair the companies. They can keep their own business running and protect themselves against fraud that follows.",
            "Same industry: close access of suppliers that is not used, install open updates now, put more people on watch for the next weeks."],
    "work": ["Use the second way: another bank or provider, payment on account, cash, telephone.",
             "Tell your own customers and staff early what does not work and until when."]}
WAYS["service"] = dict(WAYS["sector"], name="A service that others need is down after an attack",
                       affected=["You need this service for your own work: orders, payments, appointments, messages.", "You have sent data to it. Ask if yours is concerned.", "You run the same kind of service: the same way in may work at yours."])

# WHO READS IT, and what he can do HIMSELF. "cannot" is as important: nobody is told to repair what belongs to somebody else. (who, can, cannot, [today], [this week])
_CUSTOMER = ("Your company is a customer", "keep your own business running, watch your own accounts, warn your people", "repair their systems, switch their service on, or change keys there. Do that only when they ask for it",
             ["List what goes through them in the next ten days: salaries, taxes, suppliers, orders. Move what cannot wait to another way.", "Call them on a number you know from a contract or card, not from a mail. Ask for the emergency way.",
              "Look at your account movements every day from the start of the incident on, and report wrong ones at once.", "A changed bank account or an urgent request by mail: a second person calls back before money moves."],
             ["Ask in writing: are our data concerned, since when, when is the next news.", "Write down how your company works five days without them, and open the second way now."])
_SAME = ("Your company works in the same industry", "your own systems, your suppliers' access, your people on watch", "find out more than the others publish, or stop the attackers at their place",
         ["Ask each IT supplier you share with others if he is affected. Close his access until he answers, when your business allows it.", "Install open updates on everything that stands on the internet, known attacked flaws first.",
          "Put more people on watch, also at night and on holidays, and agree who may switch a service off."],
         ["Practise to switch one important service off and on again.", "Check that you can send the first notice to the authority within the deadline."])
_SUPPLIER = ("Your company delivers IT to them", "your own access to customers, your updates, what you tell customers", "decide for the customer when his service comes back",
             ["Go through every access you have to customers: close what is not used, second factor for the rest.", "Tell your customers today if you are affected or not. Silence costs more trust than bad news."],
             ["Collect the proof customers will ask for: updates, access list, logs of the last weeks."])
_PERSON = ("You are a private customer", "your own money and your own attention", "speed anything up. Installing the app again or changing the password does not help unless they ask for it",
           ["Use only the number on your card or contract and the address you type yourself.", "Believe no call and no message that wants a code, a password or a transfer, also when it names real details.", "Keep some cash for a few days, and look at your movements when the access is back."],
           ["Your data was stolen? Ask the company which data, and watch for letters and contracts you did not make."])
_KEYHOLDER = ("Your company uses this service", "your keys, your connections, your logs", "see what the thief read at the service. Only they can tell you",
              ["Find every key, token and password you gave to it, and every system it can reach.", "Make new keys in your own systems, then switch off the old ones.", "Look in the logs of the connected systems for the time of the incident: new addresses, large exports, new users."],
              ["Ask them in writing which of your records were read.", "Give each key only the rights it needs, and an end date."])
READERS = {
    "sector": [_CUSTOMER, _SAME, _SUPPLIER, _PERSON], "service": [_CUSTOMER, _SAME, _PERSON],
    "supplier": [_KEYHOLDER, ("One of your suppliers uses it", "ask your supplier, and limit what he can reach at yours", "change keys at the service yourself", ["Ask your suppliers in writing if they use it and if your data went through it."], ["Put this question into the contract: notice within 24 hours."]), _PERSON],
    "flaw": [("You run this product yourself", "the update, the access from the internet, your logs", "wait. The attacks run by machine", ["Find every copy and its version.", "Save the logs, then install the fixed version the maker names.", "No update today? Take it off the internet or let in only known addresses."], ["Look for somebody who came in before the update: new users, new jobs, changed files."]),
             ("Somebody runs it for you", "ask, set a deadline, have the access closed", "install the update yourself", ["Ask your provider today: which version, when updated, did somebody look at the logs?"], ["Ask for the answer in writing."])],
    "package": [("You build software", "your lock files, your build machines, your keys", "clean the package itself", ["Search lock files, images and SBOM files for the name and version.", "Did a build run in that time? Change all keys it could read."], ["Wait some days before new versions are taken, and use your own package shelf."]),
                ("You only use software", "ask the makers of your programs", "see it from outside", ["Ask the makers of your important programs if the package is inside."], ["Ask for a parts list (SBOM) with each delivery."])],
    "extortion": [("Your company is a customer or partner", "shared connections, shared logins, your payments", "get the data back or talk to the criminals", ["Close shared connections until they give the all-clear in writing.", "Change shared passwords and keys.", "Check each changed bank account by telephone with a number you know."], ["Ask which of your data they hold."]),
                  _SAME, _PERSON],
    "login": [("Your people use this service", "your accounts, your second factor, your rules", "see attacks on other companies there", ["Look for sign-ins from new countries and devices, and for new forwarding rules.", "End all open sessions of accounts that look strange."], ["Change to passkeys or security keys, first for administrators."]),
              ("You run a help desk", "how an account is reset", "recognise a good liar by his voice", ["Call back on a known number before any reset. No exception for the boss."], ["Practise one false call a month."])],
}
# The line above the list in the post.
POST = {"sector": "Is your company a customer of one of them? You cannot repair their systems. You can do this today:", "service": "Does your company need this service? You cannot repair it. You can do this today:", "flaw": "If your company runs it, do this today:",
        "package": "If your company builds software, do this today:", "extortion": "If your company works with them, do this today:", "login": "If your people use it, do this today:", "supplier": "If your company uses it, do this today:"}
# What the judge is asked about each kind.
KINDS = {"sector": "Several companies of one industry or region are attacked or have switched off services at about the same time. It is not about one single supplier or product.",
         "service": "One organisation has switched off or lost a service that customers or citizens need, after an attack.",
         "supplier": "One company that other companies use as a supplier or online service was broken into, and keys, accounts or data of its business customers are concerned.",
         "flaw": "It is about a flaw in a product or program that attackers use, and an update or a setting repairs it.", "package": "A software package, extension or developer tool was poisoned.",
         "extortion": "One organisation is blackmailed: data stolen or encrypted and money demanded.", "login": "Attackers come in with stolen logins, false calls to the help desk or phishing at many companies."}
