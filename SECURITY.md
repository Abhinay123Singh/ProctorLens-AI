# Security policy

Use the public demo for synthetic trials. Keep institutional accounts, MySQL, evidence, exported reports and backups on a trusted workstation or a private administrative network. Do not port-forward the institutional dashboard.

## Report a vulnerability

Use [GitHub private vulnerability reporting](https://github.com/Abhinay123Singh/ProctorLens-AI/security/advisories/new) if it is enabled. Otherwise request a private contact channel from the repository owner before sharing details. Include the affected commit, component, impact, and a minimal description using synthetic data. Keep credentials, candidate identities and evidence out of public issues.

Rotate any exposed credentials at their provider. Review deployment and repository access, then remove the credential from active configuration. Retain the commit and file location for incident review without copying its value.

## Deployment boundaries

- Keep Streamlit CORS and XSRF protection enabled. Terminate public TLS at the hosting platform or a trusted reverse proxy.
- Keep the institutional interface on loopback. Review permissions with synthetic administrator, examiner and candidate accounts before institutional rollout.
- Keep MySQL private and provision only the table privileges the mirror needs. Use PyMySQL 1.2.4 or newer for verified TLS to a private remote MySQL server. Set `PL_DB_SSL_CA` and use a hostname that matches the certificate.
- Use platform secrets or the process environment for credentials. Use short-lived TURN credentials in browser ICE configuration and keep the provider API token server-side.
- Download only the pinned model artifacts. Revalidate the source and SHA-256 before changing model pins or mirrors.
- Review dependency and secret-scan results before publishing. Establish retention, deletion, backups and access procedures locally before using real candidate records.
