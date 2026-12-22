#!/usr/bin/env bash
# =============================================================================
# Deploy the Sea Level Dashboard to AWS (il-central-1).
#
#   scripts/deploy.sh <env> <config-file>      e.g. scripts/deploy.sh prod infra/params.prod.env
#
# Steps: build + push backend image → CloudFront WAF (us-east-1) → sam deploy → run migrations → build + upload frontend
#        → CloudFront invalidation → smoke test.
# Needs: aws CLI v2, sam CLI, docker, node 18+, jq. Credentials via SSO/OIDC (no static keys).
# =============================================================================
set -euo pipefail

ENV="${1:?usage: deploy.sh <dev|stg|prod> <params-file>}"
case "$ENV" in dev|stg|prod) ;; *) echo "env must be dev, stg or prod"; exit 2 ;; esac
PARAMS_FILE="${2:?params file, see infra/params.example.env}"
# shellcheck disable=SC1090
source "$PARAMS_FILE"

REGION="${AWS_REGION:-il-central-1}"
STACK="sealevel-${ENV}"
REPO="sealevel-backend"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
TAG="$(git -C "$ROOT" rev-parse --short HEAD)$(git -C "$ROOT" diff --quiet || echo -dirty)"
IMAGE="${ACCOUNT}.dkr.ecr.${REGION}.amazonaws.com/${REPO}:${TAG}"

echo "▶ ${STACK} in ${REGION} (account ${ACCOUNT}), image ${TAG}"
if [ "$ENV" = "prod" ] && [[ "$TAG" == *-dirty ]]; then
  echo "✖ refusing to deploy uncommitted changes to prod"; exit 1
fi

# --- 1. Backend image --------------------------------------------------------
aws ecr describe-repositories --repository-names "$REPO" --region "$REGION" >/dev/null 2>&1 || \
  aws ecr create-repository --repository-name "$REPO" --region "$REGION" \
      --image-scanning-configuration scanOnPush=true --image-tag-mutability IMMUTABLE >/dev/null
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${ACCOUNT}.dkr.ecr.${REGION}.amazonaws.com"
if ! aws ecr describe-images --repository-name "$REPO" --image-ids imageTag="$TAG" --region "$REGION" >/dev/null 2>&1; then
  docker build --platform linux/amd64 --provenance=false -f "$ROOT/backend/Dockerfile.lambda" -t "$IMAGE" "$ROOT/backend"
  docker push "$IMAGE"
fi

# --- 2. Infrastructure -------------------------------------------------------
# The origin-verify token is generated once and kept in SSM so redeploys don't rotate it.
TOKEN_PARAM="/sealevel/${ENV}/origin-verify-token"
ORIGIN_TOKEN="$(aws ssm get-parameter --name "$TOKEN_PARAM" --with-decryption --query Parameter.Value --output text --region "$REGION" 2>/dev/null || true)"
if [ -z "$ORIGIN_TOKEN" ]; then
  ORIGIN_TOKEN="$(openssl rand -hex 32)"
  aws ssm put-parameter --name "$TOKEN_PARAM" --type SecureString --value "$ORIGIN_TOKEN" --region "$REGION" >/dev/null
fi

# CloudFront WAF ("AWS WAF - Request Filtering") must live in us-east-1.
aws cloudformation deploy --template-file "$ROOT/infra/cloudfront-waf.yaml" --stack-name "${STACK}-cloudfront-waf" \
  --region us-east-1 --parameter-overrides Env="$ENV" --no-fail-on-empty-changeset \
  --tags Project=sealevel "Env=${ENV}" Owner=mapi-geodesy ManagedBy=cloudformation
CF_WAF_ARN="$(aws cloudformation describe-stacks --stack-name "${STACK}-cloudfront-waf" --region us-east-1 \
  --query "Stacks[0].Outputs[?OutputKey=='WebAclArn'].OutputValue" --output text)"

# Build --parameter-overrides as a bash array.
# Each element is Key="value" — SAM CLI's parser splits on spaces within each
# argument, so quoting the value side prevents "rate(5 minutes)" from becoming
# two tokens. Empty values are omitted so the template default applies instead
# of SAM receiving "Key=" which it rejects as malformed.
SAM_OVERRIDES=()
_param() {
  local key="$1" val="$2"
  if [ -z "$val" ]; then
    echo "  (using template default for ${key})" >&2
  else
    SAM_OVERRIDES+=("${key}=\"${val}\"")
  fi
}

SAM_OVERRIDES+=("Env=\"${ENV}\"")
SAM_OVERRIDES+=("ImageUri=\"${IMAGE}\"")
_param VpcId              "${VPC_ID}"
_param PrivateSubnetIds   "${PRIVATE_SUBNET_IDS}"
_param OnPremCidr         "${ONPREM_CIDR}"
_param OnPremDbPort       "${ONPREM_DB_PORT:-5432}"
_param OnPremSecretArn    "${ONPREM_SECRET_ARN}"
_param GoogleClientId     "${GOOGLE_CLIENT_ID}"
_param GoogleClientSecretName "${GOOGLE_CLIENT_SECRET_NAME}"
_param CognitoDomainPrefix    "${COGNITO_DOMAIN_PREFIX}"
_param AdminEmails        "${ADMIN_EMAILS}"
_param AllowedUsers       "${ALLOWED_USERS:-}"
_param SignUpMode         "${SIGNUP_MODE:-open}"
_param ForecastMaxHours   "${FORECAST_MAX_HOURS:-72}"
_param BillingSecretArn   "${BILLING_SECRET_ARN:-}"
_param AlarmEmail         "${ALARM_EMAIL}"
SAM_OVERRIDES+=("OriginVerifyToken=\"${ORIGIN_TOKEN}\"")
SAM_OVERRIDES+=("CloudFrontWebAclArn=\"${CF_WAF_ARN}\"")
_param SyncSchedule       "${SYNC_SCHEDULE:-rate(1 minute)}"
_param SyncStartDate      "${SYNC_START_DATE:-2020-01-01}"
_param AuroraMinACU       "${AURORA_MIN_ACU:-}"
_param AuroraMaxACU       "${AURORA_MAX_ACU:-4}"
_param ExtraCallbackUrls  "${EXTRA_CALLBACK_URLS:-http://localhost:30887/auth/callback}"
_param ExtraLogoutUrls    "${EXTRA_LOGOUT_URLS:-http://localhost:30887/}"
_param CustomDomain       "${CUSTOM_DOMAIN:-}"
_param AcmCertificateArn  "${ACM_CERTIFICATE_ARN:-}"
_param CreateVpcEndpoints "${CREATE_VPC_ENDPOINTS:-true}"
_param PrivateRouteTableIds "${PRIVATE_ROUTE_TABLE_IDS:-}"
_param SyncEnabled        "${SYNC_ENABLED:-true}"
_param LogRetentionDays   "${LOG_RETENTION_DAYS:-90}"
_param IngestCaParameterName "${INGEST_CA_PARAMETER:-}"
_param IngestClientCommonName "${INGEST_CLIENT_CN:-}"
_param IngestAllowedCidrs "${INGEST_ALLOWED_CIDRS:-}"
_param IngestAlarmEnabled "${INGEST_ALARM_ENABLED:-false}"
_param OnPremPullEnabled  "${ONPREM_PULL_ENABLED:-false}"
_param CalibrationReadOnly "${CALIBRATION_READONLY:-true}"
_param OnPremApiUrl       "${ONPREM_API_URL:-}"
_param OnPremApiCidr      "${ONPREM_API_CIDR:-}"
_param OnPremApiPort      "${ONPREM_API_PORT:-}"
# prod: canary (10% for 5 min, automatic rollback on the function alarm); dev/stg: all at once
if [ "$ENV" = "prod" ]; then _param DeploymentType "${DEPLOYMENT_TYPE:-Canary10Percent5Minutes}"; else _param DeploymentType "${DEPLOYMENT_TYPE:-AllAtOnce}"; fi
# Cost allocation tags, propagated by CloudFormation to every resource that supports tags
STACK_TAGS=(Project=sealevel "Env=${ENV}" Owner=mapi-geodesy ManagedBy=sam)

sam deploy --template-file "$ROOT/infra/template.yaml" --stack-name "$STACK" --region "$REGION" \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND --no-fail-on-empty-changeset --resolve-s3 \
  --image-repository "${IMAGE%:*}" \
  --tags "${STACK_TAGS[@]}" \
  --parameter-overrides "${SAM_OVERRIDES[@]}"

out() { aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" \
          --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }

# --- 3. Database migrations + least-privilege users --------------------------
echo "▶ migrations"
aws lambda invoke --function-name "$(out MigrateFunctionName)" --region "$REGION" \
  --cli-read-timeout 310 /tmp/migrate.json >/dev/null
cat /tmp/migrate.json; echo
grep -q '"applied"' /tmp/migrate.json || { echo "✖ migrations failed"; exit 1; }

# --- 4. Frontend ---------------------------------------------------------------
echo "▶ frontend"
(
  cd "$ROOT/frontend"
  npm ci --no-audit --no-fund
  REACT_APP_API_URL="" \
  REACT_APP_AUTH_MODE=cognito \
  REACT_APP_COGNITO_DOMAIN="$(out CognitoDomain)" \
  REACT_APP_COGNITO_CLIENT_ID="$(out UserPoolClientId)" \
  REACT_APP_UPGRADE_URL="${UPGRADE_URL:-}" \
  CI=false GENERATE_SOURCEMAP=false npm run build
)
BUCKET="$(out FrontendBucketName)"
# Hashed assets: cache forever. index.html / service worker / manifest: always revalidate.
aws s3 sync "$ROOT/frontend/build" "s3://$BUCKET" --delete --region "$REGION" \
  --exclude index.html --exclude service-worker.js --exclude manifest.json \
  --cache-control "public, max-age=31536000, immutable"
for f in index.html service-worker.js manifest.json; do
  [ -f "$ROOT/frontend/build/$f" ] && aws s3 cp "$ROOT/frontend/build/$f" "s3://$BUCKET/$f" --region "$REGION" \
    --cache-control "no-cache"
done
aws cloudfront create-invalidation --distribution-id "$(out DistributionId)" --paths "/index.html" "/" >/dev/null

# --- 5. Smoke test -----------------------------------------------------------
# 5a. Call the API Lambda directly (AWS API, not the internet). The Landing Zone's Firewall Manager WAF
#     on CloudFront only admits allow-listed IPs, so a GitHub runner cannot reach the public URL.
echo "> smoke test: API Lambda $(out ApiFunctionName)"
cat > /tmp/health-event.json <<'JSON'
{"resource":"/{proxy+}","path":"/api/health","httpMethod":"GET","headers":{"Host":"smoke-test"},
 "multiValueHeaders":{"Host":["smoke-test"]},"queryStringParameters":null,"multiValueQueryStringParameters":null,
 "pathParameters":{"proxy":"api/health"},"requestContext":{"resourcePath":"/{proxy+}","httpMethod":"GET",
 "path":"/prod/api/health","stage":"prod","requestId":"smoke-test","identity":{"sourceIp":"127.0.0.1"}},
 "body":null,"isBase64Encoded":false}
JSON
aws lambda invoke --function-name "$(out ApiFunctionName)" --region "$REGION" --cli-binary-format raw-in-base64-out \
  --payload file:///tmp/health-event.json /tmp/health.json >/dev/null
jq -r '.body // .' /tmp/health.json; echo
jq -e '.statusCode == 200' /tmp/health.json >/dev/null || { echo "ERROR: /api/health via Lambda failed"; exit 1; }
[ "$(jq -r '.body | fromjson | .database' /tmp/health.json)" = "ok" ] || echo "WARNING: API is up but the database check is not ok"

# 5b. Public URL through CloudFront. A WAF block page (403 "Request blocked") means this runner's IP
#     is not allow-listed: warn and skip. Anything else that is not the expected answer fails the deploy.
SITE="https://$(out CloudFrontDomainName)"   # works before the custom domain's DNS is in place
echo "> smoke test: ${SITE}"
code="$(curl -s -o /tmp/site-health.out -w '%{http_code}' "${SITE}/api/health")"
if [ "$code" = "200" ]; then
  code="$(curl -s -o /dev/null -w '%{http_code}' "${SITE}/api/stations")"
  [ "$code" = "401" ] || { echo "ERROR: /api/stations should require sign-in, got ${code}"; exit 1; }
elif [ "$code" = "403" ] && grep -q "Request blocked" /tmp/site-health.out; then
  echo "WARNING: the CloudFront WAF blocks this runner's IP (Landing Zone allow-list) - public URL checks skipped"
else
  echo "ERROR: ${SITE}/api/health returned ${code}"; exit 1
fi
echo "✔ deployed: $(out SiteUrl)  (CloudFront: ${SITE})"
echo "  Google OAuth redirect URI: $(out GoogleRedirectUri)"
