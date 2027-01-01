"""iso27001.py - the 93 controls of ISO/IEC 27001:2022, Annex A, and the papers an auditor asks for. Names in our own words: the text of the standard is
not ours to copy, buy it before the audit. how: m = a machine can prove it, d = a written rule with a name under it, p = a person has to say it is so.
"""
C = """5.1 d Rules for security, written and approved|5.2 d Who is responsible for what|5.3 m Nobody does a risky thing alone|5.4 d Managers ask for it and live it|5.5 d Who calls which authority|5.6 p Contact with the security community
5.7 m Knowing the newest threats|5.8 d Security in every project|5.9 m List of everything we have|5.10 d What people may do with our things|5.11 p Things come back when people leave|5.12 d Classes of information|5.13 d Marks on information
5.14 d Sending information safely|5.15 m Who may open what|5.16 m One account for one person|5.17 m Passwords and keys|5.18 m Rights are given, checked and taken back|5.19 d Security with suppliers|5.20 d Security in supplier contracts
5.21 m Security of foreign software parts|5.22 d Suppliers are checked again|5.23 m Safe use of cloud services|5.24 d Plan for incidents|5.25 d Deciding what is an incident|5.26 d What is done in an incident|5.27 m Learning from incidents|5.28 d Keeping evidence
5.29 d Security while something is broken|5.30 m Ready to go on after a failure|5.31 d Laws and contracts|5.32 d Licences and rights of others|5.33 d Keeping records|5.34 d Privacy|5.35 p Somebody independent looks at it|5.36 m Are our own rules followed|5.37 m Work steps are written down
6.1 p Checks before somebody is hired|6.2 p Security in the work contract|6.3 p Training|6.4 d What happens when rules are broken|6.5 p Duties after somebody leaves|6.6 p Secrecy agreements|6.7 d Working from home|6.8 d Reporting something strange
7.1 p Border of the office|7.2 p Entry to the office|7.3 p Safe rooms|7.4 p Watching the rooms|7.5 p Fire and water|7.6 p Work in safe areas|7.7 d Clean desk and locked screen|7.8 p Place of devices|7.9 p Devices outside the office|7.10 p Disks and sticks|7.11 p Power and supply
7.12 p Cables|7.13 p Care of devices|7.14 p Throwing devices away|8.1 p Laptops and phones|8.2 m Administrator rights|8.3 m Access to information|8.4 m Access to the code|8.5 m Safe login|8.6 m Enough memory and disk|8.7 p Protection from malware|8.8 m Known flaws are repaired
8.9 m Safe settings|8.10 d Deleting information|8.11 d Hiding personal data|8.12 m Nothing leaks out|8.13 m Backups|8.14 m A second one when the first fails|8.15 m Logs|8.16 m Somebody watches|8.17 p Clocks run the same|8.18 m Powerful tools are limited
8.19 m Installing on servers|8.20 m Safe networks|8.21 m Safe network services|8.22 m Separate networks|8.23 p Filter for websites|8.24 m Encryption|8.25 m Safe way of developing|8.26 m Security wishes for each program|8.27 d Safe architecture|8.28 m Safe code
8.29 m Security tests|8.30 p Development by others|8.31 m Development, test and real world are separate|8.32 m Changes are controlled|8.33 d Test data|8.34 p Audits do not break things"""
CONTROLS = [(x.split(" ", 2)[0], x.split(" ", 2)[1], x.split(" ", 2)[2]) for x in C.replace("\n", "|").split("|")]
# The papers of the management system (clauses 4 to 10). (key, title, clause, what has to stand in it)
PAPERS = [
    ("scope", "Scope", "4.3", "which company, products, places and people are covered, and what is left out and why"),
    ("policy", "Information security policy", "5.2, control 5.1", "one page: what we protect, for whom, the goals, the promise to get better, who is responsible"),
    ("roles", "Roles and duties", "5.3, control 5.2", "who decides, who runs, who checks; at least two different people"),
    ("risk_method", "How we judge risks", "6.1.2", "scale for damage and likelihood, who accepts which risk, when it is done again"),
    ("risk_plan", "Risks and what we do about them", "6.1.3, 8.2, 8.3", "a table: risk, damage, likelihood, what we do, who, until when"),
    ("goals", "Goals and numbers", "6.2, 9.1", "three to five goals with a number, who measures, how often"),
    ("access", "Rule for access and passwords", "controls 5.15 to 5.18, 8.2 to 8.5", "who gets an account, second factor, keys, what happens when somebody leaves"),
    ("suppliers", "Rule for suppliers", "controls 5.19 to 5.23", "list of suppliers with what they hold of ours, how they are checked, what stands in the contract"),
    ("incidents", "Plan for incidents", "controls 5.24 to 5.28, 6.8", "who is called, first hour, evidence, notices to authorities within 24 and 72 hours, lessons"),
    ("continuity", "Going on after a failure", "controls 5.29, 5.30, 8.13, 8.14", "what must run again within how many hours, backups, the last practised way back"),
    ("development", "Rule for development and changes", "controls 8.4, 8.25 to 8.33", "branch, review, gate, test platform, yes of a person, way back"),
    ("data", "Classes, keeping and deleting of data", "controls 5.10 to 5.14, 5.33, 5.34, 8.10 to 8.12", "three classes, where each may lie, how long, how it is deleted"),
    ("people", "People: start, training, leaving", "controls 6.1 to 6.8", "secrecy agreement, training once a year, checklist for the last day"),
    ("audit", "Internal audit", "9.2", "plan for the year, who audits (not the one who did the work), findings"),
    ("review", "Review by the management", "9.3, 10.1, 10.2", "once a year: numbers, incidents, audit, decisions, signed"),
]
