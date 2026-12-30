"""Check team requests against the schema."""
import json
import pathlib
import sys

import jsonschema

root = pathlib.Path(__file__).resolve().parent.parent
validator = jsonschema.Draft202012Validator(json.loads((root / "schemas/team.schema.json").read_text()))
failed = False

for path in sorted(root.glob("teams/*/*.json")):
    data = json.loads(path.read_text())
    errors = [f"{e.json_path}: {e.message}" for e in validator.iter_errors(data)]
    if not errors and (data["team"], data["environment"]) != (path.parent.name, path.stem):
        errors = ["team/environment must match the folder and file name"]
    for error in errors:
        print(f"{path.relative_to(root)}: {error}")
    failed = failed or bool(errors)

print("FAILED" if failed else "All requests are valid.")
sys.exit(1 if failed else 0)
