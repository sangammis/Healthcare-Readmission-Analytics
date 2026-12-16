# Optional AWS deployment

## Design boundary

Docker Compose remains the default local environment. The same Python packages,
FastAPI app and Streamlit UI are packaged into containers for AWS. AWS resources
are created only by an explicit Terraform apply and a manually dispatched
GitHub Actions workflow. No AWS account, key, or paid service is required for
local development.

## AWS topology

- ECS Fargate runs separate API and Streamlit services.
- An internet-facing Application Load Balancer routes API and health paths to
  FastAPI; other paths go to Streamlit.
- RDS for PostgreSQL 16 is in private subnets, encrypted at rest, not publicly
  accessible, and accepts port 5432 only from the application security group.
- pgvector is enabled with CREATE EXTENSION after database creation. Verify it
  with SELECT extversion FROM pg_extension WHERE extname = 'vector'.
- S3 stores versioned datasets, approved knowledge files and model artifacts.
  Public access is blocked and server-side encryption is enabled.
- IAM separates ECS task execution permissions from application task
  permissions. The task role has scoped access to approved S3 prefixes.
- Secrets Manager holds generated database credentials; ECS injects the
  password at runtime. Do not put secrets in source control or image layers.
- CloudWatch log groups retain container logs for 14 days.
- GitHub Actions assumes an AWS role through OIDC; no long-lived AWS access
  keys are stored in GitHub.

## Before first deployment

1. Install Terraform >= 1.6, AWS CLI v2 and Docker.
2. Configure an AWS account/profile and select the intended region.
3. Copy terraform.tfvars.example to terraform.tfvars; set your own ingress
   CIDR and review all values. Never use the example documentation IP.
4. Run terraform init, terraform fmt -check, terraform validate, then
   terraform plan. Inspect the plan and expected monthly cost before apply.
5. Apply the infrastructure. ECS desired counts default to zero so no broken
   bootstrap image is pulled and no Fargate tasks start before deployment.
6. Build and push first images to the two ECR repositories, register the first
   task-definition revisions, and set desired service counts to one. The
   manual GitHub Actions workflow performs image build, push and service update
   after its repository variables are configured.
7. Create an AWS IAM role trusted only by this GitHub repository and intended
   branch/environment. Use the GitHub OIDC provider and least-privilege ECR
   push plus ECS task-definition/service update permissions. Set repository
   variables: AWS_ROLE_TO_ASSUME, AWS_REGION, ECS_CLUSTER, ECS_SERVICE_API,
   ECS_SERVICE_UI, ECS_TASK_FAMILY_API, ECS_TASK_FAMILY_UI,
   ECR_API_REPOSITORY and ECR_UI_REPOSITORY.
8. Run the Deploy to AWS (manual) workflow from an allowed branch. It tags
   images with the commit SHA unless an immutable tag is supplied.
9. Confirm health endpoints, API docs, CloudWatch logs and the RDS pgvector
   extension version.

## Networking modes

The development default places ECS tasks in public subnets with public IPs,
but task security groups accept inbound traffic only from the ALB security
group. RDS remains private. Restrict allowed_ingress_cidrs to your known client
IP range. For production, set assign_public_ip = false and enable a NAT gateway
(or add suitable VPC endpoints) so private tasks can reach ECR, Secrets Manager
and other required services. NAT gateways and interface endpoints are billable.
Use HTTPS with an ACM certificate and an HTTPS listener before exposing real
users or sensitive data. The HTTP listener is for controlled non-sensitive
development only.

## Database TLS and pgvector

The API uses sslmode=require in AWS mode. After RDS is ready, connect through
a trusted administrative path and execute:

    CREATE EXTENSION IF NOT EXISTS vector;
    SELECT extversion FROM pg_extension WHERE extname = 'vector';

RDS for PostgreSQL supports pgvector. The exact supported extension version
varies by PostgreSQL engine release; confirm the AWS extension matrix for the
chosen engine minor version and region before production rollout. Terraform
uses PostgreSQL 16.6 as an example baseline; update to an available supported
minor version during deployment review.

## Deployment and rollback

- Deploy immutable image tags; never overwrite latest in a production flow.
- The workflow registers new ECS task-definition revisions and updates each
  service. ECS retains prior revisions.
- Roll back with aws ecs update-service --cluster CLUSTER --service SERVICE
  --task-definition FAMILY:PREVIOUS_REVISION, then wait for service stability
  and verify health endpoints.
- Keep schema changes backward compatible across at least one app release.
  Back up before destructive migrations.
- RDS automated backups are configured for seven days. Test point-in-time
  restore into a separate instance before relying on recovery procedures.
- S3 versioning is enabled. Restore an earlier object version when needed.
- Configure Terraform state in a private, encrypted, versioned remote backend
  with locking before team use. This starter does not create a paid state
  bucket automatically. Terraform state contains sensitive infrastructure
  values and must be protected.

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
retention and access policies before any real healthcare deployment.
