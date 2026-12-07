# Copy to scripts/gcp/config.local.ps1 (git-ignored) and fill in. Read by scripts/gcp/config.ps1.
$env:SL_GCP_ACCOUNT = 'you@example.com'               # the gcloud account that operates the project
$env:SL_GCP_PROJECT = 'your-gcp-project'              # project ID
$env:SL_GCP_PROJECT_NUMBER = '000000000000'           # numeric project number (Cloud Run URLs, bucket)
$env:SL_GCP_REGION = 'asia-southeast1'
$env:SL_OAUTH_CLIENT_ID = 'xxxxxxxxxxxx-xxxxxxxx.apps.googleusercontent.com'  # Google sign-in client ID
$env:SL_ELT_TRUSTED_KEYS = 'owner-2026=<base64url public key>'  # ELT allowlist signer (public key only)
# Optional: the keys the seal approval authority (approve-seal) trusts; defaults to SL_ELT_TRUSTED_KEYS.
# $env:SL_APPROVER_TRUSTED_KEYS = 'owner-2026=<base64url public key>'
