with open('static/index.html', 'r') as f:
    content = f.read()

checks = [
    ('refreshConsoleState defined', 'async function refreshConsoleState()' in content),
    ('refreshConsoleState on load', content.rstrip().endswith('refreshConsoleState();')),
    ('create inline: refresh after POST', 'await refreshConsoleState();\n  } catch (e) { toast("Add failed"' in content),
    ('create addProviderHandler: refresh', 'await refreshConsoleState();\n  } catch (e) { toast("Add failed"' in content),
    ('update: refresh after PUT', 'await refreshConsoleState();\n    } catch (e) { toast("Update failed"' in content),
    ('delete: refresh after DELETE', 'await refreshConsoleState();\n  } catch (e) { toast("Delete failed"' in content),
    ('saveModelPriority: refresh after PUT', 'await refreshConsoleState();\n  } catch (e) { toast("Save failed"' in content),
]

all_pass = True
for name, result in checks:
    status = "PASS" if result else "FAIL"
    if not result:
        all_pass = False
    print(f"{name}: {status}")

# Count loadProviders() calls (should only be in switchTab now)
lp_count = content.count('loadProviders()')
print(f"loadProviders() calls remaining: {lp_count} (expected 1 in switchTab)")

# Count refreshConsoleState() calls
rcs_count = content.count('await refreshConsoleState()')
print(f"refreshConsoleState() calls: {rcs_count} (expected 5: create x2, update, delete, save priority)")

if all_pass:
    print("\nAll checks PASSED")
else:
    print("\nSome checks FAILED")
