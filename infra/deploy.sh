#!/usr/bin/env bash
# Package and create a change set for one stack. Never executes it (infra/CLAUDE.md rule 3).
#
#   ./infra/deploy.sh <stack> <env>      e.g. ./infra/deploy.sh storage dev
#   EXECUTE=1 ./infra/deploy.sh <stack> <env>   human only: also execute and wait
#
# Stacks, in deploy order: bootstrap, storage, pipeline, api.
# After reviewing the change set it prints, a human executes it:
#   aws cloudformation execute-change-set --change-set-name <arn>
set -euo pipefail

STACK="${1:?usage: deploy.sh <stack> <env>}"
ENV="${2:?usage: deploy.sh <stack> <env>}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TEMPLATE="$ROOT/infra/templates/$STACK.yaml"
PARAMS="$ROOT/infra/params/$ENV.json"
BUILD="$ROOT/infra/build"
STACK_NAME="soc-$ENV-$STACK"

[[ -f "$TEMPLATE" ]] || { echo "No template $TEMPLATE" >&2; exit 1; }
[[ -f "$PARAMS" ]] || { echo "No params file $PARAMS" >&2; exit 1; }

# Region comes from the params file so every stack of an env lands in the same region.
AWS_REGION="$(jq -r '.region // empty' "$PARAMS")"
[[ -n "$AWS_REGION" ]] || { echo "Set .region in $PARAMS" >&2; exit 1; }
export AWS_REGION AWS_DEFAULT_REGION="$AWS_REGION"

echo "== Account $(aws sts get-caller-identity --query Account --output text), region $AWS_REGION"
echo "== cfn-lint $STACK"
cfn-lint "$TEMPLATE"

# Parameter overrides: Env plus every non-comment key under .<stack> in the params file.
# (while-read loop, not mapfile: macOS ships bash 3.2.)
OVERRIDES=("Env=$ENV")
while IFS= read -r kv; do OVERRIDES+=("$kv"); done < <(jq -r --arg s "$STACK" \
  '.[$s] // {} | to_entries[] | select(.key | startswith("_") | not) | "\(.key)=\(.value)"' "$PARAMS")
for kv in "${OVERRIDES[@]}"; do
  [[ "$kv" == *= ]] && { echo "Parameter ${kv%=} is empty in $PARAMS" >&2; exit 1; }
done

mkdir -p "$BUILD"
if [[ "$STACK" == "bootstrap" ]]; then
  # The artifacts bucket does not exist yet, so nothing to package.
  DEPLOY_TEMPLATE="$TEMPLATE"
else
  ARTIFACTS="$(aws cloudformation describe-stacks --stack-name "soc-$ENV-bootstrap" \
    --query "Stacks[0].Outputs[?OutputKey=='ArtifactsBucketName'].OutputValue" --output text)"
  # Stage Lambda code (handlers, soc, prompts) plus runtime dependencies from uv.lock, built
  # for the Lambda platform (arm64, Python 3.13; see Architectures and LambdaRuntime).
  rm -rf "$BUILD/lambda" && mkdir -p "$BUILD/lambda"
  cp -R "$ROOT/backend/handlers" "$ROOT/backend/soc" "$ROOT/backend/prompts" "$BUILD/lambda/"
  (cd "$ROOT/backend" && uv export --frozen --no-dev --no-hashes --no-emit-project \
    -o "$BUILD/requirements.txt" -q)
  uv pip install -q -r "$BUILD/requirements.txt" --target "$BUILD/lambda" \
    --python-platform aarch64-manylinux2014 --python-version 3.13 --only-binary :all:
  find "$BUILD/lambda" -name "__pycache__" -type d -prune -exec rm -rf {} +
  DEPLOY_TEMPLATE="$BUILD/$STACK.packaged.yaml"
  echo "== package $STACK -> s3://$ARTIFACTS"
  aws cloudformation package --template-file "$TEMPLATE" --s3-bucket "$ARTIFACTS" \
    --s3-prefix "$STACK" --output-template-file "$DEPLOY_TEMPLATE"
fi

echo "== create change set for $STACK_NAME (not executed)"
aws cloudformation deploy --template-file "$DEPLOY_TEMPLATE" --stack-name "$STACK_NAME" \
  --capabilities CAPABILITY_NAMED_IAM --no-execute-changeset --no-fail-on-empty-changeset \
  --tags Project=soc-review "Env=$ENV" \
  --parameter-overrides "${OVERRIDES[@]}"

echo "== change set:"
CS="$(aws cloudformation list-change-sets --stack-name "$STACK_NAME" \
  --query "reverse(sort_by(Summaries,&CreationTime))[0].ChangeSetId" --output text)"
aws cloudformation describe-change-set --change-set-name "$CS" \
  --query "Changes[].ResourceChange.[Action,LogicalResourceId,ResourceType,Replacement]" --output table
if [[ "${EXECUTE:-0}" == "1" && "$CS" != "None" ]]; then
  STATUS="$(aws cloudformation describe-change-set --change-set-name "$CS" --query Status --output text)"
  if [[ "$STATUS" == "CREATE_COMPLETE" ]]; then
    TYPE="$(aws cloudformation describe-change-set --change-set-name "$CS" --query ChangeSetType --output text 2>/dev/null || echo UPDATE)"
    echo "== executing $CS"
    aws cloudformation execute-change-set --change-set-name "$CS"
    if [[ "$TYPE" == "CREATE" ]]; then
      aws cloudformation wait stack-create-complete --stack-name "$STACK_NAME"
    else
      aws cloudformation wait stack-update-complete --stack-name "$STACK_NAME"
    fi
    aws cloudformation describe-stacks --stack-name "$STACK_NAME" --query "Stacks[0].StackStatus" --output text
  else
    echo "== nothing to execute (change set status $STATUS)"
  fi
  exit 0
fi

echo
echo "Review it, then execute it yourself:"
echo "  aws cloudformation execute-change-set --region $AWS_REGION --change-set-name $CS"
echo "  aws cloudformation wait stack-update-complete --region $AWS_REGION --stack-name $STACK_NAME   # stack-create-complete for a new stack"
