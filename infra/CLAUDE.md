# Infrastructure (CloudFormation)

Plain CloudFormation YAML, deployed from the local AWS CLI (D-16). No CDK, SAM or Terraform.
CI/CD is deferred.

## Rules

1. **Every AWS resource is created by a template in `infra/templates/`**, one stack per area.
   No console clicks, no ad-hoc `aws ... create-*` / `put-*` calls. Missing resource: add it
   to a template.
2. **Lint every template with `cfn-lint`** before deploying.
3. **Show the change set (`--no-execute-changeset`) and get the human's go-ahead** before
   executing it. Never execute a change set the human has not seen.
4. **Least privilege per role.** Only `extract` and `compare` roles get Bedrock actions
   (`bedrock:InvokeModel*`, `bedrock-mantle:CreateInference`); only the state machine role can
   start Textract jobs. `collect_text` may only call `textract:GetDocumentAnalysis` to page
   through results. `backend/tests/test_templates.py` asserts this.
5. **Encryption and access:** KMS on buckets and table, block public access, versioning,
   PITR on DynamoDB. Retention is open (O-9): no lifecycle expiry until it is answered.
6. **API Gateway:** dev uses an HTTP API with **no authorizer** (Prabesh, 2026-11-30). Okta
   (D-05a) and the authorizer type (D-15, O-3, O-12) must be added before any shared or
   real-data environment.

## Commands

```
make cfn-lint                        # cfn-lint on every template (also part of make check)
./infra/deploy.sh <stack> <env>      # lint + package + create change set; never executes it
aws cloudformation execute-change-set --change-set-name <arn>   # human only, after review
```

Deploy order: `bootstrap`, `storage`, `pipeline`, `api`. Region and per-stack parameters come
from `infra/params/<env>.json`. Dev is in **us-east-2**: the account's SCP denies the services
we use in us-east-1 and us-west-2.

`deploy.sh` wraps:

```
aws cloudformation package --template-file infra/templates/<stack>.yaml \
  --s3-bucket <artifacts-bucket> --output-template-file infra/build/<stack>.packaged.yaml
aws cloudformation deploy --template-file infra/build/<stack>.packaged.yaml \
  --stack-name soc-<env>-<stack> --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides Env=<env> --no-execute-changeset
```

## Layout

```
infra/
  templates/
    bootstrap.yaml    Artifacts bucket for packaged Lambda code
    storage.yaml      KMS key, reports bucket, DynamoDB table
    pipeline.yaml     Step Lambdas, state machine, EventBridge rule, IAM roles
    api.yaml          API Lambda, API Gateway, authorizer
    frontend.yaml     SPA bucket, CloudFront (SPA built in FrontendSO, D-27; T-32, not yet)
  state_machine.asl.json
  params/dev.json     Region and parameter values per stack
  deploy.sh
  build/              Packaged templates (git-ignored)
```
