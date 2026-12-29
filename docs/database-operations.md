# Institutional database operations

Use a dedicated MySQL 8.4 schema owned by the institution. Local SQLite and the optional legacy MySQL mirror remain supported for workstation use. Use the MySQL host name listed in the TLS certificate, a provider CA if needed, and an account with privileges scoped to this schema only. Require secure transport at the database. Rotate credentials through the provider and the deployment secret store.

## Prepare and bootstrap

1. Create an empty schema and the migration identity with `CREATE`, `ALTER`, `INDEX`, `REFERENCES`, and the schema data privileges. Keep the schema name distinct from the optional desktop mirror.
2. Add a separate web identity with `SELECT`, `INSERT`, `UPDATE` and `DELETE` on this schema. Limit network ingress to the authorized application and operator. Verify the web identity cannot connect to the other institutional databases.
3. Set `PL_INSTITUTION_DB_*` in a private operator process as listed in `.env.example`. Use the migration identity to run `python -m institution.admin migrate`. Run `python -m institution.admin bootstrap` once for a new institution. The operator enters a password on a private terminal. For an existing SQLite institution, use the import below instead of bootstrap.
4. Run `python -m institution.admin health` as the web identity before enabling sign-in. The check validates the TLS channel, schema version, and institution row. The HTTP health check covers the Streamlit process.

For an existing version 1 or 2 institutional schema, let active examinations finish, pause writes, and take a verified backup. Use the migration identity to run `python -m institution.admin migrate` before starting the new app. Version 2 adds assignment cancellation and scheduling-request tables. Version 3 adds end requests for active browser examinations. To roll back the application and database together, restore the pre-upgrade snapshot into a separate restricted schema and verify it before changing the deployment target.

## Administrator passwords and recovery

- **Local workspace.** From the repository, run `python setup_admin.py --migrate`, then `python setup_admin.py` in an interactive terminal with the project environment active. Enter the institution, administrator email, and a unique password of 12–256 characters. The prompt hides the password and asks you to confirm it.
- **Restricted institutional host.** Run `python -m institution.admin migrate` and `python -m institution.admin bootstrap` from a private operator shell using the schema migration identity. Set database values from the host’s secret store using the names in [the environment template](../.env.example). Give the deployed web process its separate restricted database identity. Keep administrator passwords in the operator’s password manager.
- **Repeat runs and rotation.** Setup leaves provisioned accounts and existing passwords intact. To rotate your password, sign in, open **My profile → Change password**, enter the current and new passwords, and sign in again. Rotation revokes all existing tickets for the account.
- **Administrator-assisted recovery.** After verifying the account owner, a second authorized administrator can select the account in **System settings** on the institutional host or **Settings** on the workstation, enter a unique temporary password, and confirm ticket revocation. Deliver the password privately. The account owner can then change it in **My profile**.

Local candidate self-registration is available on the private workstation after setup. For the institutional workspace, an authorized administrator or examiner provisions each candidate account. Administrators create staff accounts through account management.

## Move an existing SQLite workspace

Stop local writers, then take an encrypted, verified backup of the database, reports and original evidence. Restore the backup to a private staging directory first. Keep the original workspace and optional MySQL mirror intact. Check the institution's permission to move these records before transferring a staging copy.

With credentials for a newly migrated empty MySQL schema, run `python -m institution.admin import-legacy <private-staging-workspace>`. The source SQLite connection is read-only. The import copies accounts and password hashes, roster, schedules, assignments, runs and linked review decisions. It imports reports from completed, verified runs and omits evidence references and private mirror metadata. Users sign in again because existing tickets and login attempt state stay local. Operator imports require clean foreign keys and a readable report for every completed linked run. A failure rolls back the destination transaction. Unlinked legacy reports, images and reviews remain in the source backup. Compare counts and sample permissions before cutover.

## Backups and recovery

Enable provider-managed encrypted backups and point-in-time recovery with institution-approved retention. Where supported, use a schema-scoped backup identity and `mysqldump --single-transaction --no-tablespaces --ssl-mode=VERIFY_IDENTITY --ssl-ca=<provider-ca> -h <database-host> -u <backup-user> -p <schema>` via the provider's private backup tooling. Use an encrypted destination outside the repository. The command prompts for credentials. Confirm all tables are InnoDB and arrange to avoid schema changes during a logical backup.

Restore into a new restricted schema with matching constraints and indexes. Use `institution.admin health` and test Admin, Examiner and Candidate access, report counts, and scope with approved test records. Revoke restored tickets (`DELETE FROM tickets`) before allowing sign-in. Repoint only the restricted institutional deployment after acceptance. Leave the former database intact until the retention owner approves disposal.

To roll back the application, disable institutional admission, wait for current runs to save, and direct the deployment back to the last compatible published revision. Version 1 rollback to the local-only software uses the untouched local backup with an approved reconciliation of new cloud reports. Do not blindly restore an older database over newer records. Roll back the public demo separately only if its own verification fails.
