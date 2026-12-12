"""NYC Business Launchpad.

Type a business idea + NYC neighborhood -> Tavily pulls current rules from official
NYC/NYS sources and the local market -> Claude writes a cited, step-by-step launch plan.
"""

import asyncio
import json
import os
from typing import AsyncIterator

import anthropic
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from tavily import TavilyClient

load_dotenv()

MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
# Small, fast model for the map's structured extraction.
MAP_MODEL = os.getenv("MAP_MODEL", "claude-haiku-5-5")
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
GEO_HEADERS = {"User-Agent": "NYCBusinessLaunchpad/0.1 (Claude Build Day hackathon)"}

# Official sources we want Tavily to prioritize for permits/licenses/rules.
OFFICIAL_DOMAINS = [
    "nyc.gov",
    "nyc-business.nyc.gov",
    "on.nyc.gov",
    "ny.gov",
    "tax.ny.gov",
    "dos.ny.gov",
    "sla.ny.gov",
    "agriculture.ny.gov",
    "irs.gov",
    "sba.gov",
]

tavily = TavilyClient(api_key=os.environ.get("TAVILY_API_KEY", ""))
claude = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY

app = FastAPI(title="NYC Business Launchpad")
app.mount("/static", StaticFiles(directory="static"), name="static")


class PlanRequest(BaseModel):
    idea: str  # e.g. "open a bakery in Astoria, Queens"
    path: str = "rules"  # which guide to write; the launch checklist has its own endpoint


def _event(kind: str, **data) -> str:
    return json.dumps({"type": kind, **data}) + "\n"


def _search(query: str, official: bool, max_results: int = 5, time_range: str | None = None) -> list[dict]:
    kwargs = dict(query=query, search_depth="advanced", max_results=max_results)
    if time_range:
        kwargs["time_range"] = time_range
    if official:
        kwargs["include_domains"] = OFFICIAL_DOMAINS
    try:
        return tavily.search(**kwargs).get("results", [])
    except Exception as e:  # keep the demo alive if one query fails
        print(f"[tavily search failed] {query}: {e}")
        return []


def _extract(urls: list[str]) -> dict[str, str]:
    if not urls:
        return {}
    try:
        res = tavily.extract(urls=urls)
        return {r["url"]: r.get("raw_content") or "" for r in res.get("results", [])}
    except Exception as e:
        print(f"[tavily extract failed]: {e}")
        return {}


RULES_PROMPT = """You are NYC Business Launchpad. A founder wants to know which rules apply to their business and what
has changed lately. You get research from official NYC/NYS sources and recent news.

Write in Markdown, plain language, with these sections:
## What applies to you
A table: rule or license | agency | what it requires | fee or renewal if the sources say | citation like [3].
## What changed in the last 12 months
Bullets, newest first. Each: the date if the source gives one, what changed, who it affects, what the founder should do, citation.
If the sources show no recent change, say so plainly.
## Coming up
Deadlines, proposed rules and public-comment periods to watch, with citations.
## Common violations
Violations and fines the sources mention for this kind of business, with citations.

Rules: only state facts that appear in the sources; otherwise say "verify with agency". Never invent dates, fees or fines.
Guidance, not legal advice. End with one line telling the founder to confirm with the agency."""


async def plan_stream(idea: str, path: str = "rules") -> AsyncIterator[str]:
    yield _event("status", message="Searching official NYC sources with Tavily...")

    queries = [
        (f"NYC rules licenses and inspections that apply to {idea}", True),
        (f"NYC new rules changes 2026 small business {idea}", True),
        (f"New York State and NYC new law small business owners compliance deadline {idea}", False),
        (f"NYC common violations fines {idea}", True),
    ]
    results_lists = await asyncio.gather(
        *[asyncio.to_thread(_search, q, official, 5, "year" if i < 3 else None) for i, (q, official) in enumerate(queries)]
    )

    # De-duplicate sources, keep order.
    sources: list[dict] = []
    seen = set()
    for results in results_lists:
        for r in results:
            if r["url"] in seen:
                continue
            seen.add(r["url"])
            sources.append({"title": r.get("title", r["url"]), "url": r["url"], "content": r.get("content", "")})
    sources = sources[:18]

    yield _event("status", message=f"Found {len(sources)} sources. Reading the top official pages with Tavily Extract...")

    official = [s["url"] for s in sources if any(d in s["url"] for d in OFFICIAL_DOMAINS)][:4]
    extracted = await asyncio.to_thread(_extract, official)
    for s in sources:
        if s["url"] in extracted and extracted[s["url"]]:
            s["content"] = extracted[s["url"]][:6000]

    yield _event(
        "sources",
        sources=[{"n": i + 1, "title": s["title"], "url": s["url"]} for i, s in enumerate(sources)],
    )
    yield _event("status", message="Claude is writing your rules guide...")

    research = "\n\n".join(
        f"[{i + 1}] {s['title']}\nURL: {s['url']}\n{s['content']}" for i, s in enumerate(sources)
    )
    user_msg = f"Founder's idea: {idea}\n\n<research>\n{research}\n</research>"

    # Stream Claude's answer token by token. The sync stream runs in a thread so we don't block the loop.
    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def run_claude():
        try:
            with claude.messages.stream(
                model=MODEL,
                max_tokens=16000,
                output_config={"effort": "low"},  # fast enough for a live demo
                system=RULES_PROMPT,
                messages=[{"role": "user", "content": user_msg}],
            ) as stream:
                for text in stream.text_stream:
                    loop.call_soon_threadsafe(queue.put_nowait, ("text", text))
                final = stream.get_final_message()
                if final.stop_reason == "refusal":
                    loop.call_soon_threadsafe(queue.put_nowait, ("error", "Claude declined this request."))
        except Exception as e:
            loop.call_soon_threadsafe(queue.put_nowait, ("error", f"Claude error: {e}"))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, ("done", None))

    loop.run_in_executor(None, run_claude)
    while True:
        kind, payload = await queue.get()
        if kind == "done":
            break
        if kind == "text":
            yield _event("text", delta=payload)
        else:
            yield _event("error", message=payload)
    yield _event("done")


@app.post("/api/plan")
async def plan(req: PlanRequest):
    return StreamingResponse(plan_stream(req.idea.strip()[:300], req.path), media_type="application/x-ndjson")


# ---------------------------------------------------------------------------
# Local market & customer map
# ---------------------------------------------------------------------------

PARSE_PROMPT = """Extract from the founder's idea: the business type, the NYC neighborhood, and the borough.
Return ONLY JSON like {"business": "bakery", "neighborhood": "Astoria", "borough": "Queens"}.
Use an empty string for anything not stated."""

MAP_PROMPT = """You are a local market analyst helping an NYC small-business founder. You get web research and a
business idea. Extract REAL places that help the founder (a) know the local market: direct competitors in or near the
neighborhood, and (b) find customers: customer hubs such as farmers markets, street fairs, business improvement
districts, schools, hospitals, office clusters, transit hubs, community organizations and recurring events.

Return ONLY JSON, no prose:
{"summary": "2-3 sentences on the local market and best ways to reach customers, with [n] citations",
 "places": [{"name": "...", "kind": "competitor" or "customer_hub",
             "address": "street address or intersection in NYC exactly as in the sources, else empty string",
             "why": "one short sentence", "source_n": <number of the source>}]}

Rules: only include places named in the sources. Never invent an address. Skip places you cannot locate in NYC.
At most 6 competitors and 6 customer hubs."""


def _claude_json(system: str, user: str, max_tokens: int) -> dict:
    try:
        msg = claude.messages.create(
            model=MAP_MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        text = "".join(b.text for b in msg.content if b.type == "text")
        return json.loads(text[text.index("{") : text.rindex("}") + 1])
    except Exception as e:
        print(f"[claude json failed]: {e}")
        return {}


def _geocode(query: str, center: tuple[float, float] | None = None) -> tuple[float, float] | None:
    """Look up a place with OpenStreetMap Nominatim; with a center, restrict to ~5 km around it."""
    params = {"q": query, "format": "json", "limit": 1, "countrycodes": "us"}
    if center:
        lat, lon = center
        d = 0.06
        params.update(viewbox=f"{lon - d},{lat + d},{lon + d},{lat - d}", bounded=1)
    try:
        r = httpx.get(NOMINATIM_URL, params=params, headers=GEO_HEADERS, timeout=15)
        r.raise_for_status()
        hits = r.json()
        return (float(hits[0]["lat"]), float(hits[0]["lon"])) if hits else None
    except Exception as e:
        print(f"[geocode failed] {query}: {e}")
        return None


_geo_lock = asyncio.Lock()


async def _geocode_limited(query: str, center: tuple[float, float] | None = None):
    """Geocode while honoring Nominatim's 1 request/second limit across all concurrent requests."""
    async with _geo_lock:
        result = await asyncio.to_thread(_geocode, query, center)
        await asyncio.sleep(1.1)
    return result


async def map_stream(idea: str) -> AsyncIterator[str]:
    yield _event("status", message="Locating your neighborhood...")
    parsed = await asyncio.to_thread(_claude_json, PARSE_PROMPT, idea, 200)
    business = parsed.get("business") or idea
    hood = parsed.get("neighborhood") or "New York City"
    borough = parsed.get("borough") or ""
    place = f"{hood}, {borough}".strip(", ")

    center = await asyncio.to_thread(_geocode, f"{place}, New York")
    if not center:
        yield _event("error", message=f"Couldn't find '{place}' on the map.")
        yield _event("done")
        return
    yield _event("center", lat=center[0], lon=center[1], label=place)

    yield _event("status", message=f"Searching for {business} competitors and customers near {hood}...")
    queries = [
        f"{business} shops stores in {place} NYC address",
        f"{place} NYC farmers markets street fairs business improvement district events",
        f"{place} NYC schools hospitals offices foot traffic customers for a {business}",
    ]
    results_lists = await asyncio.gather(*[asyncio.to_thread(_search, q, False, 6) for q in queries])
    sources, seen = [], set()
    for results in results_lists:
        for r in results:
            if r["url"] not in seen:
                seen.add(r["url"])
                sources.append({"title": r.get("title", r["url"]), "url": r["url"], "content": r.get("content", "")})
    sources = sources[:15]

    yield _event("status", message=f"Claude is picking real places out of {len(sources)} sources...")
    research = "\n\n".join(
        f"[{i + 1}] {s['title']}\nURL: {s['url']}\n{s['content'][:1500]}" for i, s in enumerate(sources)
    )
    data = await asyncio.to_thread(
        _claude_json, MAP_PROMPT, f"Business idea: {idea}\nNeighborhood: {place}\n\n<research>\n{research}\n</research>", 3000
    )
    yield _event(
        "summary",
        text=data.get("summary", ""),
        sources=[{"n": i + 1, "title": s["title"], "url": s["url"]} for i, s in enumerate(sources)],
    )

    placed = 0
    for p in (data.get("places") or [])[:12]:
        if not isinstance(p, dict) or not p.get("name"):
            continue
        kind = "competitor" if p.get("kind") == "competitor" else "customer_hub"
        yield _event("status", message=f"Placing {p['name']} on the map...")
        coords = None
        if p.get("address"):
            coords = await _geocode_limited(f"{p['address']}, New York", center)
        if not coords:
            coords = await _geocode_limited(f"{p['name']}, {place}, New York", center)
        if not coords:
            continue
        n = p.get("source_n")
        url = sources[n - 1]["url"] if isinstance(n, int) and 1 <= n <= len(sources) else ""
        placed += 1
        yield _event(
            "place", name=p["name"], category=kind, address=p.get("address", ""),
            why=p.get("why", ""), url=url, lat=coords[0], lon=coords[1],
        )
    yield _event("done", placed=placed)


@app.post("/api/map")
async def map_view(req: PlanRequest):
    return StreamingResponse(map_stream(req.idea.strip()[:300]), media_type="application/x-ndjson")


# ---------------------------------------------------------------------------
# Location panel: space for rent near a chosen place
# ---------------------------------------------------------------------------

SPACE_PROMPT = """You help an NYC founder who is considering a location. You get web research about commercial space
for rent or lease near a chosen spot. Extract real listings or listing pages and any rent benchmarks.

Return ONLY JSON, no prose:
{"summary": "2-3 sentences on what space is available and typical asking rents near here, with [n] citations. If the sources
 give no rent figures, say 'verify asking rents with a broker'.",
 "listings": [{"title": "...", "address": "street address or cross streets if in the source, else empty",
               "price": "asking rent exactly as written in the source, else empty",
               "size": "square footage exactly as written in the source, else empty",
               "note": "one short sentence on why it fits or what to check", "source_n": <number of the source>}]}

Rules: only include what the sources say. Never invent prices, sizes or addresses. A listing site's search page for the
area is acceptable as a listing if it names the area. At most 8 listings."""


class SpaceRequest(BaseModel):
    idea: str  # the founder's original idea, for business type
    name: str  # place the founder clicked
    address: str = ""
    neighborhood: str = ""  # e.g. "Astoria, Queens"
    lat: float | None = None  # map center, used to put listings on the map
    lon: float | None = None


async def space_stream(req: SpaceRequest) -> AsyncIterator[str]:
    anchor = req.address or f"{req.name}, {req.neighborhood}".strip(", ")
    area = req.neighborhood or "New York City"
    yield _event("status", message=f"Searching for commercial space near {req.name}...")
    queries = [
        f"commercial retail storefront space for rent near {anchor} NYC",
        f"{area} NYC storefront lease asking rent per square foot for a small business",
        f"vacant storefront available for lease {area} NYC {req.idea}",
    ]
    results_lists = await asyncio.gather(*[asyncio.to_thread(_search, q, False, 6) for q in queries])
    sources, seen = [], set()
    for results in results_lists:
        for r in results:
            if r["url"] not in seen:
                seen.add(r["url"])
                sources.append({"title": r.get("title", r["url"]), "url": r["url"], "content": r.get("content", "")})
    sources = sources[:14]

    yield _event("status", message=f"Claude is reading {len(sources)} sources for listings...")
    research = "\n\n".join(
        f"[{i + 1}] {s['title']}\nURL: {s['url']}\n{s['content'][:1500]}" for i, s in enumerate(sources)
    )
    data = await asyncio.to_thread(
        _claude_json,
        SPACE_PROMPT,
        f"Founder's idea: {req.idea}\nChosen spot: {anchor}\n\n<research>\n{research}\n</research>",
        3000,
    )
    if not data.get("listings"):  # the extraction occasionally comes back empty; try once more
        data = await asyncio.to_thread(
            _claude_json,
            SPACE_PROMPT,
            f"Founder's idea: {req.idea}\nChosen spot: {anchor}\n\n<research>\n{research}\n</research>",
            3000,
        )
    yield _event(
        "space_summary",
        text=data.get("summary", ""),
        sources=[{"n": i + 1, "title": s["title"], "url": s["url"]} for i, s in enumerate(sources)],
    )
    count = 0
    for l in (data.get("listings") or [])[:8]:
        if not isinstance(l, dict) or not l.get("title"):
            continue
        n = l.get("source_n")
        url = sources[n - 1]["url"] if isinstance(n, int) and 1 <= n <= len(sources) else ""
        count += 1
        coords = None
        addr = str(l.get("address") or "")
        if req.lat is not None and req.lon is not None and addr and "no street number" not in addr.lower():
            coords = await _geocode_limited(f"{addr}, New York", (req.lat, req.lon))
        yield _event(
            "listing", title=l["title"], address=addr, price=l.get("price", ""),
            size=l.get("size", ""), note=l.get("note", ""), url=url,
            lat=coords[0] if coords else None, lon=coords[1] if coords else None,
        )
    yield _event("done", listings=count)


@app.post("/api/space")
async def space(req: SpaceRequest):
    req.idea, req.name, req.address, req.neighborhood = (
        req.idea[:300], req.name[:200], req.address[:200], req.neighborhood[:100],
    )
    if req.lat is not None and not (40.4 < req.lat < 41.0 and -74.3 < (req.lon or 0) < -73.6):
        req.lat = req.lon = None  # outside NYC: don't geocode
    return StreamingResponse(space_stream(req), media_type="application/x-ndjson")


# ---------------------------------------------------------------------------
# Actionable launch checklist + per-step walkthrough
# ---------------------------------------------------------------------------

CHECKLIST_PROMPT = """You are NYC Business Launchpad. Turn the research into an ACTIONABLE launch checklist: every step must
tell the founder what to do first, not just what exists.

Output JSON Lines: exactly one JSON object per line, no prose, no code fences, 8 to 14 steps in the order to do them.
Each object has these keys:
{"title": "imperative step, e.g. Register for NYS sales tax",
 "agency": "agency name",
 "fee": "from the sources, else verify with agency",
 "time": "from the sources, else verify with agency",
 "action": "one or two sentences: the first concrete thing to do",
 "prepare": ["documents or info to have ready", "..."],
 "apply_url": "official page or form URL copied from the sources where the founder does this, else empty string",
 "depends_on": [1-based numbers of earlier steps that must be finished first, or empty],
 "source_n": <number of the source this step relies on>}

Cover business formation, EIN, NYS sales tax Certificate of Authority, the permits, licenses and inspections for this
specific business, DOB signage or build-out if relevant, and insurance. Only use facts and URLs from the sources."""

STEP_HELP_PROMPT = """You are NYC Business Launchpad coaching a first-time founder through ONE step of opening a business.
You get the step, and text from the official page where they do it (may be empty).

Write short, concrete Markdown with these sections:
## Before you start
What to gather: documents, numbers, logins.
## Do it
Numbered steps on the website or at the office. Use the page text for exact names of forms, buttons and fees.
## Mistakes to avoid
Two or three, only if the sources support them.
## Ready to paste
A short draft the founder can paste or say: for example a business description for the form, or a script for a call
to the agency. Skip this section if it does not apply.
## After you finish
What they receive and what step comes next.

Rules: only state fees, times and form names that appear in the step or the page text; otherwise say "check the page".
Do not claim to submit anything for them."""


class ChecklistRequest(BaseModel):
    idea: str


class StepHelpRequest(BaseModel):
    idea: str
    title: str
    agency: str = ""
    action: str = ""
    apply_url: str = ""
    prepare: list[str] = []


async def checklist_stream(idea: str) -> AsyncIterator[str]:
    yield _event("status", message="Searching official NYC sources with Tavily...")
    queries = [
        (f"NYC permits and licenses required to {idea}", True),
        (f"NYC Department of Health DCWP inspection requirements {idea}", True),
        ("New York State sales tax certificate of authority register new business NYC", True),
        (f"how to apply register {idea} NYC business portal official form", True),
        (f"NYC business formation EIN insurance requirements {idea}", False),
    ]
    results_lists = await asyncio.gather(*[asyncio.to_thread(_search, q, o) for q, o in queries])
    sources, seen = [], set()
    for results in results_lists:
        for r in results:
            if r["url"] not in seen:
                seen.add(r["url"])
                sources.append({"title": r.get("title", r["url"]), "url": r["url"], "content": r.get("content", "")})
    sources = sources[:16]

    yield _event("status", message=f"Found {len(sources)} sources. Reading the top official pages...")
    official = [s["url"] for s in sources if any(d in s["url"] for d in OFFICIAL_DOMAINS)][:4]
    extracted = await asyncio.to_thread(_extract, official)
    for s in sources:
        if extracted.get(s["url"]):
            s["content"] = extracted[s["url"]][:5000]
    yield _event("sources", sources=[{"n": i + 1, "title": s["title"], "url": s["url"]} for i, s in enumerate(sources)])
    yield _event("status", message="Claude is building your checklist...")

    research = "\n\n".join(f"[{i + 1}] {s['title']}\nURL: {s['url']}\n{s['content']}" for i, s in enumerate(sources))
    user_msg = f"Founder's idea: {idea}\n\n<research>\n{research}\n</research>"
    urls = {s["url"] for s in sources}

    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def emit(line: str):
        line = line.strip()
        if not line.startswith("{"):
            return
        try:
            loop.call_soon_threadsafe(queue.put_nowait, ("step", json.loads(line)))
        except json.JSONDecodeError:
            pass

    def run_claude():
        try:
            buf = ""
            with claude.messages.stream(
                model=MODEL, max_tokens=8000, output_config={"effort": "low"}, system=CHECKLIST_PROMPT,
                messages=[{"role": "user", "content": user_msg}],
            ) as stream:
                for text in stream.text_stream:
                    buf += text
                    while "\n" in buf:
                        line, buf = buf.split("\n", 1)
                        emit(line)
            emit(buf)
        except Exception as e:
            loop.call_soon_threadsafe(queue.put_nowait, ("error", f"Claude error: {e}"))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, ("done", None))

    loop.run_in_executor(None, run_claude)
    count = 0
    while True:
        kind, payload = await queue.get()
        if kind == "done":
            break
        if kind == "error":
            yield _event("error", message=payload)
            continue
        if not isinstance(payload, dict) or not payload.get("title"):
            continue
        n = payload.get("source_n")
        source_url = sources[n - 1]["url"] if isinstance(n, int) and 1 <= n <= len(sources) else ""
        apply_url = payload.get("apply_url") or ""
        if apply_url not in urls:  # never show a link the research did not contain
            apply_url = ""
        count += 1
        deps = [d for d in (payload.get("depends_on") or []) if isinstance(d, int) and 1 <= d < count]
        prep = [str(x) for x in (payload.get("prepare") or []) if x][:6]
        yield _event(
            "step", n=count, title=str(payload["title"]), agency=str(payload.get("agency", "")),
            fee=str(payload.get("fee", "")), time=str(payload.get("time", "")), action=str(payload.get("action", "")),
            prepare=prep, apply_url=apply_url, source_url=source_url, depends_on=deps,
        )
    yield _event("done", steps=count)


@app.post("/api/checklist")
async def checklist(req: ChecklistRequest):
    return StreamingResponse(checklist_stream(req.idea.strip()[:300]), media_type="application/x-ndjson")


async def step_help_stream(req: StepHelpRequest) -> AsyncIterator[str]:
    page = ""
    # Only read official pages, so this endpoint can't be used to make Tavily fetch arbitrary URLs.
    if req.apply_url.startswith("https://") and any(d in req.apply_url for d in OFFICIAL_DOMAINS):
        yield _event("status", message="Reading the official page...")
        got = await asyncio.to_thread(_extract, [req.apply_url])
        page = (got.get(req.apply_url) or "")[:8000]
    yield _event("status", message="Claude is writing your walkthrough...")
    user_msg = (
        f"Founder's idea: {req.idea}\nStep: {req.title}\nAgency: {req.agency}\nFirst action: {req.action}\n"
        f"Prepare: {', '.join(req.prepare)}\nOfficial page: {req.apply_url or 'none'}\n\n<page>\n{page}\n</page>"
    )
    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def run_claude():
        try:
            with claude.messages.stream(
                model=MODEL, max_tokens=4000, output_config={"effort": "low"}, system=STEP_HELP_PROMPT,
                messages=[{"role": "user", "content": user_msg}],
            ) as stream:
                for text in stream.text_stream:
                    loop.call_soon_threadsafe(queue.put_nowait, ("text", text))
        except Exception as e:
            loop.call_soon_threadsafe(queue.put_nowait, ("error", f"Claude error: {e}"))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, ("done", None))

    loop.run_in_executor(None, run_claude)
    while True:
        kind, payload = await queue.get()
        if kind == "done":
            break
        yield _event("text", delta=payload) if kind == "text" else _event("error", message=payload)
    yield _event("done")


@app.post("/api/step-help")
async def step_help(req: StepHelpRequest):
    req.idea, req.title, req.action = req.idea[:300], req.title[:200], req.action[:500]
    req.apply_url, req.prepare = req.apply_url[:500], [p[:200] for p in req.prepare[:6]]
    return StreamingResponse(step_help_stream(req), media_type="application/x-ndjson")


# ---------------------------------------------------------------------------
# Free help resources
# ---------------------------------------------------------------------------

HELP_PROMPT = """You help an NYC founder find FREE or low-cost help. From the research, extract real programs and
organizations: NYC Small Business Services, NYC Business Solutions centers, SCORE and SBA counseling, legal clinics,
neighborhood business associations and similar.

Return ONLY JSON, no prose:
{"resources": [{"name": "...", "what": "one sentence on what they help with",
                "how": "how to get that help: call, book online, walk in, or apply (only if the source says how)",
                "cost": "free, low-cost or unknown", "source_n": <number of the source>}]}

Rules: only include programs named in the sources. Never invent phone numbers, addresses or prices. At most 8."""


class HelpRequest(BaseModel):
    idea: str
    neighborhood: str = ""


async def help_stream(req: HelpRequest) -> AsyncIterator[str]:
    area = req.neighborhood or "New York City"
    yield _event("status", message="Looking for free help...")
    queries = [
        (f"NYC Small Business Services free help starting a business {req.idea}", True),
        (f"NYC Business Solutions center free services {area}", True),
        (f"free small business counseling mentoring SCORE SBA {area} NYC", False),
        (f"free legal help small business owners NYC {req.idea}", False),
    ]
    results_lists = await asyncio.gather(*[asyncio.to_thread(_search, q, o, 5) for q, o in queries])
    sources, seen = [], set()
    for results in results_lists:
        for r in results:
            if r["url"] not in seen:
                seen.add(r["url"])
                sources.append({"title": r.get("title", r["url"]), "url": r["url"], "content": r.get("content", "")})
    sources = sources[:14]
    research = "\n\n".join(
        f"[{i + 1}] {s['title']}\nURL: {s['url']}\n{s['content'][:1200]}" for i, s in enumerate(sources)
    )
    data = await asyncio.to_thread(
        _claude_json, HELP_PROMPT, f"Founder's idea: {req.idea}\nArea: {area}\n\n<research>\n{research}\n</research>", 2500
    )
    count = 0
    for r in (data.get("resources") or [])[:8]:
        if not isinstance(r, dict) or not r.get("name"):
            continue
        n = r.get("source_n")
        url = sources[n - 1]["url"] if isinstance(n, int) and 1 <= n <= len(sources) else ""
        count += 1
        yield _event(
            "resource", name=str(r["name"]), what=str(r.get("what", "")), how=str(r.get("how", "")),
            cost=str(r.get("cost", "")), url=url,
        )
    yield _event("done", resources=count)


@app.post("/api/help")
async def help_resources(req: HelpRequest):
    req.idea, req.neighborhood = req.idea[:300], req.neighborhood[:100]
    return StreamingResponse(help_stream(req), media_type="application/x-ndjson")


@app.get("/")
async def index():
    return FileResponse("static/index.html")
