# Web Browser

Real Chromium browser tab inside UEFN Ducky — docs, dashboards, search, local dev servers, and AI-driven navigation via browser_* MCP tools. Workflows show a page with the **Open in Ducky browser** node. You stay signed in to your websites after a restart, each Ducky account on its own; agents use only the sites you allow.

Desktop plugin for [UEFN-Ducky](https://github.com/UEFN-Ducky/UEFN-Ducky) (`browser`).
Install or update from **Settings → Store** in the app — do not install from a zip by hand.

## What it saves

Each Browser window's page tabs, the history (200 pages for each profile), the profiles' names and colours, and the sites the ad and tracker blocker is off for stay on this PC, sealed for the signed-in Ducky account (the app's plugin cache), and are never shared with a team. `ui/boot.js` is the only code that reads or saves them; the pages (`ui/index.html`) ask it. Homepage, search engine and the other settings are plain plugin prefs. Website logins belong to the app, not to this plugin.

Logins are kept by default. In the Browser's settings (`ducky://settings`, a page tab) the person can lock them with Windows Hello while Ducky is closed, or keep none at all; a private window keeps none beside a normal one. Each profile (Personal, Work, …) has its own logins, history, extensions and windows; the app keeps those apart, so profiles and extensions show only on a Ducky that has them (`browser_runtime_info().features`). Pages unused for an hour give their memory back and load again on a click.

## Which file does what

| File | Part |
|---|---|
| `ui/index.html` | A Browser window's page: tab strip, toolbar, address bar |
| `ui/place.js` | Where the native page sits, and putting back one that was hidden by mistake |
| `ui/shield.js` | The ad and tracker button |
| `ui/agents.js` | The switches that keep agents out of a page tab or a whole window |
| `ui/notices.js` | What the page area says: waiting, failed, locked, a downloaded program |
| `ui/sleep.js` | Unloading pages nobody used for a while |
| `ui/boot.js` | In Ducky's own window: the globe's menu, everything that is saved, and the pages' only way to the app's own methods |
| `ui/menu.js` | The menu at the right of the toolbar: profiles, Google account, private window, settings |
| `ui/extensions.js` | The puzzle button, an extension's own window, and extensions in the settings |
| `ui/settings_page.js` | `ducky://settings`: every setting, each counts as soon as it is changed |
| `backend/__init__.py` | The agents' tools and the workflow node |

The files of a page are plain scripts in one shared scope, loaded in the order `index.html` names them.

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
