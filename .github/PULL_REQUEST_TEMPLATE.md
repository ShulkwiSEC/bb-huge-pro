## What and why

<!-- One idea per PR. What changed, and what problem does it solve? -->

## How I tested it

<!-- Commands you ran, and what you saw. Tests must not need the network, scanner binaries or an AI provider. -->

## Checklist

- [ ] Tests added or updated, and `BB_HUGE_IGNORE_PROGRAM_POLICY=false python -m pytest tests -q` passes
- [ ] Active behavior (anything beyond passive lookups) goes through the policy gate and the scope guard
- [ ] Detections need content proof, not just a status code
- [ ] Secrets are masked in output; no `.env`, tokens or real program data in the diff
- [ ] Screenshots are JPEG/WebP (PNG and MP4 go to Git LFS)
- [ ] Docs updated where behavior changed
