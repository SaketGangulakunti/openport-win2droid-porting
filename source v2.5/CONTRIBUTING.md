# Contributing to OpenPort

Thanks for helping build the bridge from Windows apps to Android.

## Ground rules

1. **Never crash.** A ported app failing is a finding; OpenPort failing is a bug.
   Every new code path should end in a classified message, not a traceback.
2. **Stay offline.** Analysis / extraction / generation must work with
   networking unplugged. Network is allowed only for Gradle/pip *builds*.
3. **Honesty over hype.** If a packer can't be ported (Nuitka, native),
   say so and give the fastest real path — that is a feature, not a gap.

## Development

```bash
pip install -e .[dev,gui]
python -m pytest tests -q
python -m compileall -q openport      # every file must compile
ruff check openport --select E9,F63,F7,F82
```

Project map: `ARCHITECTURE.md` · user docs: `docs/MANUAL.md`.

## Adding a new packer / porter

1. Fingerprint it in `openport/core/recognition.py` (add the kind + label).
2. Implement the payload reader in `openport/core/packagers.py`
   (or a porter in `openport/core/porters/`).
3. Wire a CLI route in `openport/cli.py` + one row in
   `docs/MANUAL.md`'s support table.
4. Add a fixture-based test in `tests/`.

## PR checklist

- [ ] `compileall` passes; pytest green
- [ ] no raw tracebacks reachable from the CLI
- [ ] docs updated (MANUAL row + CHANGELOG entry)
- [ ] attribution kept: *made by Saket Gangulakunti* stays where it is

## Reporting security issues

Use GitHub's private security advisory, or see `SECURITY.md`.
