#!/usr/bin/env python3
"""Update the three Ladybird release pins without reformatting the recipe."""

import json
import os
from pathlib import Path
import re
import subprocess


UPSTREAM = "LadybirdBrowser/ladybird"
VERSION = r"[0-9]{4}\.[0-9]{1,2}\.[0-9]+"


def release_version(release):
    tag = release["tag_name"]
    if release.get("draft") or release.get("prerelease"):
        raise ValueError("Expected a published, non-prerelease GitHub release")
    if not re.fullmatch(VERSION, tag):
        raise ValueError(f"Unexpected upstream release tag: {tag!r}")
    return tag


def update_recipe(contents, release, commit):
    tag = release_version(release)
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Expected a full upstream commit SHA")

    patterns = [
        rf"(?m)^(version: ')({VERSION})(')$",
        rf"(?m)^(    source-tag: ')({VERSION})(')$",
        r'(?m)^(      test "\$\(git rev-parse HEAD\)" = )([0-9a-f]{40})()$',
    ]
    matches = [list(re.finditer(pattern, contents)) for pattern in patterns]
    if any(len(found) != 1 for found in matches):
        raise ValueError("Recipe pin layout changed; review the updater")
    current, source_tag, pinned_commit = [found[0].group(2) for found in matches]
    if current != source_tag:
        raise ValueError("Recipe version and source-tag disagree")
    if tuple(map(int, tag.split('.'))) < tuple(map(int, current.split('.'))):
        raise ValueError(f"Refusing to downgrade {current} to {tag}")
    if tag == current:
        if commit != pinned_commit:
            raise ValueError("Upstream release tag moved; review the source pin")
        return contents, current, False

    for pattern, replacement in zip(patterns, (tag, tag, commit)):
        contents = re.sub(pattern, lambda m: m[1] + replacement + m[3], contents)
    return contents, current, True


def api(path):
    return json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{UPSTREAM}/{path}"], text=True
    ))


def main():
    release = api("releases/latest")
    tag = release_version(release)
    # The commits endpoint peels annotated tags to the actual source commit.
    # release.target_commitish can be a branch name and is not a reliable pin.
    commit = api(f"commits/{tag}")["sha"]
    recipe = Path("snap/snapcraft.yaml")
    contents, current, changed = update_recipe(recipe.read_text(), release, commit)
    if changed:
        recipe.write_text(contents)
    outputs = {
        "version": tag,
        "previous": current,
        "commit": commit,
        "changed": str(changed).lower(),
    }
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            for key, value in outputs.items():
                output.write(f"{key}={value}\n")
    print(json.dumps(outputs))


if __name__ == "__main__":
    main()
