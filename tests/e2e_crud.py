import time; time.sleep(2)
import urllib.request, json, os

BASE = 'http://127.0.0.1:8000'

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
            try:
                body = json.loads(raw)
            except Exception:
                body = raw
        return code, body

def put(path, payload):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(BASE + path, data=data, headers={'Content-Type':'application/json'}, method='PUT')
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read().decode())
    except Exception as e:
        code = getattr(e, 'code', 'N/A')
        body = str(e)
        if hasattr(e, 'read'):
            raw = e.read().decode() or ''
            try:
                body = json.loads(raw)
            except Exception:
                body = raw
        return code, body

def delete(path):
    req = urllib.request.Request(BASE + path, method='DELETE')
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read().decode())
    except Exception as e:
        code = getattr(e, 'code', 'N/A')
        body = str(e)
        if hasattr(e, 'read'):
            raw = e.read().decode() or ''
            try:
                body = json.loads(raw)
            except Exception:
                body = raw
        return code, body

print('=== Test 1: Auto-initialization ===')
s, body = get('/api/config')
print('GET /api/config:', s)
print(json.dumps(body, indent=2)[:500])
print()

print('=== Test 2: Create provider ===')
s, body = post('/api/providers', {
    'id': 10,
    'name': 'test-provider',
    'api_key': 'sk-test1234',
    'base_url': 'https://test.example.com/v1',
    'models': ['gemini-3.1-flash-lite']
})
print('POST /api/providers:', s)
print(json.dumps(body, indent=2)[:500])
print()

print('=== Test 3: Create duplicate (conflict) ===')
s, body = post('/api/providers', {
    'id': 10,
    'name': 'dup',
    'api_key': 'sk-dup',
    'base_url': 'https://dup.example.com/v1',
    'models': ['gemini-3.1-flash-lite']
})
detail = body.get('detail', body) if isinstance(body, dict) else body
print('POST duplicate:', s, detail)
print()

print('=== Test 4: Update provider ===')
s, body = put('/api/providers/10', {
    'name': 'updated-provider',
    'models': ['gemini-3.1-flash-lite', 'deepseek-4.1-flash']
})
print('PUT /api/providers/10:', s)
print(json.dumps(body, indent=2)[:500])
print()

print('=== Test 5: Set per-model priorities ===')
s, body = put('/api/model-priorities/gemini-3.1-flash-lite', {'order': [10, 1]})
print('PUT priorities gemini:', s, json.dumps(body))
s, body = put('/api/model-priorities/deepseek-4.1-flash', {'order': [1, 10]})
print('PUT priorities deepseek:', s, json.dumps(body))
print()

print('=== Test 6: Verify priorities persisted ===')
s, body = get('/api/config')
print('GET /api/config after changes:')
print(json.dumps(body, indent=2))
print()

print('=== Test 7: Delete provider ===')
s, body = delete('/api/providers/10')
print('DELETE /api/providers/10:', s)
print(json.dumps(body, indent=2)[:500])
print()

print('=== Test 8: Verify priorities pruned ===')
s, body = get('/api/config')
print('Priorities after delete:', json.dumps(body['model_priorities']))
print()

print('=== Test 9: models.json file exists ===')
print('models.json exists:', os.path.exists('models.json'))
with open('models.json') as f:
    content = f.read()
print('models.json content:', content[:400])
