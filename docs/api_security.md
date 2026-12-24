# Stage 5 API security

## Current audit and boundaries

The prior API and UI inherited .env through Compose. API database access and
NL-to-SQL used the privileged application connection, with SET LOCAL ROLE only
after connecting. JWT decoding checked HS256 but did not require expiry or
issuer/audience claims. Account status and role were checked against the
database on each request. Passwords use salted PBKDF2-SHA256.

The new runtime uses only healthcare_api for authentication, dashboard and
knowledge retrieval. NL-to-SQL remains disabled in the default Compose file.
Its optional future connection uses healthcare_query and SET LOCAL ROLE
healthcare_nl2sql_reader inside a read-only transaction with a five-second
timeout and a maximum 500-row result. SQL validation restricts the five
existing marts, excluding the overall mart. A separate approval and override
are required to enable it.

The API no longer loads .env or accepts an administrative connection as a
fallback. Operator scripts use explicit DB_HOST, DB_USER and either
OPERATOR_DB_PASSWORD_FILE, DB_PASSWORD or DATABASE_URL. Do not mount operator
credentials into API or UI containers. User administration and knowledge
ingestion remain operator-only. Keep their credentials in a separate private
file and invoke scripts from a trusted terminal.

## Proposed permissions

| Identity | Access |
|---|---|
| healthcare_api | CONNECT; USAGE on public and analytics; SELECT on six marts; SELECT on username, password_hash, role, is_active of platform_users; SELECT on chunk_id, source_name, chunk_index, content, embedding, search_vector of knowledge_chunks |
| healthcare_query | CONNECT; no inherited reader rights; may SET ROLE to healthcare_nl2sql_reader; read-only default and 5s timeout |
| healthcare_nl2sql_reader | Existing non-login SELECT on five approved subgroup marts only |
| healthcare_app | Existing privileged identity unchanged; still used by Airflow metadata and approved operators |

Production dbt grant macros reapply API SELECT after rebuild. Validation
schemas receive no API grants. The overall mart never grants the query reader.
The provisioning script aborts on unexpected effective table, column, schema,
sequence or security-definer function privileges. Review the read-only
preflight for inherited and PUBLIC access. PostgreSQL PUBLIC CONNECT and USAGE
cannot be denied per role. Other databases may remain connectable via PUBLIC;
review pg_hba and database ACLs separately if database-level connection
isolation is required. No shared PUBLIC or healthcare_app privileges are
revoked automatically.

## Private credentials

After approval, create a private directory outside the repository. Generate
a unique API password in a password manager. Generate a separate random
signing key. Save both without displaying them. This helper refuses overwrite.

```bash
export PLATFORM_SECRETS_DIR="$HOME/.local/share/healthcare-platform-secrets"
export PLATFORM_SECRET_GID="$(id -g)"
install -d -m 700 "$PLATFORM_SECRETS_DIR"
chgrp "$PLATFORM_SECRET_GID" "$PLATFORM_SECRETS_DIR"
python3 - "$PLATFORM_SECRETS_DIR" <<'PY'
import getpass, os, secrets, sys
from pathlib import Path
root = Path(sys.argv[1])
password = getpass.getpass("Healthcare API password from password manager: ")
if len(password) < 16 or "\n" in password or "\r" in password:
    raise SystemExit("Invalid password")
for name, value in (("api_db_password", password),
                    ("api_jwt_secret", secrets.token_urlsafe(48))):
    fd = os.open(root / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    # The API keeps its image UID and receives this restricted group.
    os.fchmod(fd, 0o640)
    with os.fdopen(fd, "w") as stream:
        stream.write(value)
PY
```

Back up the signing key securely in the password manager using an approved
secret manager workflow. Do not print it. Existing sessions will require a
new login. The private directory must be mode 0700 and its files must
belong to PLATFORM_SECRET_GID. The API receives that supplementary group
while retaining its image UID. Verify readability without printing contents.
Never make files world-readable.
Keep PLATFORM_SECRETS_DIR and PLATFORM_UID set in the deployment shell.

## Approval and deployment

No commands below were executed as part of implementation. Obtain approval
for database changes and runtime deployment separately. Pause and drain
warehouse tasks before updating dbt macros. Capture the current release,
image identifiers, role memberships and ACLs. Take a protected database backup
and verify its restoration in an isolated environment. Preserve existing users.

```bash
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  < sql/security/002_api_permission_preflight.sql
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  < sql/security/001_api_identities.sql
docker compose exec postgres psql -X -U healthcare_app -d healthcare
# In interactive psql: \password healthcare_api
# Enter the same password saved in api_db_password, then \q.
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  < sql/security/002_api_permission_preflight.sql
docker compose exec postgres psql -X -h 127.0.0.1 -U healthcare_api -d healthcare -W \
  -c 'BEGIN READ ONLY; SELECT current_user; ROLLBACK;'
```

Provisioning assumes PostgreSQL 16 and the six deployed marts. Stop if the
preflight reports unexpected privileges or provisioning aborts. Inspect
PUBLIC grants and ownership before proposing any separate remediation.
The query login has no password until separately approved. Keep NL-to-SQL
disabled. Only if a future review approves it, create a distinct private
query password file and use interactive \password healthcare_query. Verify
both allowed SELECTs and denied access using that login and SET ROLE before
using docker-compose.nl2sql.example.yml.

For the separately approved query login, verify the permitted boundary with
an interactive password prompt. A denied table query is expected to fail.

```bash
docker compose exec postgres psql -X -h 127.0.0.1 -U healthcare_query -d healthcare -W \
  -c 'BEGIN READ ONLY; SET LOCAL ROLE healthcare_nl2sql_reader; SELECT count(*) FROM analytics.mart_readmission_kpis; ROLLBACK;'
docker compose exec postgres psql -X -h 127.0.0.1 -U healthcare_query -d healthcare -W \
  -c 'BEGIN READ ONLY; SET LOCAL ROLE healthcare_nl2sql_reader; SELECT username FROM public.platform_users LIMIT 0;'
```

Verify the matching host authentication rule requires password authentication
such as SCRAM. A password prompt alone does not prove the server checked it.


After approval and verification, deploy the reviewed code and rebuild only
API and UI. Retain previous image identifiers for rollback.

```bash
docker compose build api ui
docker compose up -d --no-deps --force-recreate api ui
docker compose exec -T api sh -c 'test -r /run/secrets/api_db_password && test -r /run/secrets/api_jwt_secret'
```

Check readiness, login with existing audit_analyst and audit_viewer accounts,
role restrictions, dashboard, prediction/TreeSHAP and RAG. Verify no credentials
appear in logs. Do not trigger a DAG for this check. Resume warehouse tasks
only after reviewing the dbt grant changes.

## Rollback

Stop API traffic and pause warehouse tasks. Restore the previous approved
API/UI release and image identifiers, and restore the prior dbt macro release
before resuming builds. The previous API requires its prior approved runtime
configuration, which must be retained securely. If the privilege changes
were committed, review the captured ACLs and run the scoped rollback only
with explicit approval.

```bash
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  < sql/security/003_api_access_rollback.sql
docker compose exec -T postgres psql -X -U healthcare_app -d healthcare \
  < sql/security/002_api_permission_preflight.sql
```

Rollback retains roles, credentials, accounts and data. PUBLIC CONNECT may
still apply. Revoke or retire credentials separately only after review.
A subsequent dbt build with the new macros would regrant API access.

## Network and remaining risks

UI and API bind to loopback by default. UI_BIND_ADDRESS and UI_PORT are
explicit future LAN controls. Do not expose plain HTTP or the API directly
on an untrusted network. Before LAN access, configure a trusted HTTPS reverse
proxy, TLS certificates, authenticated access, firewall restrictions, secure
session handling and a reviewed proxy-header trust policy. Do not expose
PostgreSQL, Airflow or Ollama to the LAN.

Login throttling is bounded per client and globally in one API process.
Multiple workers require a shared limiter. RAG and NL-to-SQL share one
inference slot per process. This is not a substitute for TLS or a production
identity provider. The Airflow metadata connection still uses healthcare_app
and can administer the database. Migrate it separately. The current API
connects to the same database as Airflow metadata, so table ACL verification
is essential.

## Validated local release access boundaries

| Workflow | Viewer | Analyst | Admin |
| --- | --- | --- | --- |
| Aggregate dashboard | Yes | Yes | Yes |
| Knowledge assistant, when enabled | Yes | Yes | Yes |
| Batch scoring and explanation, when enabled | No | Yes | Yes |
| Natural-language analytics, when enabled | No | Yes | Yes |

FastAPI uses the restricted `healthcare_api` login; loader and dbt use dedicated identities. NL-to-SQL uses `healthcare_query` and the non-login `healthcare_nl2sql_reader` role. Runtime credentials are file-backed, the API runs non-root, JWT claims are validated, login attempts are rate-limited and request bodies are bounded. Service ports default to loopback, and interactive API documentation is disabled. Airflow metadata still uses the privileged application identity.

See [warehouse roles](warehouse_roles.md) and [release verification](release_validation.md).
