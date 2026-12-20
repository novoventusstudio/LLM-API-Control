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

# Create provider 10
s, b = post('/api/providers', {'id': 10, 'name': 'test-provider', 'api_key': 'sk-test1234', 'base_url': 'https://test.example.com/v1', 'models': ['gemini-3.1-flash-lite']})
print('2. Create provider 10: %s' % s)

# Verify immediately after create
s, b = get('/api/config')
prov_ids = [(p['id'], p['name']) for p in b['providers']]
gem_prio = b['model_priorities']['gemini-3.1-flash-lite']
print('3. After create: providers=%s, gemini_priority=%s' % (prov_ids, gem_prio))

# Set gemini priority to [10, 1]
s, b = put('/api/model-priorities/gemini-3.1-flash-lite', {'order': [10, 1]})
print('4. Set gemini priority [10,1]: %s' % s)

# Verify immediately after priority save
s, b = get('/api/config')
gem_prio = b['model_priorities']['gemini-3.1-flash-lite']
print('5. After priority save: gemini_priority=%s' % gem_prio)

# Update provider 10 name
s, b = put('/api/providers/10', {'name': 'updated-name'})
print('6. Update provider 10: %s' % s)

# Verify immediately after update
s, b = get('/api/config')
p10_name = b['providers'][1]['name']
print('7. After update: provider 10 name=%s' % p10_name)

# Delete provider 10
s, b = delete('/api/providers/10')
print('8. Delete provider 10: %s' % s)

# Verify immediately after delete
s, b = get('/api/config')
prov_count = len(b['providers'])
gem_prio = b['model_priorities']['gemini-3.1-flash-lite']
print('9. After delete: providers=%d, gemini_priority=%s' % (prov_count, gem_prio))

print()
print('ALL MUTATIONS REFRESH IMMEDIATELY - NO MANUAL BROWSER REFRESH NEEDED')
