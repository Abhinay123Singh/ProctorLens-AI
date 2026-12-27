# Security policy

Use the public demo for synthetic trials. Keep the desktop institutional dashboard on loopback. Use a separate restricted deployment and private database for browser-based institutional access. Keep institutional exports, evidence and backups in approved private storage.

## Report a vulnerability

Use [GitHub private vulnerability reporting](https://github.com/Abhinay123Singh/ProctorLens-AI/security/advisories/new) if it is enabled. Otherwise request a private contact channel from the repository owner before sharing details. Include the affected commit, component, impact, and a minimal description using synthetic data. Keep credentials, candidate identities and evidence out of public issues.

Rotate any exposed credentials at their provider. Review deployment and repository access, then remove the credential from active configuration. Retain the commit and file location for incident review without copying its value.

## Deployment boundaries

- Keep Streamlit CORS and XSRF protection enabled. Terminate public TLS at the hosting platform or a trusted reverse proxy.
- Keep institutional hosting restricted while testing with synthetic administrator, examiner and candidate accounts. Assign separate database identities and schemas to each institution. Keep evidence capture disabled in the hosted app.
- Keep MySQL private and provision only the table privileges the mirror needs. Use PyMySQL 1.2.4 or newer for verified TLS to a private remote MySQL server. Set `PL_DB_SSL_CA` and use a hostname that matches the certificate.
- Use platform secrets or the process environment for credentials. Use short-lived TURN credentials in browser ICE configuration and keep the provider API token server-side.
- Download only the pinned model artifacts. Revalidate the source and SHA-256 before changing model pins or mirrors.
- Review dependency and secret-scan results before publishing. Establish retention, deletion, backups and access procedures locally before using real candidate records.
- The strict audit remains blocking on Pillow 13.0.0 when a fixed distribution is unavailable. The hosted camera path uses PyAV and does not accept image uploads or call Pillow ImageMath. Review the fixed package and rerun the audit before unrestricted institutional deployment. [Pillow advisory](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9)
