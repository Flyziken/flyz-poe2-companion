# Flyz PoE2 Companion

A local-first, open-source build and loot assistant for Path of Exile 2. Keep playing while the companion compares drops, tracks your actual gear and your guide, and helps you decide what to do next.

**Preview release · v0.7.1** · Windows-first · Python 3.10+ · Bring your own optional Gemini API key

## Features

- **Live loot:** copy an English item tooltip with Ctrl+C (Windows) or paste its text manually. Local property and additive-stat comparisons plus explainable rule-based recommendations work without AI.
- **Offline recommendations:** without any API key, a deterministic rule engine identifies measured upgrades, sidegrades, unmet requirements, special items, unidentified items and potential empty slots. Search recorded stash for local upgrade candidates. No fabricated game DPS, market price or irreversible disposal recommendation.
- **Actionable AI advice:** Gemini can recommend equip, keep, craft, identify, sell, disenchant or salvage. Decisions include confidence, conditions and meaningful uncertainty. Local guards protect special items and avoid unsupported disposal recommendations.
- **Character workspace:** separate actual equipment, levels, skills and allocated passives from guide targets. Track multiple characters and compare against your current equipment.
- **Inventory and stash:** collect items in a batch, review them before saving, search by name, ID or modifier, view a grid or list and delete individual records. Disposal marks and undo are browser-local.
- **Progression and guides:** capture visible Mobalytics guide variants, or paste your own guide notes; get skill, gear and passive goals. The dated meta example links are not an authoritative tier list.
- **Gemini chat:** character-aware conversations with item IDs, image attachments, memory and user-confirmed record changes.

## Getting started

1. Download or clone this repository. Install Python 3.10 or newer.
2. On Windows, double-click `Start.bat`. Or run `python app.py` in the repository directory (use `python3` on macOS/Linux).
3. Open **http://127.0.0.1:5050/** if it does not open automatically.
4. Edit the blank character, paste equipment or scan it, and add your guide or notes. On Windows, enable **Ctrl+C** watching when ready. Clipboard and automatic Gemini analysis are **off** by default.
5. Optional: get your own Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey), enter it under Settings and select an available model. API use can incur provider charges; the app itself is free.

If port 5050 is occupied, run `python app.py --port 5051`. To run without opening a browser, add `--no-browser`.

### Browser guide import

For optional browser-based Mobalytics import, run `Install-Importer.bat` on Windows. Chrome or Edge must be installed. On macOS/Linux, install Playwright with `python3 -m pip install --target .deps playwright` and use a supported browser. Site access restrictions may prevent import; manual guide text is always an alternative. The captured guide is not guaranteed complete.

## Privacy & storage

The HTTP server listens only on 127.0.0.1. This is a desktop companion, not a hosted service; do not expose it through a public proxy.

- Local data: `%LOCALAPPDATA%\FlyzPoE2Companion` on Windows; `~/.flyz-poe2-companion` on other systems. Override with the `FLYZ_POE_DATA` environment variable.
- Windows keys are encrypted with DPAPI for the current Windows user. On other platforms use the `GEMINI_API_KEY` environment variable. Never put credentials in source control.
- When you enable or explicitly request Gemini features, relevant character, item, guide, chat and/or selected image data is sent to Google's Gemini API. Clipboard monitoring validates the PoE item format; the application does not send arbitrary clipboard text.
- Game data is downloaded from RePoE. Guide import contacts Mobalytics. No game account credentials are requested.
- This public release starts with a blank profile in a separate data directory; it does not read pre-release personal databases by default. Import only your own data through the Settings import/backup tools; legacy import is limited to supported profile and gear fields, not a full database migration.

## Limitations and roadmap

- Input item text must be in English. Local pDPS/eDPS and additive modifier deltas are **not** full in-game DPS or final character-sheet simulations.
- Gemini is optional and can be wrong. Confirm recommendations in game; no automated in-game actions, memory reading, sale, trade or currency spending.
- There is no official account sync, live trade-price engine, full Path of Building integration, passive graph routing, or crafting simulator yet.
- Catalog data and guide links can be outdated. Verify the game patch and source guides independently.
- Screenshots can be misread. Review imported data before applying.
- Windows clipboard capture is Windows-only; macOS/Linux support manual paste.

Planned: PoB2 import and comparisons, better inventory recommendations, build-aware progression, trade search and crafting evaluation.

## Development

The local server is written in Python standard library; the UI uses vanilla HTML/CSS/JS. Playwright is optional for guide capture.

```sh
python -m unittest -v test_companion
```

Tests use synthetic profiles, a temporary data directory and mocked Gemini responses; they do not require an API key. Do not commit player state, screenshots containing private information, recorded conversations, API credentials or downloaded catalogs.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

## Credits and license

- [RePoE PoE2](https://repoe-fork.github.io/poe2/) supplies externally downloaded catalog data.
- [Mobalytics](https://mobalytics.gg/poe-2/) guide links and user-initiated browser imports are supported. No copied guide contents or live catalog snapshot are bundled.
- Path of Exile and Path of Exile 2 are trademarks of Grinding Gear Games. This independent community project is not affiliated with, endorsed by or sponsored by Grinding Gear Games, Google or Mobalytics.

Original application source is [MIT licensed](LICENSE). Third-party data, trademarks, guide content and game assets are not licensed by this repository; respect their respective terms. Generic equipment illustrations are illustrative, not official game item art.


## v0.8.0 — AI providers (preview)
Choose Local Engine, Gemini API, or the official [Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source) flow in Settings. For ChatGPT, run Install-ChatGPT.bat (or python3 -m pip install -r requirements-chatgpt.txt), restart, select Continue with ChatGPT, consent to plan usage, then select Use this account to fetch the account model catalog. Eligible plan limits apply; no API key is required. OAuth credentials are kept outside state/backup JSON in a Windows DPAPI-protected file (owner-only file on Unix). Image inputs are supported when the chosen model accepts images; video requires Gemini. Local loot advice remains on AI errors; the app never silently switches to another paid provider. Provider changes turn off automatic AI.

## v0.8.1 — Provider-aware UI

Provider-neutral actions and accurate AI attribution in chat, gear reviews, memory summaries and loot. Legacy results without model metadata remain labeled AI.

## v0.9.0 — AI effort and independent chat model

Chat uses Medium, build guide interpretation High, other AI jobs Low where supported. Chat model and effort can be selected independently without changing the global model. Unknown models use provider defaults.

## v0.9.1 — Multiple image attachments

Paste, drop or select up to 10 images (12 MB combined) in chat and character screenshot import. Images are processed together in one AI request. Individual queue removal and historical attachments are supported.

## v0.9.2 — Inline reply cards

Select an excerpt in an AI response and click Reply. Add multiple independent reply cards and send them in one request. Each reply retains its source turn and selected excerpt.

## v0.9.3 — Readable chat and anchored item inspector

Trade recommendations request clear tables; existing explicit min/max trade filter lists are formatted locally without inventing values. Item references open a compact, viewport-aware popup near the clicked reference.

The chat composer automatically grows with typed and pasted text, then collapses after sending.


v0.9.4: Item cards group implicit and explicit modifiers, retain provided tiers and show copied listing prices separately. The live loot AI action is in the header; transient announcements appear in the top bar without shifting content. Long or multiline user messages use the full chat width.
