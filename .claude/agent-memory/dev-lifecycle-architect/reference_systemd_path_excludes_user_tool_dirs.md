---
name: reference-systemd-path-excludes-user-tool-dirs
description: bb-huge.service's inherited PATH lacks ~/.go/bin, ~/.local/bin, ~/.cargo/bin; a Kali httpx name collision and an amass sudo/libpostal gotcha to know before touching subprocess tool resolution.
metadata:
  type: reference
---

On this box, `systemctl cat bb-huge.service` runs `ExecStart=/home/shulkwisec/.local/bin/uv run run.py`
with no `Environment=PATH=...` override, so it inherits systemd's own default
PATH. Confirmed live via `/proc/<flask-pid>/environ`:

```
PATH=/data/Work/bb-huge/.venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin
```

No `~/.go/bin`, `~/.local/bin`, or `~/.cargo/bin` — any code that shells out to a
`go install`/`pipx install`/`cargo install` binary and resolves it via plain
`shutil.which()`/bare `PATH` lookup will silently fail to find it under this
service, even though an interactive login shell's PATH (which does include those
dirs) finds it fine. This is the root cause behind
[[project_recon_pipeline_modular_split]]'s tool-resolution bug — see the fix in
`app/recon_pipeline/checkpoint/state.py::_binary`/`_TOOL_DIRS`.

Two host-specific gotchas found while diagnosing this, useful for any future
subprocess-tool work on this box (not just recon):

- **`/usr/bin/httpx` is NOT ProjectDiscovery's httpx.** It's a Python HTTP client
  CLI (`Usage: httpx [OPTIONS] URL`). The real recon tool is
  `~/.go/bin/httpx`. A naive PATH search that just adds `~/.go/bin` to PATH
  without an explicit preference will still resolve the wrong one if `/usr/bin`
  sorts earlier in the search order — must check that dir first/explicitly for
  this one tool name specifically.
- **Kali's apt `amass` package (`/usr/bin/amass`) is a wrapper shell script**
  around `/usr/lib/amass/amass`, and on first run (no
  `/usr/share/libpostal/transliteration`) it does
  `sudo libpostal_data download all /var/lib/libpostal` before delegating.
  Under a non-interactive/no-TTY caller (confirmed: `subprocess.Popen` from the
  systemd service, and plain `bash -c` with no TTY) that `sudo` call fails
  immediately ("sudo: a password is required"), so the wrapper exits 1 via
  `set -e` and amass never actually runs. Not a bb-huge bug — an environment
  fact about this specific host's amass install. Confirmed via `sudo -n -l`
  (no NOPASSWD entry for `libpostal_data`) and a direct wrapper invocation with
  `stdin=/dev/null` and no controlling terminal.
