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

The scan reads client configuration and installed-item directories and, when npm is available, checks the local npm cache with `npm cache ls`; that command does not access the network. It does not write client settings. Detected recommendations carry a per-client state: installed, downloaded but not installed, not downloaded, or unknown when local evidence is insufficient. Undetected clients remain unknown rather than being treated as missing.

## Search, install and repair

Search/update is user-triggered and uses the configured Streamable HTTP search MCP. The default endpoint is the public no-key search service; endpoint and tool names can be changed in the page. An optional MCP key is sent as `Authorization: Bearer …`; a blank password field retains the saved key, and the explicit clear control removes it. The key is stored only in the private local config and is never returned or logged. The search response is passed to the selected LLM for ranking and duplicate exclusion. New findings are saved in the app's private data directory as `recommendations.json`, leaving the seed list unchanged.

The default LLM is the already configured local Pi command. For Pi, optional model and reasoning fields become `--model` and `--thinking` argv values; for Codex, they become `--model` and `-c model_reasoning_effort=…`. Blank overrides inherit the selected client's own configuration. DSH's shipped headless CLI exposes no generic model/effort override flags, so its template must explicitly contain `{model}` and/or `{effort}` as separate argv placeholders before those overrides can be passed. DSH and Codex command templates are split into argv without shell evaluation. Remote compatible chat-completions endpoint/model/key configuration remains available.

The page opens on a dedicated global/common view: client-exclusive entries are excluded, shared entries are deduplicated, and detected-client status counts are summarized. Client-specific views remain available and label common versus client-exclusive items. Importance is explicit and filterable: score 5 maps to required, 3–4 to important, and 1–2 to optional.

Every install action first rescans the actual local installation and, for Pi npm packages, checks npm's local cache using `npm cache ls` (no network call). The preview shows `not downloaded`, `downloaded but not installed`, `installed`, or `unknown`; confirmed installed items are skipped. A cached Pi package is clearly marked as potentially requiring network access because the allowlisted `pi install` path has no verified offline/local-artifact argument; the preview does not promise that the cache will be reused. Individual recommendations can be planned for one applicable detected client or all applicable detected clients. Batch selections can likewise target all applicable detected clients or one selected client, with each selected recommendation expanded only to supported, detected clients. The explicit preview, third-party-code acknowledgement, and confirmation step are preserved. No installer runs until confirmation. Commands use argument arrays, never a shell. Items without a verified non-interactive installer are marked manual and are not guessed or run.

The repair action submits redacted recent install-error context to the configured LLM. The LLM may recommend manual steps or authorize one retry of the exact previously displayed installer command. It cannot supply arbitrary shell commands. A failure can receive only one repair analysis/retry; a new install attempt is needed before another repair cycle.

## Local data and privacy

Configuration, search-added recommendations, and activity logs are stored in the app-specific private data directory selected by the platform (using `XDG_DATA_HOME` when set, otherwise the platform default). The directory and files are created with private permissions where supported. Logs are pruned on startup and periodically while the server runs; only the most recent seven days are retained. Do not place secrets in catalog descriptions or package metadata.

The app has no required third-party Python package. It uses `requests` for the search MCP transport when already available, otherwise the existing `curl` executable. It does not install dependencies or compile software.
