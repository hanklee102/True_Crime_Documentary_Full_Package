import json

with open("tests/fuzzer_hooks_empirical_results.json", encoding="utf-8") as f:
    data = json.load(f)

print(f"Total tests: {data['total_tests']}")
print(f"Total failures: {data['total_failures']}")
print(f"Verdict: {data['verdict']}")

for target, tests in data["results"].items():
    fails = [x for x in tests if not x["passed"]]
    print(f"\nTarget: {target} (Failures: {len(fails)})")
    for x in fails:
        desc = x["description"]
        ret = x["returncode"]
        err = x["stderr_preview"]
        print(f"  - {desc} | exit={ret} | err={err}")
