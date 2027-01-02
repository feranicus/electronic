"""trades.py - what counts in which trade: a bank is not a car maker. The one home for C-BIQ, GEOPOL and the questions to the web.

Each trade has its own figures (a bank: money of customers and payments; a car maker: vehicles of a year), its own words for the four cases and its
own length of a standstill. `flow` marks a figure that is counted over a year, so that one day of it can be named. The days are OUR ASSUMPTION, taken
from public cases (CASES), and the report prints them.
"""
import re

#         key, label on the slide, flow?
KPI = {"finance": [("customers", "Customers", 0), ("deposits", "Money of customers", 0), ("loans", "Loans", 0), ("payments", "Payments of a year", 1), ("branches", "Branches", 0), ("staff", "Employees", 0)],
       "automotive": [("vehicles", "Vehicles of a year", 1), ("plants", "Plants", 0), ("staff", "Employees", 0)],
       "manufacturing": [("plants", "Plants", 0), ("orders", "Orders in the books", 0), ("staff", "Employees", 0)],
       "energy": [("customers", "Customers", 0), ("energy_mwh", "Energy of a year in MWh", 1), ("plants", "Plants", 0), ("staff", "Employees", 0)],
       "telecom": [("customers", "Customers", 0), ("sites", "Radio sites", 0), ("staff", "Employees", 0)],
       "retail": [("stores", "Shops", 0), ("customers", "Customers", 0), ("staff", "Employees", 0)],
       "healthcare": [("patients", "Patients of a year", 1), ("beds", "Beds", 0), ("sites", "Places", 0), ("staff", "Employees", 0)],
       "transport": [("passengers", "Passengers of a year", 1), ("parcels", "Parcels of a year", 1), ("vehicles", "Vehicles", 0), ("staff", "Employees", 0)],
       "government": [("residents", "People it serves", 0), ("staff", "Employees", 0)],
       "software": [("customers", "Customers", 0), ("staff", "Employees", 0)],
       "other": [("customers", "Customers", 0), ("staff", "Employees", 0)]}
NAME = {"finance": "Banks and insurance", "automotive": "Car makers", "manufacturing": "Industry", "energy": "Energy", "telecom": "Telecom", "retail": "Retail", "healthcare": "Health", "transport": "Transport",
        "government": "Public bodies", "software": "Software", "other": "Other companies"}
STOP = {"finance": (1, 4, 14), "automotive": (3, 10, 35), "manufacturing": (2, 7, 30), "energy": (1, 5, 20), "telecom": (1, 3, 10), "retail": (1, 7, 45), "healthcare": (2, 10, 30), "transport": (1, 4, 14), "government": (2, 14, 60)}
# what the four cases look like in this trade. Missing = the general sentence of losses.TELL
TELL = {"finance": {"stop": "No app, no card, no branch: customers can not reach their money"},
        "automotive": {"theft": "A false invoice of a supplier, or a changed account number", "stop": "The assembly line stops, and suppliers that deliver to the minute stop with it", "supplier": "One maker of parts or the parts logistics is down", "data": "Designs of new models, and data that cars send home"},
        "manufacturing": {"theft": "A false invoice of a supplier, or a changed account number", "stop": "Plants stand still, orders wait", "supplier": "A maker of parts or the planning system is down", "data": "Drawings, recipes and prices"},
        "energy": {"theft": "A false invoice, or a changed account number", "stop": "Billing and trading stand still, and the plant runs by hand", "supplier": "The network operator or a control system service is down", "data": "Customer files and plans of the grid"},
        "telecom": {"theft": "Stolen numbers, and calls that somebody else pays", "stop": "Customers can not call, and banks can not send their codes", "supplier": "A cable, a tower company or the roaming partner is down", "data": "Who called whom, and papers of customers"},
        "retail": {"theft": "Changed account numbers, and stolen vouchers", "stop": "The web shop is closed and shelves stay empty", "supplier": "Card terminals or the warehouse service are down", "data": "Customer accounts and card data"},
        "healthcare": {"theft": "A false invoice, or a changed account number", "stop": "Operations are moved, work goes on with paper", "supplier": "The laboratory or the billing service is down", "data": "Files of patients, then blackmail"},
        "transport": {"theft": "Cargo sent to a false address, or a changed account number", "stop": "Planes, trains or lorries wait", "supplier": "Check-in, customs or route planning is down", "data": "Travel data and papers of passengers"},
        "government": {"theft": "Payments to a false account", "stop": "Offices can not pay, register or answer", "supplier": "The data centre of the country or a shared service is down", "data": "Files of citizens"},
        "software": {"stop": "The service is down for all customers at once", "data": "Data of all customers, and the source code"}}
WORDS = (("finance", r"bank|banco|banque|sparkasse|financ|insur|versicher|seguro|capital|kredit|credit|invest"), ("automotive", r"automo|volkswagen|audi|porsche|skoda|\bbmw|mercedes|daimler|renault|toyota|stellantis|vehicle"),
         ("telecom", r"telecom|telekom|telefon|mobile|vodafone|unitel"), ("healthcare", r"health|hospital|klinik|clinic|medic|pharma"), ("energy", r"energ|petro|\boil|gas\b|power|strom|electric|sonangol"),
         ("transport", r"airline|airways|logist|railway|bahn|shipping|\bport\b|cargo"), ("government", r"minist|govern|municip|\bgov\b"), ("retail", r"retail|supermarket|\bshop"), ("software", r"software|\bsaas\b"))


def of(text):
    """The trade a name speaks of, or ''. A name is a hint; what the company says about itself (outside.py) comes after it."""
    t = str(text or "").lower()
    return next((k for k, rx in WORDS if re.search(rx, t)), "")


def label(key):
    return next((lb for rows in KPI.values() for k, lb, _f in rows if k == key), key)


def flow(sector, key):
    return any(k == key and f for k, _l, f in KPI.get(sector) or KPI["other"])


def tell(sector, general):
    return dict(general, **TELL.get(sector, {}))
