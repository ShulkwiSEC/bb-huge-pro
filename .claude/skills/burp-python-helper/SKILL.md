---
name: burp-python-helper
description: Perform bounded offline Python 3 analysis on Gumgom/Burp artifacts.
---

# Burp Python helper

Use Python 3 only after Gumgom has exported a bounded exchange or endpoint artifact. The helper is for JSON/header comparison, encoding variants, deterministic mutation lists, local timing/statistical summaries, and compact derived artifacts.

Python does not access Montoya directly. Live traffic, replay, identities, evidence, and Burp jobs use MCP. Do not install the legacy PyPI `burp` package (Python 2/Jython-era interfaces), and do not add PyBurp as a production runtime dependency.

Keep input and output bounded, redact secrets, preserve source IDs, and state the sample size and limitations.
