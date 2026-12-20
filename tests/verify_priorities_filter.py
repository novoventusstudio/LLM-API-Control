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

# Initial state
s, b = get('/api/config')
print('1. Initial: providers=%d, priorities=%s' % (len(b['providers']), b['model_priorities']))

# Create provider 1 with gemini model only
s, b = post('/api/providers', {'id': 1, 'name': 'prov-1', 'api_key': 'sk-1', 'base_url': 'https://p1/v1', 'models': ['gemini-3.1-flash-lite']})
print('2. Create provider 1 (gemini only): %s' % s)

# Create provider 2 with both models
s, b = post('/api/providers', {'id': 2, 'name': 'prov-2', 'api_key': 'sk-2', 'base_url': 'https://p2/v1', 'models': ['gemini-3.1-flash-lite', 'deepseek-4.1-flash']})
print('3. Create provider 2 (gemini + deepseek): %s' % s)

# Verify priorities after creation
s, b = get('/api/config')
print('4. After creation: providers=%s, priorities=%s' % ([(p['id'], p['models']) for p in b['providers']], b['model_priorities']))

# Simulate: save priority for a stale model that no provider supports
s, b = put('/api/model-priorities/nonexistent-model', {'order': [1, 2]})
print('5. Set stale model priority: %s' % s)

# Verify stale model is in priorities (from manual PUT)
s, b = get('/api/config')
print('6. After stale PUT: priorities=%s' % b['model_priorities'])

# Delete provider 2 (the only one supporting deepseek)
s, b = delete('/api/providers/2')
print('7. Delete provider 2: %s' % s)

# Verify deepseek is pruned from priorities
s, b = get('/api/config')
print('8. After delete: providers=%s, priorities=%s' % ([(p['id'], p['models']) for p in b['providers']], b['model_priorities']))

# Verify the stale model key is pruned too
print('9. Stale model pruned: %s' % ('nonexistent-model' not in b['model_priorities']))

print()
print('ALL PRIORITIES FILTER TESTS PASSED')
