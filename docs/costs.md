# AWS cost controls and development alternatives

AWS is optional. Local Docker Compose, PostgreSQL/pgvector, FastAPI, Streamlit,
pytest and local Ollama can run without AWS charges (apart from hardware,
electricity and internet access).

## Main AWS cost drivers

| Service | Cost driver | Cost-control approach |
|---|---|---|
| ECS Fargate | vCPU and memory while tasks run | Desired count zero until deployment; keep dev count at one; stop/delete when idle |
| Application Load Balancer | Load-balancer hours and capacity units | Avoid leaving it running when the environment is not in use |
| RDS PostgreSQL | Instance hours, storage, I/O, backups | Small burstable instance for experiments; stop/delete when not needed; snapshot first |
| NAT Gateway | Gateway hours and data processed | Significant fixed cost; do not enable casually for a small demo |
| S3 | Storage, requests and data transfer | Lifecycle policies, small test files, avoid repeated downloads |
| ECR | Image storage and transfer | Retain a small number of immutable release tags; expire old images |
| CloudWatch | Ingestion, storage, metrics and alarms | Short dev log retention; never log request payloads or patient data |
| Secrets Manager | Secret storage and API calls | Keep one scoped database secret and rotate deliberately |

Exact prices vary by region, runtime, usage and date. Do not treat AWS Free
Tier or promotional credits as a guarantee of permanently free deployment.
Use the AWS Pricing Calculator for ap-south-1 (or the selected region) before
terraform apply; include ALB, RDS, Fargate, NAT, storage, backups, CloudWatch,
ECR and data transfer.

## Low-cost development modes

1. Recommended now: local Docker Compose with PostgreSQL/pgvector and Ollama.
   No cloud resources are required.
2. Cloud integration test: deploy briefly only after budget alerts and a
   reviewed Terraform plan. Destroy the stack after testing if data need not
   be retained.
3. Always-on demo: expect ongoing Fargate, ALB and RDS costs. A small instance
   does not mean zero cost. A LAN demo can run on a local machine instead.

## Safe shutdown

- Scale ECS services to zero or destroy the environment when not in use.
- RDS stop is temporary and may automatically restart after the provider's
  maximum stop window; snapshots and deletion have separate storage costs.
- Preserve required RDS snapshots and S3 objects before destroy.
- Review terraform plan -destroy carefully. Do not destroy production data.

## Budget guardrails

Create an AWS Budget and billing alerts before first deployment. Apply least
privilege, use a dedicated development account if available, and check Cost
Explorer after every test deployment. Terraform does not create budgets because
thresholds and notification email addresses are account-specific.
