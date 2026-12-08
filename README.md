# Termux client recommender

A small local web application for browsing extension recommendations and checking them against the clients configured on one Termux device.

## Files

Keep these files in one directory:

- `recommender.py` — web server, UI, search/update flow, installation previews and repair flow.
- `inventory_core.py` — unchanged copy of the existing read-only client inventory engine.
- `recommended-list.md` — seed recommendation catalog.
- `LICENSE-inventory` — license for the vendored inventory engine.

## Run

```sh
python3 recommender.py
```

Open `http://127.0.0.1:8765/` in the phone's browser. The server binds only to loopback. Use `Ctrl+C` in the terminal to stop it. Optional checks:

```sh
python3 recommender.py --self-test
python3 recommender.py --scan-json
```

The scan only reads client configuration and installed-item directories. It does not write client settings or make network calls. Recommendations for an undetected client are shown as unknown rather than being treated as missing.

## Search, install and repair

Search/update is user-triggered and uses the configured Streamable HTTP search MCP. The default endpoint is the public no-key search service; endpoint and tool names can be changed in the page. The search response is passed to the selected LLM for ranking and duplicate exclusion. New findings are saved in the app's private data directory as `recommendations.json`, leaving the seed list unchanged.

The default LLM is the already configured local Pi command. DSH and Codex command templates can be configured without shell evaluation; a remote compatible chat-completions endpoint can also be configured. Any remote credential is stored only in the device's private app-data directory and is never returned to the page or written to the activity log.

Every install action first creates a visible plan with item names, source links and exact commands where a supported, explicit installer is available. The UI supports selecting individual missing items, each client/category's whole missing list, or all detected clients. No installer runs until the user confirms the displayed plan and acknowledges the third-party-code warning. Commands use argument arrays, never a shell. Items without a verified non-interactive installer are marked manual and are not guessed or run. This includes many MCP servers, skills, and marketplace/TUI workflows that require user authentication or an interactive client.

The repair action submits redacted recent install-error context to the configured LLM. The LLM may recommend manual steps or authorize one retry of the exact previously displayed installer command. It cannot supply arbitrary shell commands. A failure can receive only one repair analysis/retry; a new install attempt is needed before another repair cycle.

## Local data and privacy

Configuration, search-added recommendations, and activity logs are stored in the app-specific private data directory selected by the platform (using `XDG_DATA_HOME` when set, otherwise the platform default). The directory and files are created with private permissions where supported. Logs are pruned on startup and periodically while the server runs; only the most recent seven days are retained. Do not place secrets in catalog descriptions or package metadata.

The app has no required third-party Python package. It uses `requests` for the search MCP transport when already available, otherwise the existing `curl` executable. It does not install dependencies or compile software.
