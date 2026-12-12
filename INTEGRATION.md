# Integrating these features into the main UI

Branch `three-paths` adds four features on top of the original app. Each is a separate backend endpoint plus a self-contained block in `static/index.html`, so they can be moved into the main UI one at a time.

| Feature | Endpoint (`app.py`) | Frontend function (`static/index.html`) |
|---|---|---|
| Actionable launch checklist (progress, next-up, blocked steps, saved in the browser) | `POST /api/checklist` streams `status`, `sources`, `step`, `done` | `runChecklist`, `renderChecklist` |
| Step walkthrough ("Walk me through it": reads the official page via Tavily Extract) | `POST /api/step-help` streams markdown `text` | `walkthrough` |
| Market map: competitors and customer hubs, geocoded with OpenStreetMap Nominatim | `POST /api/map` streams `center`, `summary`, `place`, `done` | `runMap` |
| Location panel: space for rent near a clicked place | `POST /api/space` streams `space_summary`, `listing`, `done` | `openLocation`, `findSpace` |
| "How do I get this space?": who to contact, questions to ask, a message to send, lease advice | `POST /api/outreach` streams markdown `text` | `outreach` |
| Free help programs | `POST /api/help` streams `resource`, `done` | `runHelp` |
| Rules guide, including changes in the last 12 months | `POST /api/plan` with `{"path": "rules"}` | `runRules` |

## Notes for integrating
- All endpoints stream NDJSON, one JSON object per line. `ndjson(url, body, onEvent)` in the page is the shared reader.
- Do not name a field `kind` in `_event(...)`: it collides with the function's own parameter. Map places use `category`.
- Claude model: `/api/map`, `/api/space` and `/api/help` use `MAP_MODEL` (default `claude-haiku-5-5`) for JSON extraction. The checklist, walkthrough and rules guide use `CLAUDE_MODEL`.
- Nominatim allows 1 request per second, so placing map pins takes about 1 second each. Keep the sleep in `map_stream`.
- Model output is shown with `esc()` or `DOMPurify`. Keep that if you restyle.
- `requirements.txt` adds `httpx`.
- The checklist only shows an official link if that URL appeared in the research.

## Rate limiting
`app.py` has a middleware that limits `POST /api/*` per visitor (default 20 an hour, 60 a day) and across all visitors (300 a day). Override with `RATE_LIMIT_HOURLY`, `RATE_LIMIT_DAILY`, `RATE_LIMIT_GLOBAL_DAILY`. Counters live in memory, so on a serverless host each instance counts separately: treat it as a brake and also set spend limits in the Anthropic and Tavily dashboards. The page shows the limit message instead of failing silently.

## Known gaps
- Customer hubs on the map often come back empty.
- Outreach advice only knows contact details that appear on the listing page. Social posts and search-result pages usually give none.
- Rental results include some social-media posts.
- "People & hiring" and "How to apply" tabs in the location panel are placeholders.
- Fees and form names come from search results and have not been checked against the agency pages.
