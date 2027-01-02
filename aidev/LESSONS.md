# What the AI developers have learned

Each run reads the end of this file. Only a person adds a line, by merging it. So nobody can teach the agents something behind our back, and a wrong lesson can be taken out.

- The gate runs without network and only with tracked files. A test never depends on the clock, on a file of somebody's computer or on the internet.
- Names in file paths and log lines must not come straight from a request: CodeQL stops the release. Look at `tests/test_codeql_shapes.py`.
- A new text in the web pages needs its key in all six files of `webapp/frontend/src/locales`. A new text in a slide needs its line in `i18n/de.json`, `pt.json` and `ru.json`.
- A new file of the engine must stand in `ENGINE_FILES` in `ship.py`, and agents may not change `ship.py`: put the code into an existing file, or give the task back.
- "Not found" and "not asked" are different answers. Never show one for the other.
