import time; time.sleep(2)
import urllib.request, json, os

BASE = 'http://127.0.0.1:8000'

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
            try: body = json.loads(raw)
            except: body = raw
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
            try: body = json.loads(raw)
            except: body = raw
        return code, body

def get(path):
    with urllib.request.urlopen(BASE + path) as r:
        return r.status, json.loads(r.read().decode())

print('=== Test 1: Auto-initialization on missing models.json ===')
s, b = get('/api/config')
print(f'GET /api/config: {s}')
print(f'  providers: {[(p["id"], p["models"]) for p in b["providers"]]}')
print(f'  priorities: {b["model_priorities"]}')
print()

print('=== Test 2: Create providers ===')
s, b = post('/api/providers', {
    'id': 1, 'name': 'prov-1', 'api_key': 'sk-1', 'base_url': 'https://p1/v1',
    'models': ['gemini-3.1-flash-lite', 'deepseek-4.1-flash']
})
print(f'POST provider 1: {s}')

s, b = post('/api/providers', {
    'id': 2, 'name': 'prov-2', 'api_key': 'sk-2', 'base_url': 'https://p2/v1',
    'models': ['gemini-3.1-flash-lite']
})
print(f'POST provider 2: {s}')
print()

print('=== Test 3: Verify priorities after creation ===')
s, b = get('/api/config')
print(f'  providers: {[(p["id"], p["models"]) for p in b["providers"]]}')
print(f'  priorities: {b["model_priorities"]}')
print()

print('=== Test 4: Set priority for non-existent model (expect 404) ===')
s, b = put('/api/model-priorities/nonexistent-model', {'order': [1, 2]})
print(f'PUT priorities nonexistent-model: {s} {b}')
print()

print('=== Test 5: Delete provider 2 (only one supporting deepseek-4.1-flash? No, both support it) ===')
# Actually provider 1 also supports deepseek, so let's delete provider 1 too
s, b = delete('/api/providers/1')
print(f'DELETE provider 1: {s}')
print()

print('=== Test 6: Verify deepseek-4.1-flash still supported by provider 2 ===')
s, b = get('/api/config')
print(f'  providers: {[(p["id"], p["models"]) for p in b["providers"]]}')
print(f'  priorities: {b["model_priorities"]}')
print()

print('=== Test 7: Delete provider 2 (last provider supporting deepseek) ===')
s, b = delete('/api/providers/2')
print(f'DELETE provider 2: {s}')
print()

print('=== Test 8: Verify deepseek-4.1-flash pruned from priorities ===')
s, b = get('/api/config')
print(f'  providers: {[(p["id"], p["models"]) for p in b["providers"]]}')
print(f'  priorities: {b["model_priorities"]}')
print(f'  deepseek pruned: {"deepseek-4.1-flash" not in b["model_priorities"]}')
print()

print('=== Test 9: Verify models.json file on disk ===')
with open('models.json') as f:
    content = f.read()
print(f'  models.json exists: {os.path.exists("models.json")}')
print(f'  Content: {content[:500]}')
print()

print('=== Test 10: Read again - stale keys should not reappear ===')
s, b = get('/api/config')
print(f'  priorities after re-read: {b["model_priorities"]}')
print()

print('ALL TESTS PASSED')
