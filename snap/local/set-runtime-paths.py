#!/usr/bin/env python3
"""Make bundled ELF libraries discoverable with Ladybird's filtered helper environment."""

import argparse
import os
from pathlib import Path
import runpy
import subprocess

runtime = runpy.run_path(str(Path(__file__).with_name("check-runtime.py")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--architecture", choices=runtime["ARCHITECTURES"], required=True)
    parser.add_argument("--patchelf", default="patchelf")
    args = parser.parse_args()
    root = args.root.resolve()
    triplet, _, machine = runtime["ARCHITECTURES"][args.architecture]
    directories = [
        root / "usr/lib",
        root / "usr/lib" / triplet,
        root / "usr/lib" / triplet / "pulseaudio",
        root / "lib" / triplet,
        root / "gpu-2404/usr/lib" / triplet,
        root / "gpu-2404/usr/lib" / triplet / "dri",
        root / "gpu-2404/usr/lib" / triplet / "vdpau",
    ]
    count = 0
    for directory in ("usr/bin", "usr/libexec", "usr/lib", "usr/Qt6/plugins"):
        for path in sorted((root / directory).rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            identity = runtime["elf_identity"](path)
            if identity is None:
                continue
            if identity != (2, machine):
                raise SystemExit(f"Wrong architecture: {path}")
            # RPATH also covers indirect dependencies in the GPU content snap.
            # No revision-specific absolute paths or build-machine paths.
            paths = ["$ORIGIN"]
            paths.extend("$ORIGIN/" + os.path.relpath(d, path.parent) for d in directories if d != path.parent)
            rpath = ":".join(dict.fromkeys(paths))
            # Older patchelf keeps an existing RUNPATH despite --force-rpath.
            subprocess.run([args.patchelf, "--remove-rpath", str(path)], check=True)
            subprocess.run([args.patchelf, "--force-rpath", "--set-rpath", rpath, str(path)], check=True)
            count += 1
    if not count:
        raise SystemExit("No ELF files patched; verify the payload path")
    print(f"Set relative runtime paths for {count} ELF files")


if __name__ == "__main__":
    main()
