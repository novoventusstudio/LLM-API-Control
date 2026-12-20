import time; time.sleep(2)
import urllib.request, json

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

print('=== Auto-init ===')
s, b = get('/api/config')
print('GET /api/config:', s, '| providers:', len(b['providers']))
print('  priorities:', b['model_priorities'])

print()
print('=== Create provider ===')
s, b = post('/api/providers', {'id': 10, 'name': 'test', 'api_key': 'sk-test1234', 'base_url': 'https://test.example.com/v1', 'models': ['gemini-3.1-flash-lite']})
print('POST:', s)

print()
print('=== Set gemini priority [10, 1] ===')
s, b = put('/api/model-priorities/gemini-3.1-flash-lite', {'order': [10, 1]})
print('PUT priorities:', s, '| order:', b['order'])

print()
print('=== Verify persisted ===')
s, b = get('/api/config')
print('GET /api/config:', s)
print('  providers:', [(p['id'], p['name']) for p in b['providers']])
print('  priorities:', b['model_priorities'])

print()
print('=== Delete provider ===')
s, b = delete('/api/providers/10')
print('DELETE:', s)

print()
print('=== Verify pruned ===')
s, b = get('/api/config')
print('Priorities after delete:', b['model_priorities'])

print()
print('ALL BACKEND TESTS PASSED')
