# Optional AWS deployment

## Design boundary

Docker Compose remains the default local environment. The same Python
application code and container images are used on ECS. Runtime differences are
injected through environment variables. AWS resources are created only by an
explicit Terraform apply and a manually dispatched GitHub Actions workflow.
Local development requires no AWS account, credentials or paid services.

## AWS topology

- ECS Fargate runs separate API and Streamlit services.
- An internet-facing Application Load Balancer routes API and health paths to
  FastAPI; other paths go to Streamlit.
- RDS PostgreSQL 16 is in private subnets, encrypted at rest, not publicly
  accessible, and accepts port 5432 only from the application security group.
- pgvector is supported by RDS PostgreSQL. After provisioning, execute
  CREATE EXTENSION IF NOT EXISTS vector and verify extversion.
- S3 stores versioned datasets, approved knowledge files and model artifacts.
  Public access is blocked and server-side encryption is enabled.
- IAM separates ECS task execution permissions from application task
  permissions. The task role has scoped access to approved S3 prefixes.
- Secrets Manager stores database and JWT secrets; ECS injects them at runtime.
- CloudWatch log groups retain container logs for 14 days; CPU and ALB 5xx
  alarms are provisioned.
- GitHub Actions assumes an AWS role through OIDC; no long-lived AWS keys are
  stored in GitHub.

## Before first deployment

1. Install Terraform >= 1.6, AWS CLI v2 and Docker.
2. Configure an AWS account/profile and select the intended region.
3. Copy terraform.tfvars.example to terraform.tfvars; set your trusted ingress
   CIDR and review all values. Do not use the example documentation IP.
4. Run terraform init, terraform fmt, terraform validate, then terraform plan.
   Inspect the plan and cost estimate before applying.
5. Apply the infrastructure. ECS desired counts default to zero so no tasks
   start before the first images are deployed.
6. Run the manual GitHub Actions workflow after configuring repository
   variables. It builds immutable SHA-tagged API/UI images, pushes to ECR,
   registers task-definition revisions and updates ECS services to one task.
7. Configure GitHub OIDC trust for this exact repository and allowed branch.
   Set variables AWS_ROLE_TO_ASSUME, AWS_REGION, ECS_CLUSTER, ECS_SERVICE_API,
   ECS_SERVICE_UI, ECS_TASK_FAMILY_API, ECS_TASK_FAMILY_UI,
   ECR_API_REPOSITORY and ECR_UI_REPOSITORY.
8. Configure the API database environment variables for a controlled admin
   connection, then run `python scripts/apply_migrations.py`. This applies
   pgvector, authentication, knowledge-base and restricted NL-to-SQL role
   migrations. Run dbt afterward so curated aggregate marts are created in
   `analytics` and staging views in `analytics_staging`.
9. Create an initial admin account using the scripts/create_user.py utility
   from a controlled ECS Exec session or another trusted network path.
10. Confirm health endpoints, API docs, CloudWatch logs and pgvector version.

## Networking modes

The development default places ECS tasks in public subnets with public IPs,
but task security groups accept inbound traffic only from the ALB security
group. RDS remains private. Restrict allowed_ingress_cidrs to trusted client
IP ranges. For production, set assign_public_ip = false and enable a NAT
gateway (or add suitable VPC endpoints) so private tasks can reach ECR and
Secrets Manager. NAT gateways and interface endpoints are billable.

The Terraform starter exposes HTTP only. Add an ACM certificate, HTTPS
listener, redirect from HTTP, WAF and a custom domain before real users or
sensitive data are introduced. The HTTP configuration is for controlled,
non-sensitive development only.

## Database TLS and pgvector

The API uses sslmode=require in AWS mode. After RDS is ready, execute:

    CREATE EXTENSION IF NOT EXISTS vector;
    SELECT extversion FROM pg_extension WHERE extname = 'vector';

AWS documents pgvector as a supported RDS for PostgreSQL extension. The exact
extension version varies by PostgreSQL engine release; verify the current AWS
extension matrix for the selected engine minor version and region before
production rollout. Terraform pins PostgreSQL 16.6 as an example baseline;
confirm that minor release remains available in the selected region.

## Authentication and access

The API uses signed JWT bearer tokens, PBKDF2 password hashing, roles
(admin/analyst/viewer), active-user checks and 60-minute token expiry. User
passwords are never logged. The database schema migration must be applied
before first sign-in. The initial admin is created manually; do not put
bootstrap credentials in source control.

The local Streamlit port is exposed on the LAN for trusted Wi-Fi use, while
API and PostgreSQL host ports are loopback-only. Use a trusted private network,
a strong JWT secret and unique user passwords. This starter is not a substitute
for HTTPS, SSO/MFA, rate limiting, a formal security review or healthcare
compliance controls.

## Deployment and rollback

- Deploy immutable image tags; never overwrite latest in production.
- The workflow registers new ECS task-definition revisions and updates each
  service. ECS retains prior revisions.
- Roll back with aws ecs update-service --cluster CLUSTER --service SERVICE
  --task-definition FAMILY:PREVIOUS_REVISION, then wait for service stability
  and verify health endpoints.
- Keep database schema changes backward compatible across at least one app
  release. Back up before destructive migrations.
- RDS automated backups are configured for seven days. Test point-in-time
  restore into a separate instance before relying on recovery procedures.
- S3 versioning is enabled. Restore an earlier object version when needed.
- Store Terraform state in a private, encrypted, versioned remote backend with
  locking before team use. The starter does not create a paid state bucket.
  Terraform state contains sensitive infrastructure values and must be
  protected.

## Recovery checklist

1. Check ECS service events and task stopped reasons.
2. Inspect CloudWatch log streams for API/UI errors.
3. Check ALB target health and security-group rules.
4. Verify RDS availability, storage, credentials and network path.
5. Roll back to the last known-good task-definition revision if an app release
   caused the incident.
6. Restore RDS from point-in-time backup or restore S3 object versions only
   after confirming the recovery point and data-loss window.
7. Record the incident, recovery point, actions and follow-up tests.

## Data handling

The bundled dataset is a research dataset. Do not upload identifiable patient
information, production clinical records, or unapproved documents to this
prototype. Confirm data rights, privacy obligations, threat model, encryption,
retention and access policies before real healthcare deployment.
