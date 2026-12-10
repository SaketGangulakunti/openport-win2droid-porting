# Security Policy

OpenPort processes untrusted binaries by design. Report anything that
turns that into a risk.

## Scope

| Area | In scope |
|---|---|
| Malformed EXE/APK parsing (memory bugs, path traversal in extraction) | yes |
| Command injection via generated Gradle/keystore files | yes |
| Keystore credential handling (leakage, weak defaults) | yes |
| Anything in this repo that executes network calls during *analysis* (must be none) | yes |

## Reporting

Use GitHub **private security advisories** (Report a vulnerability) on
this repository. Please include: a minimal triggering file (sha256), the
OpenPort version, and `openport doctor` output. Everything is analyzed
locally — never send private keys or keystore files.

## Keystore handling

- passwords are generated with `secrets.token_urlsafe(32)`
- stored in `keystore/keystore.properties` (project-local, gitignored)
- never logged, never transmitted
