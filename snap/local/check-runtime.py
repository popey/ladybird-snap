#!/usr/bin/env python3
"""Check native ELF dependencies without accepting libraries from the build host.

Run during prime, or against an unpacked snap before installation:
    python3 snap/local/check-runtime.py /path/to/unpacked-snap --architecture amd64

Uses the core24 dynamic loader in --list mode; it does not start the browser.
This complements, but does not replace, a launch under strict confinement.
"""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys


ARCHITECTURES = {
    "amd64": ("x86_64-linux-gnu", "ld-linux-x86-64.so.2", 62),
    "arm64": ("aarch64-linux-gnu", "ld-linux-aarch64.so.1", 183),
}


def elf_identity(path):
    with path.open("rb") as stream:
        header = stream.read(20)
    if len(header) < 20 or header[:4] != b"\x7fELF":
        return None
    byteorder = "little" if header[5] == 1 else "big"
    return header[4], int.from_bytes(header[18:20], byteorder)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--architecture", required=True, choices=ARCHITECTURES)
    parser.add_argument("--base", type=Path, default=Path("/snap/core24/current"))
    parser.add_argument("--gpu", type=Path, default=Path("/snap/mesa-2404/current"))
    args = parser.parse_args()
    root, base, gpu = (p.resolve() for p in (args.root, args.base, args.gpu))
    triplet, interpreter, machine = ARCHITECTURES[args.architecture]
    loader = base / "usr/lib" / triplet / interpreter
    if not loader.is_file() or not gpu.is_dir():
        parser.error("The core24 and mesa-2404 runtime snaps must be mounted")

    # Keep the application paths in sync with apps.ladybird.environment.
    # GPU paths mirror the provider wrapper, restricted to the target ABI.
    search_paths = [
        root / "usr/lib",
        root / "usr/lib" / triplet,
        root / "usr/lib" / triplet / "pulseaudio",
        root / "lib" / triplet,
        gpu / "usr/lib" / triplet,
        gpu / "usr/lib" / triplet / "dri",
        gpu / "usr/lib" / triplet / "vdpau",
        base / "lib" / triplet,
        base / "usr/lib" / triplet,
        base / "lib",
        base / "usr/lib",
    ]
    environment = os.environ.copy()
    for name in ("LD_LIBRARY_PATH", "LD_PRELOAD", "LD_AUDIT", "LD_DEBUG"):
        environment.pop(name, None)
    environment["LC_ALL"] = "C"

    failures = set()
    # Since 2026.48.0 these are dlopen()ed instead of linked on Linux. An absent
    # library would not appear in the loader's dependency list for a helper.
    # Upstream's ladybird_Runtime component must install both, including SONAME
    # symlinks. The ELF loop below checks their architecture and dependencies.
    for library in ("libavcodec-ladybird", "libswresample-ladybird"):
        candidates = list((root / "usr/lib").glob(f"{library}.so.*"))
        sonames = [p for p in candidates if p.name.removeprefix(f"{library}.so.").isdigit()]
        if not any(p.is_file() for p in sonames):
            failures.add(f"Missing bundled runtime library SONAME: {library}.so.<major>")
    checked = 0
    for directory in ("usr/bin", "usr/libexec", "usr/lib", "usr/Qt6/plugins"):
        for path in sorted((root / directory).rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            identity = elf_identity(path)
            if identity is None:
                continue
            relative = path.relative_to(root)
            if identity != (2, machine):
                failures.add(f"{relative}: wrong ELF class/machine {identity}")
                continue
            checked += 1
            # Helpers do not inherit LD_LIBRARY_PATH. In the second pass only
            # emulate the external base/content runtime; bundled dependencies
            # must be found through the ELF's own relative paths.
            for mode, paths in (("launcher", search_paths), ("helper", search_paths[4:])):
                label = f"{relative} ({mode})"
                result = subprocess.run(
                    [str(loader), "--inhibit-cache", "--library-path",
                     ":".join(map(str, paths)), "--list", str(path)],
                    env=environment, text=True, capture_output=True, timeout=30,
                    check=False,
                )
                if result.returncode:
                    failures.add(f"{label}: {result.stderr.strip() or result.stdout.strip()}")
                # The loader may still search default host paths. Never accept
                # those as satisfying a dependency inside the snap.
                for resolved in re.findall(r"=> (/\S+)", result.stdout):
                    dependency = Path(resolved).resolve()
                    if not any(dependency.is_relative_to(p) for p in (root, base, gpu)):
                        failures.add(f"{label}: dependency escapes runtime: {resolved}")
                    elif elf_identity(dependency) != (2, machine):
                        failures.add(f"{label}: incompatible dependency: {resolved}")

    if not checked:
        failures.add("No ELF files checked; verify the payload path")
    if failures:
        print("Runtime dependency check FAILED:", file=sys.stderr)
        for failure in sorted(failures):
            print(f"  {failure}", file=sys.stderr)
        return 1
    print(f"Runtime dependency check passed for {checked} ELF files in launcher and helper modes ({args.architecture})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
