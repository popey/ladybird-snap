# Ladybird snap

[![Build and smoke test snap](https://github.com/popey/ladybird-snap/actions/workflows/test-snap-can-build.yml/badge.svg)](https://github.com/popey/ladybird-snap/actions/workflows/test-snap-can-build.yml)

Community-maintained snap packaging for [Ladybird](https://ladybird.org), an
independent web browser with its own rendering and JavaScript engines. This
repository builds the browser from a pinned upstream release, including its Qt
dependencies. It is not an official Ladybird distribution.

Ladybird is alpha software intended for developers and early adopters. The snap
uses strict confinement and the `core24` base. The recipe supports native
`amd64` and `arm64` builds; CI currently builds and runs the `amd64` snap.

## Install

The published `amd64` build is available on the Snap Store's edge channel:

```sh
sudo snap install ladybird --edge
snap run ladybird
```

Store installations receive updates through snapd. To request an update manually:

```sh
sudo snap refresh ladybird --edge
```

The launcher keeps profile data in `$SNAP_USER_DATA` and caches in
`$SNAP_USER_COMMON`. File dialogs use the desktop's portal service. Graphics
libraries come from the `mesa-2404` content snap.

### New upstream features and snap limitations

[Ladybird 2026.49.0](https://github.com/LadybirdBrowser/ladybird/releases/tag/2026.49.0)
adds passkeys, camera capture, origin-private file storage, and Linux VA-API
decoding, alongside rendering and stability improvements. Hardware video decoding
uses the Mesa content snap and still needs testing on real GPUs.

The snap declares the optional `camera` interface, which is disconnected by
default. Users can grant or revoke camera device access explicitly:

```sh
sudo snap connect ladybird:camera
sudo snap disconnect ladybird:camera
```

Camera capture and passkeys are not yet validated under snap confinement.
Connecting `camera` grants camera device access, but does not by itself provide
access to the host PipeWire service used by Ladybird's Linux camera backend.
Camera portal integration is still needed for this package.
Linux passkeys use the desktop Secret Service,
while USB keys and phone authentication need device or Bluetooth access that the
snap does not currently request. These features need further integration before
they can be advertised as supported by the snap.

## Build locally

Install Snapcraft 9.2 or newer and configure LXD for your user. See the
[Snapcraft LXD setup instructions](https://ubuntu.com/docs/snapcraft/9/how-to/set-up-snapcraft/#install-lxd).
Clone the repository and build from its root:

```sh
git clone https://github.com/popey/ladybird-snap.git
cd ladybird-snap
snapcraft --use-lxd
```

A first build compiles Qt and many other dependencies as well as Ladybird, so
allow several hours and substantial free disk space. Reduce parallel compilation
on machines with limited memory:

```sh
CRAFT_PARALLEL_BUILD_COUNT=2 snapcraft --use-lxd
```

Re-running the build reuses the existing LXD build state. Use
`snapcraft clean --use-lxd` when you specifically need a clean rebuild; this
discards that work.

Snapcraft writes a `.snap` file into the repository root. Install the matching
architecture's file with `sudo snap install --dangerous ./<filename>.snap`, then
run `snap run ladybird`. Here `--dangerous` allows a locally built, unsigned
package; the app still runs under strict confinement.

## Build on Launchpad

Commit your packaging changes first, then run this from the repository root:

```sh
snapcraft remote-build --build-for=amd64,arm64 --launchpad-accept-public-upload
```

This uploads the source snapshot publicly and requests native builds for both
architectures. Follow Snapcraft's authentication prompts and build links. Remote
builds do not publish to the Snap Store automatically.

## Tests and CI

[The workflow](.github/workflows/test-snap-can-build.yml) runs on pull requests,
pushes to `main`, and manual dispatch. It:

1. Runs the smoke-test helper's unit tests and lints the workflow.
2. Builds the `amd64` snap with `snapcraft --use-lxd` and runs snap-review.
3. Installs it under strict confinement in a fresh Ubuntu desktop VM and checks
   the installed ELF architectures and runtime library dependencies.
4. Launches the browser, loads a local HTTP test page, and checks JavaScript,
   fetch, cookies, and local storage. After restarting, it verifies that the
   cookie and local storage persist.
5. Uploads the snap, build logs, screenshots, and runtime evidence to the
   workflow run's artifacts.

The desktop test needs KVM and LXD and runs through
[ghvmctl](https://github.com/snapcrafters/ghvmctl). It does not yet cover ARM64 execution,
HTTPS, video playback, or file chooser interactions. CI does not publish snaps.

Run the fast checks locally with Python 3 and Docker:

```sh
python3 -m unittest discover -s tests -v
docker run --rm -v "$PWD:/repo:ro" -w /repo rhysd/actionlint:1.7.12 -color
```

## Packaging and release updates

The [release updater](.github/workflows/sync-version-with-upstream.yml) checks
GitHub's latest published upstream release daily at 10:00 UTC and can also be
run manually from Actions. It opens a version-specific PR updating all three
release pins, including the commit resolved from the upstream tag. Repeated
checks reuse the PR; matching versions do nothing. Downgrades, moved tags and
unexpected recipe layouts fail for manual review.

Enable **Settings → Actions → General → Allow GitHub Actions to create and
approve pull requests** for the repository. No extra token secret is required.
The updater uses `GITHUB_TOKEN` and explicitly dispatches the existing build
and smoke-test workflow on each created or updated PR branch. This ensures CI
runs automatically despite GitHub's restrictions on bot-triggered PR events.
The PR body links to its build results and artifacts. The workflow never merges
PRs or publishes snaps; review the successful checks before merging. To retry a
failed build without changing the PR, manually run **Build and smoke test snap**
with the PR branch selected.

The build recipe is [snap/snapcraft.yaml](snap/snapcraft.yaml). To update Ladybird,
change `version`, `source-tag`, and the expected source commit in `override-build`
together. Review the [upstream releases](https://github.com/LadybirdBrowser/ladybird/releases)
and [build instructions](https://github.com/LadybirdBrowser/ladybird/blob/master/Documentation/BuildInstructionsLadybird.md),
then check that the packaging patches, helper executables, Qt plugins, and
runtime libraries still match the release. Require a successful build, review,
and desktop smoke test before publishing.

The recipe documents the source patches and graphics layouts. The helpers in
[snap/local](snap/local) set relative runtime library paths and reject missing
or wrong-architecture libraries, including dependencies of the browser's helper
processes.

Ladybird 2026.49.0's vcpkg baseline uses the PCRE2 release archive containing its
SLJIT sources. This removes the GitHub API lookup that previously failed with
HTTP 403, so the earlier cached-metadata workaround is no longer needed.

For packaging problems, [open an issue here](https://github.com/popey/ladybird-snap/issues)
with the snap version, architecture, terminal output, and relevant CI link.
Ladybird browser development happens in the
[upstream repository](https://github.com/LadybirdBrowser/ladybird).
