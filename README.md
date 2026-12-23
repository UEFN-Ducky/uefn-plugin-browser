# Web Browser

Real Chromium browser tab inside UEFN Ducky — docs, dashboards, search, local dev servers, and AI-driven navigation via browser_* MCP tools. Workflows show a page with the **Open in Ducky browser** node. CDP/remote debugging is off by default so Cloudflare checks work; opt in only for chrome-devtools-mcp.

Desktop plugin for [UEFN-Ducky](https://github.com/UEFN-Ducky/UEFN-Ducky) (`browser`).
Install or update from **Settings → Store** in the app — do not install from a zip by hand.

## What it saves

Each Browser window's page tabs, the history (200 pages) and the sites the ad and tracker blocker is off for stay on this PC, sealed for the signed-in Ducky account (the app's plugin cache), and are never shared with a team. `ui/boot.js` is the only code that reads or saves them; the pages (`ui/index.html`) ask it. Homepage, search engine and the other settings are plain plugin prefs. Website logins belong to the app, not to this plugin.

`tests/fake_app.py` stands in for Ducky's window and saves by the app's own rules: a save the app would refuse fails the test.

## Build

The Store ships this plugin compiled and signed (from 1.0.32, UEFN Ducky 1.2.357 or newer):

```bash
py scripts/release.py --publish --changelog "…"   # commit + push, compiled build, upload, publish
py scripts/build_zip.py --compiled                 # compiled zip only, to test
py scripts/build_zip.py                            # readable zip (release.py --plain ships it: escape hatch only)
```

Builds go only through the UEFN Ducky build engine (the UEFN-Ducky checkout next to this repo, or `DUCKY_REPO`), never Nuitka or zig by hand. The engine builds for every x86-64 CPU and then disassembles the backend: it refuses a build with AVX, AVX-512, BMI or any other instruction some PCs lack, and so does the Store on upload (Account 1.0.50 carried AVX-512 and closed Ducky on every CPU without it).

Before a release, install the readable and the compiled zip into a throwaway Ducky and check both register the same tools and the `browser.open` workflow node, and that they still work after the plugin reloads. After it, check the download with the start-up license check (signature, id and version, compiled), not only the signature.

## License

MIT. Copyright (c) 2026 Mindful Path Company, LLC. See [LICENSE](LICENSE).
