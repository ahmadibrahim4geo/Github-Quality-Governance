# Security Policy

## Supported Versions

| Version | Supported |
|---|---|
| `1.0.x` | Yes |
| `< 1.0.0` | No |

## Reporting a Vulnerability

Please do **not** open public GitHub issues for suspected secrets, workflow bypasses, or security vulnerabilities.
Report vulnerabilities privately via GitHub Private Vulnerability Reporting (Security Advisories on `ahmadibrahim4geo/Github-Quality-Governance`) or directly to the maintainer (`ahmadibrahim.geo@gmail.com`) with affected commit SHA and reproduction steps.

## Security Guarantees

- GQG core executes locally using the Python standard library with zero third-party runtime dependencies.
- GQG redacts embedded credentials and secret patterns from reports and remote URLs.
- GitHub Actions workflows enforce least-privilege permissions and 40-character SHA-pinned external actions.
