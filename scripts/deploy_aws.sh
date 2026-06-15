#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PACKAGE_DIR="${PROJECT_ROOT}/build/lambda-package"
ZIP_PATH="${PROJECT_ROOT}/build/ai-news-digestor.zip"
if [[ -x "${PROJECT_ROOT}/.venv/bin/python" ]]; then
  PYTHON_BIN="${PROJECT_ROOT}/.venv/bin/python"
else
  PYTHON_BIN="python3"
fi
FUNCTION_NAME="${FUNCTION_NAME:-ai-news-digestor}"
ROLE_NAME="${ROLE_NAME:-ai-news-digestor-lambda-role}"
POLICY_NAME="${POLICY_NAME:-ai-news-digestor-lambda-policy}"
RULE_NAME="${RULE_NAME:-ai-news-digestor-daily-rule}"
REGION="${AWS_REGION:-us-west-2}"
LAMBDA_ARCH="${LAMBDA_ARCH:-arm64}"
WHEEL_PLATFORM="${WHEEL_PLATFORM:-manylinux2014_aarch64}"
SCHEDULE_EXPRESSION="${SCHEDULE_EXPRESSION:-cron(0 14 * * ? *)}"
SEND_EMAIL_VALUE="${SEND_EMAIL:-true}"

if [[ -z "${EMAIL_SENDER:-}" || -z "${EMAIL_RECIPIENT:-}" ]]; then
  echo "EMAIL_SENDER and EMAIL_RECIPIENT are required."
  exit 1
fi

if [[ -z "${GEMINI_API_KEY:-}" ]]; then
  echo "GEMINI_API_KEY is required."
  exit 1
fi

mkdir -p "${PROJECT_ROOT}/build"
rm -rf "${PACKAGE_DIR}" "${ZIP_PATH}"
mkdir -p "${PACKAGE_DIR}"
REQ_BIN="${PROJECT_ROOT}/build/requirements.lambda.binary.txt"
grep -v '^feedparser' "${PROJECT_ROOT}/requirements.lambda.txt" > "${REQ_BIN}"

"${PYTHON_BIN}" -m pip install --upgrade pip >/dev/null
"${PYTHON_BIN}" -m pip install \
  --platform "${WHEEL_PLATFORM}" \
  --implementation cp \
  --python-version 3.12 \
  --only-binary=:all: \
  --upgrade \
  -r "${REQ_BIN}" \
  -t "${PACKAGE_DIR}"
"${PYTHON_BIN}" -m pip install \
  --platform "${WHEEL_PLATFORM}" \
  --implementation cp \
  --python-version 3.12 \
  --only-binary=:all: \
  --upgrade \
  --no-deps \
  "feedparser==6.0.12" \
  -t "${PACKAGE_DIR}"
"${PYTHON_BIN}" -m pip install \
  --upgrade \
  "sgmllib3k==1.0.0" \
  -t "${PACKAGE_DIR}"

cp -R "${PROJECT_ROOT}/src/news_digest" "${PACKAGE_DIR}/news_digest"
cp -R "${PROJECT_ROOT}/../shared/src/shared" "${PACKAGE_DIR}/shared"
cp "${PROJECT_ROOT}/feeds.yaml" "${PACKAGE_DIR}/feeds.yaml"
if [[ -f "${PROJECT_ROOT}/city_feeds_sihui.yaml" ]]; then
  cp "${PROJECT_ROOT}/city_feeds_sihui.yaml" "${PACKAGE_DIR}/city_feeds_sihui.yaml"
fi
if [[ -f "${PROJECT_ROOT}/city_feeds_guangzhou.yaml" ]]; then
  cp "${PROJECT_ROOT}/city_feeds_guangzhou.yaml" "${PACKAGE_DIR}/city_feeds_guangzhou.yaml"
fi
if [[ -f "${PROJECT_ROOT}/city_feeds_hongkong_ttps.yaml" ]]; then
  cp "${PROJECT_ROOT}/city_feeds_hongkong_ttps.yaml" "${PACKAGE_DIR}/city_feeds_hongkong_ttps.yaml"
fi

(
  cd "${PACKAGE_DIR}"
  zip -qr "${ZIP_PATH}" .
)

ASSUME_ROLE_DOC='{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {"Service": "lambda.amazonaws.com"},
      "Action": "sts:AssumeRole"
    }
  ]
}'

if ! aws iam get-role --role-name "${ROLE_NAME}" >/dev/null 2>&1; then
  aws iam create-role \
    --role-name "${ROLE_NAME}" \
    --assume-role-policy-document "${ASSUME_ROLE_DOC}" >/dev/null
fi

ROLE_ARN="$(aws iam get-role --role-name "${ROLE_NAME}" --query 'Role.Arn' --output text)"

aws iam attach-role-policy \
  --role-name "${ROLE_NAME}" \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole >/dev/null

POLICY_DOC="$(cat <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "SesSendEmail",
      "Effect": "Allow",
      "Action": ["ses:SendEmail", "ses:SendRawEmail"],
      "Resource": "*"
    },
    {
      "Sid": "S3DigestWrite",
      "Effect": "Allow",
      "Action": ["s3:PutObject"],
      "Resource": "arn:aws:s3:::${DIGEST_S3_BUCKET:-dummy-bucket}/ai-news-digest/*"
    }
  ]
}
EOF
)"

if aws iam get-policy --policy-arn "arn:aws:iam::$(aws sts get-caller-identity --query Account --output text):policy/${POLICY_NAME}" >/dev/null 2>&1; then
  POLICY_ARN="arn:aws:iam::$(aws sts get-caller-identity --query Account --output text):policy/${POLICY_NAME}"
else
  POLICY_ARN="$(aws iam create-policy --policy-name "${POLICY_NAME}" --policy-document "${POLICY_DOC}" --query 'Policy.Arn' --output text)"
fi

aws iam attach-role-policy --role-name "${ROLE_NAME}" --policy-arn "${POLICY_ARN}" >/dev/null || true

if aws lambda get-function --function-name "${FUNCTION_NAME}" >/dev/null 2>&1; then
  aws lambda update-function-code \
    --function-name "${FUNCTION_NAME}" \
    --zip-file "fileb://${ZIP_PATH}" >/dev/null
else
  aws lambda create-function \
    --function-name "${FUNCTION_NAME}" \
    --runtime python3.12 \
    --handler news_digest.lambda_handler.handler \
    --architectures "${LAMBDA_ARCH}" \
    --memory-size 768 \
    --timeout 300 \
    --role "${ROLE_ARN}" \
    --zip-file "fileb://${ZIP_PATH}" >/dev/null
fi

aws lambda update-function-configuration \
  --function-name "${FUNCTION_NAME}" \
  --memory-size 768 \
  --timeout 300 \
  --environment "Variables={GEMINI_API_KEY=${GEMINI_API_KEY},GEMINI_MODEL=${GEMINI_MODEL:-gemini-2.5-flash},RSS_FEEDS_FILE=feeds.yaml,EMAIL_SENDER=${EMAIL_SENDER},EMAIL_RECIPIENT=${EMAIL_RECIPIENT},DIGEST_S3_BUCKET=${DIGEST_S3_BUCKET:-},SEND_EMAIL=${SEND_EMAIL_VALUE},LOG_LEVEL=INFO,OUTPUT_DIR=/tmp/ai-news-digest,REQUEST_TIMEOUT_SECONDS=${REQUEST_TIMEOUT_SECONDS:-20},MAX_ARTICLES_PER_FEED=${MAX_ARTICLES_PER_FEED:-8},CITY_SECTION_ENABLED=${CITY_SECTION_ENABLED:-false},CITY_FEEDS_FILE=${CITY_FEEDS_FILE:-city_feeds_sihui.yaml},CITY_NAME_CN=${CITY_NAME_CN:-四会（肇庆）},CITY_MAX_STORIES=${CITY_MAX_STORIES:-6},HONG_KONG_TTP_SECTION_ENABLED=${HONG_KONG_TTP_SECTION_ENABLED:-false},HONG_KONG_TTP_FEEDS_FILE=${HONG_KONG_TTP_FEEDS_FILE:-city_feeds_hongkong_ttps.yaml},GUANGZHOU_SECTION_ENABLED=${GUANGZHOU_SECTION_ENABLED:-false},GUANGZHOU_FEEDS_FILE=${GUANGZHOU_FEEDS_FILE:-city_feeds_guangzhou.yaml}}" >/dev/null

RULE_ARN="$(aws events put-rule \
  --name "${RULE_NAME}" \
  --schedule-expression "${SCHEDULE_EXPRESSION}" \
  --state ENABLED \
  --query 'RuleArn' \
  --output text)"

aws events put-targets \
  --rule "${RULE_NAME}" \
  --targets "Id"="1","Arn"="$(aws lambda get-function --function-name "${FUNCTION_NAME}" --query 'Configuration.FunctionArn' --output text)" >/dev/null

aws lambda add-permission \
  --function-name "${FUNCTION_NAME}" \
  --statement-id "${RULE_NAME}-invoke" \
  --action 'lambda:InvokeFunction' \
  --principal events.amazonaws.com \
  --source-arn "${RULE_ARN}" >/dev/null || true

echo "Deployment complete:"
echo "  Function: ${FUNCTION_NAME}"
echo "  Rule: ${RULE_NAME}"
echo "  Region: ${REGION}"
