# 30 December 2026: the engine saw it and lost it

A person reviewed one report by hand and had 17 findings. The engine had 6 of them, and none of the two Critical ones. It had
most of the servers in its hands. They were lost on the way to the slide:

- evidence was cut to eight lines before doubles were removed, so one server filled the list;
- certificate names were cut at 60 in alphabetical order: everything after the letter h was gone;
- all 13 questions to Shodan asked for the same word;
- the ownership filter knew "theirs" and "delete", and no "ask";
- nobody looked at the neighbours, where the servers of a company they had bought stood;
- one service could have one fault only, every firewall was Critical, the list of exploited flaws was four lines typed in 2024;
- all four models had written a part, so nobody was left to read it, and "unaudited" looked like "clean";
- a bank outside Europe was told about German regulators.

Replay on the old code: 17 of 20 checks red. Now `test_missed_estate.py` is green with 55 checks, all names and addresses in it invented.

Decided:
1. Nearness asks, a name proves. Three answers instead of two. A purchase is never added without a yes.
2. Every cut is written down (`truncated`) and forbids the conclusions that need the whole list.
3. A first result in 3 to 7 minutes and a deep pass after it, instead of one run that is too slow for the first and too short for the second.
4. The audit runs BEFORE the decks are drawn, and each finding is read by a model that did not write it. Jev never writes, so it can always read.
5. Version 2 goes to the page and as a link by email to the person who started the run. Never to the assessed company.
6. An expired certificate has one severity in all decks (Medium). It was Critical in one and Medium in the other.
7. Answers given in an earlier round still hold in the next one. Each round used to forget them.

Seen while looking at the page: `{n}` stood in the text because `t()` fills nothing in, and the class `ok` of the steps was the green
box of another part. Both were invisible to every gate.

Not done: company relations from the GLEIF register, real assigned address ranges instead of blocks of 16, a check of ten reviewed companies.
The whole design: `docs/DEEP_PASS.md`.
