# Cognito — Dead Ends

## Identity Pool → IAM credential escalation
Cognito Identity Pools issue temporary AWS credentials to authenticated users.
Tested all major AWS services (S3, DynamoDB, Lambda, CloudWatch Logs, Secrets Manager,
SSM, KMS, SQS, IAM, SES, SNS, API Gateway) against FlowFact's `CognitoAuthRole-production`
in account `753794270368`. All AccessDenied. S3 buckets exist (ff-production, ff-staging,
ff-export, ff-documents, ff-backups, ff-logs, ff-data, ff-temp, flowfact-export, ff-uploads)
but GetObject denied even with identity-scoped key prefixes. Well-locked-down IAM policy.

**Tell:** If `sts:GetCallerIdentity` returns a role named `CognitoAuthRole-*` or similar
generic role, it's likely a minimal-privilege role. Still worth a quick S3 list/get check,
but don't spend more than 10 minutes.

## CUSTOM_AUTH challenge bypass
FlowFact Cognito has CUSTOM_AUTH enabled on all production client IDs. The `admin` user
exists and returns CUSTOM_CHALLENGE, but challenge responses are properly validated
server-side (DefineAuthChallenge Lambda). Cannot bypass by answering empty/wrong challenges.

## Self-registration without company binding
Cognito pools often allow `SignUp` even when the app requires an invitation. FlowFact
accepts Cognito signup and issues tokens, but ALL downstream microservices reject requests
because the Cognito user lacks a FlowFact company record. Self-registered users are
effectively useless without the company-binding step (which requires API Gateway auth on
`/public/registration/start`).
