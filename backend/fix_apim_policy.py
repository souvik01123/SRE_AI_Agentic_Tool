#!/usr/bin/env python3
import subprocess, json, sys
POLICY = '<policies><inbound><base /></inbound><backend><forward-request timeout="600" buffer-response="false" fail-on-error-status-code="true" /></backend><outbound><base /></outbound><on-error><base /></on-error></policies>'
URL = 'https://management.azure.com/subscriptions/5c49571e-1c88-489c-b525-b25a17cb6628/resourceGroups/rg-infrastructure-mumbai-prod/providers/Microsoft.ApiManagement/service/apim-sre-assistant-prod/policies/policy?api-version=2023-03-01-preview'
body = json.dumps({'properties': {'value': POLICY, 'format': 'xml'}})
r = subprocess.run(['az','rest','--method','PUT','--url',URL,'--body',body,'--only-show-errors'], capture_output=True, text=True)
if r.returncode == 0:
    print('[apim-policy] SUCCESS: buffer-response=false applied')
else:
    print('[apim-policy] WARN:', r.stderr[:300], file=sys.stderr)
    print('[apim-policy] Fix manually: APIM portal > All APIs > </> Policy > backend section')
    sys.exit(0)
