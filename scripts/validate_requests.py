"""Check team requests against the schema."""
import json
import pathlib
import sys

import jsonschema

root = pathlib.Path(__file__).resolve().parent.parent
validator = jsonschema.Draft202012Validator(json.loads((root / "schemas/team.schema.json").read_text()))
failed = False


def check_links(data):
    """Rules that JSON Schema cannot express."""
    names = {k: [x["name"] for x in data.get(k, [])] for k in ("storage_accounts", "databases", "function_apps", "web_apps")}
    for kind, values in names.items():
        if len(values) != len(set(values)):
            yield f"{kind}: names must be unique"
    resources = names["storage_accounts"] + names["databases"]
    if set(names["storage_accounts"]) & set(names["databases"]):
        yield "a storage account and a database cannot share a name"
    for f in data.get("function_apps", []):
        for used in f.get("uses", []):
            if used not in resources:
                yield f"function_apps.{f['name']}: uses unknown resource '{used}'"
    containers = {s["name"]: s.get("containers", []) for s in data.get("storage_accounts", [])}
    triggers = [f["on_upload"].split("/")[0] for f in data.get("function_apps", []) if "on_upload" in f]
    if len(triggers) != len(set(triggers)):
        yield "each storage account can start only one function"
    for f in data.get("function_apps", []):
        storage, _, container = f.get("on_upload", "").partition("/")
        if storage and (storage not in f.get("uses", []) or container not in containers.get(storage, [])):
            yield f"function_apps.{f['name']}: on_upload must name a container of a storage account in its uses list"
    for w in data.get("web_apps", []):
        if "api" in w and w["api"] not in names["function_apps"]:
            yield f"web_apps.{w['name']}: api is unknown function app '{w['api']}'"


for path in sorted(root.glob("teams/*/*.json")):
    data = json.loads(path.read_text())
    errors = [f"{e.json_path}: {e.message}" for e in validator.iter_errors(data)]
    if not errors and (data["team"], data["environment"]) != (path.parent.name, path.stem):
        errors = ["team/environment must match the folder and file name"]
    if not errors:
        errors = list(check_links(data))
    for error in errors:
        print(f"{path.relative_to(root)}: {error}")
    failed = failed or bool(errors)

print("FAILED" if failed else "All requests are valid.")
sys.exit(1 if failed else 0)
