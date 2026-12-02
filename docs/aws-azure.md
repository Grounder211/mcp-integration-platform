# Future deployment: AWS / Azure (design only, nothing provisioned)

| Concern | AWS | Azure |
|---|---|---|
| Gateway + frontend containers | ECS Fargate behind ALB (or App Runner) | Container Apps |
| Image registry | ECR | ACR |
| Postgres | RDS PostgreSQL (read-only role for MCP) | Azure Database for PostgreSQL Flexible |
| Secrets (JWT key, OAuth tokens) | Secrets Manager / SSM | Key Vault + managed identity |
| Static frontend | S3 + CloudFront | Static Web Apps / Front Door |
| TLS / WAF / rate limit | ACM + AWS WAF | Front Door + WAF |
| Metrics / dashboards | Amazon Managed Prometheus + Managed Grafana | Azure Monitor managed Prometheus + Managed Grafana |
| Logs / audit | CloudWatch Logs -> S3 (object lock) | Log Analytics -> immutable blob |
| Identity | Cognito or OIDC IdP instead of seed users | Entra ID |

Notes: MCP stdio servers run as child processes in the gateway container (same task). Use task role / managed identity with least privilege; no long-lived keys. Switch `*_MODE=real` only after OAuth secrets sit in the secret manager. Cost is non-zero in the cloud; the local setup stays $0.
