# chromium-windows-ci

Builds Chromium 160.0.8195.45 for Windows x64 on GitHub-hosted runners, in chained stages (one job is limited to 6 hours).

Unofficial builds, for personal testing. Not affiliated with Google or the Chromium project.

- `nu`: unmodified Chromium.
- `modifie`: Chromium with the series in `patches/`.

Run it from *Actions > build > Run workflow*. The result is the `chromium-<variant>` artifact, kept 14 days. If a run fails, start a new one with its run number in `reprendre` to continue from its saved state (kept 4 days). A run that is still unfinished after the last stage fails too, and is continued the same way.

A continued run re-applies patches that were changed or removed in `patches/` since the state was saved. It stops if `VERSION` in `build.py` has changed: start from scratch in that case.

Tests: `python -m unittest discover -s tests` (needs PyYAML, and `pwsh` for the Windows SDK step).

## Origin and licenses
- `patches/` comes from [furyteamtop/fury-antidetect-browser](https://github.com/furyteamtop/fury-antidetect-browser), folder `core/patches`, commit `910925b6cac33fbfb82fdd0f58d9c37450e0496a`, BSD-3-Clause (`patches/LICENSE`). The series was moved from Chromium 159 to 160: same added and removed lines, new positions. `0065` (macOS only) is left out.
- The idea of chaining stages, the stage timing and the Windows SDK install step come from [ungoogled-chromium-windows](https://github.com/ungoogled-software/ungoogled-chromium-windows), BSD-3-Clause (`LICENSE.ungoogled-chromium-windows`).
- Chromium itself: see its own [LICENSE](https://chromium.googlesource.com/chromium/src/+/HEAD/LICENSE).
