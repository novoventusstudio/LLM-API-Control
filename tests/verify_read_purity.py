import time; time.sleep(2)
import urllib.request, json, os, hashlib

BASE = 'http://127.0.0.1:8000'
MODELS_PATH = 'models.json'

def get(path):
    with urllib.request.urlopen(BASE + path) as r:
        return r.status, json.loads(r.read().decode())

def post(path, payload):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(BASE + path, data=data, headers={'Content-Type':'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read().decode())
    except Exception as e:
        code = getattr(e, 'code', 'N/A')
        body = str(e)
        if hasattr(e, 'read'):
            raw = e.read().decode() or ''
            try: body = json.loads(raw)
            except: body = raw
        return code, body

def file_sig():
    st = os.stat(MODELS_PATH)
    with open(MODELS_PATH, 'rb') as f:
        h = hashlib.sha256(f.read()).hexdigest()
    return st.st_mtime_ns, h

# Initial state
s, b = get('/api/config')
print(f'1. GET /api/config: {s} | providers: {[(p["id"], p["models"]) for p in b["providers"]]}')

sig_before_reads = file_sig()
print(f'2. File sig before reads: mtime_ns={sig_before_reads[0]}, sha256={sig_before_reads[1][:16]}...')

# Multiple read requests
for i in range(5):
    s, b = get('/api/config')
    s, b = get('/v1/models')
    s, b = get('/health')
print(f'3. Made 5 rounds of reads (GET /api/config, /v1/models, /health x5)')

sig_after_reads = file_sig()
print(f'4. File sig after reads: mtime_ns={sig_after_reads[0]}, sha256={sig_after_reads[1][:16]}...')

reads_unchanged = (sig_before_reads == sig_after_reads)
print(f'5. Read purity: {"PASS" if reads_unchanged else "FAIL"} (file unchanged after reads)')

# Now a mutation
s, b = post('/api/providers', {
    'id': 10, 'name': 'test-provider', 'api_key': 'sk-test1234', 'base_url': 'https://test.example.com/v1',
    'models': ['gemini-3.1-flash-lite']
})
print(f'6. POST /api/providers (create): {s}')

sig_after_mutation = file_sig()
print(f'7. File sig after mutation: mtime_ns={sig_after_mutation[0]}, sha256={sig_after_mutation[1][:16]}...')

mutation_persisted = (sig_after_mutation != sig_after_reads)
print(f'8. Mutation persistence: {"PASS" if mutation_persisted else "FAIL"} (file changed after mutation)')

# Verify the mutation is in the file
s, b = get('/api/config')
print(f'9. Providers after mutation: {[(p["id"], p["name"]) for p in b["providers"]]}')
mutation_reflected = any(p['id'] == 10 for p in b['providers'])
print(f'10. Mutation reflected in reads: {"PASS" if mutation_reflected else "FAIL"}')

print()
if reads_unchanged and mutation_persisted and mutation_reflected:
    print('ALL READ-PURITY TESTS PASSED')
else:
    print('SOME TESTS FAILED')
