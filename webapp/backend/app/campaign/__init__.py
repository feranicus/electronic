"""The Sales campaign: find companies that can become partners, prove their people, write, wait, listen.

    rules.py    countries, score, rhythm, brakes, the eight last questions. Pure.
    store.py    the tables, in the same database as the pipeline.
    door.py     the only way out to the web search and to the models, with the purse in front.
    finder.py   companies: own contacts, public network lists, web search, by hand. The check of one.
    people.py   the three people of a company, with proof (the code of jobhw.org, other roles).
    writer.py   the texts and the check of a text.
    mailer.py   sending from the mailbox of the person, answers, returned mail.
    worker.py   the loop.
    api.py      the routes. public.py: "yes, write to me" and "never again".

Design: docs/SALES_CAMPAIGN.md. Nothing is sent before a person starts a campaign AND approves its
first texts. This server opens no page of a company: facts come from the search engine's own copy of its pages.
"""
