# Terraform state and credential lifecycle

Nothing here is applied today; this documents the design that must be in
place before the first real `terraform apply`.

## Remote state (prepared, not activated)

`terraform/envs/prod/backend.tf.example` contains the S3 backend block,
commented out so local `init -backend=false` / `validate` keep working
with zero AWS access. The target design:

- **Storage:** dedicated S3 bucket, versioning enabled (state history and
  recovery from a bad write), default encryption with SSE-KMS.
- **Locking:** DynamoDB table (`LockID` partition key) so two applies
  cannot interleave; on Terraform >= 1.10 the S3 native lockfile
  (`use_lockfile = true`) is an equivalent alternative.
- **Access control:** Block Public Access on the bucket; bucket policy and
  KMS key policy allow only the Terraform execution role (assumed via OIDC
  from CI, never long-lived keys) plus break-glass admins. State reads are
  logged (CloudTrail data events on the bucket).
- **Bootstrap:** the bucket/table/key are created out-of-band (separate
  bootstrap stack or console) because the backend cannot create itself.

## State contains secrets — treat it as a secret

`sensitive = true` on variables (database master password, Redis AUTH
token) only redacts values from CLI output. **Terraform still stores them
in plaintext inside the state file**, along with every attribute of every
resource. Consequences:

- Anyone with state read access effectively has the RDS master password
  and the Redis token. State access = credential access.
- Never commit state, never paste it into tickets/chat, never store it on
  a laptop longer than an apply requires.
- Encryption at rest (SSE-KMS) protects against bucket-level exposure,
  not against an authorized-but-overprivileged reader; IAM scoping is the
  real control.

## Credential lifecycle strategy

- Passwords/tokens are generated outside Terraform (Secrets Manager) and
  injected at apply time via `TF_VAR_*` from the CI secret store; they are
  never committed (`.gitignore` + gitleaks in CI enforce this).
- Rotation: rotate in Secrets Manager, re-apply with the new value
  (RDS/ElastiCache update in place), then roll pods so the app picks up
  the new Secret synced by External Secrets Operator. Old state versions
  still contain the old value — another reason state versioning access is
  restricted and old versions are lifecycle-expired.
- Preferred end state: RDS managed master password
  (`manage_master_user_password`) and IAM database authentication remove
  the static password from state entirely; ElastiCache AUTH token remains
  the residual secret to protect.
