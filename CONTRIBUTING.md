# Contributing to bb-huge

Thanks for helping. The most useful contributions are **new recon stages**, **new bug bounty platforms**, **skills** and
**real-world bug reports with a reproduction**. Docs fixes are always welcome.

## Ground rules

1. **Authorized testing only.** Do not add code, skills or examples aimed at targets without permission.
2. **Safety is a feature.** Active tools must go through the policy gate. Every row must carry a host the scope guard can judge.
3. **Evidence over guesses.** A detection needs content proof, not just a status code.
4. **Leads, not findings.** Pipelines never create findings on their own. Humans promote leads.
5. **No secrets in the repo.** Mask secrets in output, and never commit `.env`, tokens or real program data.
   Use reserved domains (`example.test`, `x.test`) in tests and screenshots.

## Set up

```bash
git clone https://github.com/ShulkwiSEC/bb-huge-pro.git bb-huge && cd bb-huge
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt pytest
cp .env.example .env            # set SECRET_KEY and DEV_KEY
python run.py                   # portal on http://127.0.0.1:5000
```

Run the tests with the policy bypass **off**, so the policy tests see real DENY verdicts:

```bash
BB_HUGE_IGNORE_PROGRAM_POLICY=false python -m pytest tests -q
```

Tests must not need the network, scanner binaries or an AI provider. Mock the tool call and test the parser.

## Writing docs

Write the way the original README did: short, plain, specific. Say what a thing does and what you saw. A few habits make
text read as machine-written, so avoid them: bold labels at the start of every bullet, three-part lists for the sake of
rhythm, "not X but Y" setups, slogans, and a closing line that repeats the paragraph. Use sentence-case headings. If a
sentence adds nothing the reader doesn't already have, cut it.

## Add a recon stage

A stage is one package under `app/pipelines/recon/<name>/` with three things:

```python
TOOLS = ("mytool",)                                      # binaries, for the toolchain fingerprint

def build_input(state, run_dir, snapshot_guard):         # -> (relative_path, rows, units)
    ...
def execute(state_path, unit, items) -> UnitResult:      # one committed work unit
    ...
```

Then wire it in, in this order:

1. `app/pipelines/checkpoint/state.py`: add the name to `STAGES` (order matters), `OUTPUT_FILES` and `DEFAULT_CHUNKS`.
2. `app/pipelines/checkpoint/executor.py`: register it in `STAGE_BUILDERS`, `STAGE_EXECUTE` and `STAGE_TOOLS`.
3. **If it is active** (sends anything beyond passive lookups to the target): add it to `GATED` and `GATE_RATE` in
   `app/pipelines/checkpoint/policy.py`, and classify the tool in `TOOL_CLASSES` in `scripts/tool_policy.py`.
4. Show it: labels in `app/services/program_overview.py` and `app/routes/programs.py`; a lead mapping in
   `app/services/pipeline_findings.py`; text outputs in `app/pipelines/recon/txt_outputs/__init__.py`.
5. Test it: a pure parser test, plus add the stage to `NEW_STAGES` in `tests/test_recon_pipeline.py` so the fake executor covers it.

Look at `app/pipelines/recon/takeover_scan/` (about 60 lines) as the smallest complete example.

## Add a platform

Follow the runbook: [documentations/system/17-adding-a-platform.md](documentations/system/17-adding-a-platform.md).

## Pull requests

- Keep a PR to one idea. Describe what changed and why, and how you tested it.
- Add or update tests. Run the suite before you push.
- Do not commit generated files, `__pycache__`, or large binaries (images and videos are tracked with Git LFS).
- Screenshots: use **JPEG or WebP**, not PNG.
- Be kind. See the [Code of Conduct](CODE_OF_CONDUCT.md).

By contributing you agree that your contribution is licensed under the project's [MIT License](LICENSE).
