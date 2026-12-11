"""Publish measured Hypothesis statistics, never the configured max_examples.
Usage: python report/publish_metamorphic.py path/to/successful-pytest-output.txt
Generate input with: python -m pytest -q --hypothesis-show-statistics
"""
import hashlib
import json
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
raw = Path(sys.argv[1]).read_bytes()
text = raw.decode("utf-8-sig").replace("\r\n", "\n")
summary = re.search(r"(?m)^\d+ passed(?:, \d+ skipped)?(?:, \d+ warnings?)? in [^\n]+$", text)
if not summary or re.search(r"(?m)^(?:FAILED |ERROR |.*\d+ failed[, ])", text):
    raise SystemExit("A complete successful pytest summary is required.")
sections = list(re.finditer(r"(?m)^backend/tests/test_metamorphic\.py::(test_m([1-7])_\w+):$", text))
if len(sections) != 7:
    raise SystemExit("Seven measured Hypothesis property sections are required.")
properties = []
for index, match in enumerate(sections):
    block = text[match.end():sections[index + 1].start() if index + 1 < len(sections) else len(text)]
    counts = re.findall(r"(\d+) passing, (\d+) failing, and (\d+) invalid test cases", block)
    if len(counts) != 1:
        raise SystemExit("Expected one unambiguous generate phase per property.")
    passed, failed, invalid = map(int, counts[0])
    if not passed or failed:
        raise SystemExit("No clean measured result for " + match.group(1))
    properties.append({"property_id": "M" + match.group(2), "status": "pass", "examples": passed, "violations": failed})
result = {"schema_version": "1", "properties": properties}
(root / "results/metamorphic.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
protocol = {
    "scope": "deterministic_synthetic_properties",
    "summary": summary.group(0),
    "dependency_spec_sha256": hashlib.sha256((root / "backend/requirements-dev.txt").read_bytes()).hexdigest(),
    "log_sha256": hashlib.sha256(raw).hexdigest(),
    "test_source_sha256": hashlib.sha256((root / "backend/tests/test_metamorphic.py").read_bytes()).hexdigest(),
    "properties": [{"property_id": "M" + match.group(2), "test": match.group(1)} for match in sections],
    "limits": ["Synthetic deterministic behavior tests, not measured robustness of a real model.", "Example counts come from this execution; configured maxima are not substituted."]
}
(root / "report/metamorphic-protocol.json").write_text(json.dumps(protocol, indent=2) + "\n", encoding="utf-8")
print(json.dumps(result))

