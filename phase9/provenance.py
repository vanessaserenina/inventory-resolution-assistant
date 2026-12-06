"""Bind independently collected browser observations to their reviewed API replay."""
import hashlib
import json
import platform
import subprocess
from pathlib import Path

from desk.db import ROOT
from desk.routing import MODEL, PROMPT_VERSION, SCHEMA_VERSION
from phase0.replay import digest, read


def trace_digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def run_config(suite, variant, fixture_manifest):
    return dict(suite=suite, variant=variant, host=platform.platform(), window_days=90,
                revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                input_digest=digest(fixture_manifest), prompt=PROMPT_VERSION, schema=SCHEMA_VERSION,
                model=MODEL if variant == "openai" else "fixed")


def manifest_path(browser):
    return browser.with_name(browser.name + ".manifest.json")


def check_config(trace_header, config):
    if not config or any(trace_header.get(key) != value for key, value in config.items()):
        raise ValueError("Browser configuration does not match the API trace")


def check_pair(fixed, hosted):
    """Only the interpretation method and its provider preflight may differ."""
    required = {"suite", "revision", "input_digest", "window_days", "host", "prompt", "schema",
                "python", "sqlite", "packages", "runner_sha256", "date", "repeats"}
    shared = (fixed.keys() | hosted.keys() | required) - {"variant", "model", "preflight"}
    for field in sorted(shared):
        if field not in fixed or fixed[field] is None or fixed[field] != hosted.get(field):
            raise ValueError(f"Paired runs require matching {field}")


def write_browser_manifest(browser, trace_sha256, config):
    binding = dict(config=config, trace_sha256=trace_sha256, browser_sha256=trace_digest(browser))
    with manifest_path(browser).open("x", encoding="utf8", newline="\n") as stream:
        json.dump(binding, stream, indent=2, sort_keys=True)
        stream.write("\n")


def verify_browser(browser, trace_sha256, trace_header, reviewed):
    path = manifest_path(browser)
    if not path.is_file() or {r.get("browser_manifest_sha256") for r in reviewed} != {trace_digest(path)}:
        raise ValueError("Browser manifest does not match the reviewed measurement")
    binding = read(path)
    check_config(trace_header, binding["config"])
    if (binding["trace_sha256"] != trace_sha256 or
            binding["browser_sha256"] != trace_digest(browser)):
        raise ValueError("Browser artifact does not match the reviewed trace")
    for name, expected in binding.get("parts", {}).items():
        part = browser.parent / name
        if Path(name).name != name or not part.is_file() or trace_digest(part) != expected:
            raise ValueError("Browser continuation does not match the reviewed measurement")
