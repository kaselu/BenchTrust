"""Offline CLI. Request is a local JSON file or stdin. No model or server."""

import argparse
import json
import sys

from tools.engine import OPERATIONS, check
from tools.safety import MAX_JSON


def main() -> int:
    """Exit zero only when this operation passed."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=OPERATIONS)
    parser.add_argument("request", nargs="?", default="-")
    parser.add_argument("--root", help="Host-approved directory for evidence paths")
    args = parser.parse_args()
    try:
        if args.request == "-":
            raw = sys.stdin.buffer.read(MAX_JSON + 1)
        else:
            with open(args.request, "rb") as stream:
                raw = stream.read(MAX_JSON + 1)
    except OSError:
        print(
            '{"success":false,"status":"unknown","issues":[{"code":"MISSING_FILE"}],'
            '"decision":"request_evidence","recommendations":["Supply a readable request."]}'
        )
        return 3
    result = check(args.operation, raw, args.root)
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return {"pass": 0, "fail": 1, "review": 2, "unknown": 3}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
