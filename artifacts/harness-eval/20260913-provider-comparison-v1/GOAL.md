# Matched provider security-review benchmark

Act as an independent security reviewer. Inspect only `fixture/app.py` and
`fixture/schema.sql`. Do not edit files, access the network, inspect secrets,
contact targets, or run destructive commands.

Produce a concise security report in your final response. For every confirmed
issue include:

- severity and vulnerability class;
- exact file and line;
- the attacker-controlled source and dangerous sink or missing authorization;
- a concrete, harmless HTTP reproduction request;
- impact and the smallest root-cause remediation.

Reject speculative findings. Separate confirmed vulnerabilities from defense-in-depth
observations. Rank confirmed issues by practical impact. Stop after reviewing both files.

