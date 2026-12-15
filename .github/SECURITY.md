# Security Policy

## Reporting a Vulnerability

Please report security issues, secret leaks, or workflow vulnerabilities privately to the repository maintainer rather than opening a public issue.

## Security Guarantees

- GQG core executes locally using Python standard library with zero third-party runtime dependencies.
- GQG redacts embedded credentials and secret patterns from reports.
- GitHub Actions workflows enforce least-privilege permissions and SHA-pinned external actions.
