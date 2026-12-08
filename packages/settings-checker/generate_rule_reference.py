#!/usr/bin/env python3
"""Write docs/settings-rules.md from the rules registered in rules.py."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rules  # noqa: E402

OUTPUT = Path(__file__).resolve().parents[2] / "docs" / "settings-rules.md"
COMMAND = "python3 packages/settings-checker/generate_rule_reference.py"

HEADER = f"""# Settings rules

This page is generated from `packages/settings-checker/rules.py`. Do not edit it
by hand. After changing a rule, regenerate it with:

```bash
{COMMAND}
```
"""

SEVERITY = """## Severity

Errors stop the run at Check. Warnings are reported and never block. With
`--strict`, which the pre-gate and local runs use, warnings fail the run too.
"""


def cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def render() -> str:
    lines = [
        "| ID | Rule | Severity | Why |",
        "| --- | --- | --- | --- |",
    ]
    for item in sorted(rules.RULES, key=lambda item: item.id):
        lines.append(f"| {item.id} | {cell(item.summary)} | {item.severity} | {cell(item.why)} |")
    return "\n".join([HEADER, *lines, "", SEVERITY])


def main() -> int:
    with open(OUTPUT, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(render())
    print(f"Wrote {OUTPUT.relative_to(OUTPUT.parents[1])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
