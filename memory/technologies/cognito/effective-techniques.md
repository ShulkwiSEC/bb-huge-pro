# Cognito — Effective Techniques

## SRP authentication with pycognito
`pycognito` handles the full SRP flow. Supply pool region, pool ID, client ID, username,
and password. Returns ACCESS_TOKEN, ID_TOKEN, REFRESH_TOKEN. No client secret needed if
the app client has none configured (check JS bundle for `clientId` without `clientSecret`).

## JS bundle Cognito config extraction
Production JS bundles frequently contain ALL Cognito config: user pool IDs, client IDs,
identity pool IDs, SSO client IDs, and sometimes even dev/staging pool configs. Search
for `userPoolId`, `clientId`, `identityPoolId`, `CognitoIdentityCredentials`.

## Identity Pool credential retrieval
```python
import boto3
client = boto3.client('cognito-identity', region_name='eu-central-1')
identity_id = client.get_id(IdentityPoolId='...', Logins={'cognito-idp.REGION.amazonaws.com/POOL_ID': id_token})['IdentityId']
creds = client.get_credentials_for_identity(IdentityId=identity_id, Logins={...})['Credentials']
```
Always test unauthenticated access too (no Logins dict) — some pools allow it.
