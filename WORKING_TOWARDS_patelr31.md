# Working towards: from "where?" to "apply here" (patelr31)

Track: Main Street. This is the direction I'm building. Meg's ideas live in her own doc; if our plans overlap, we talk before building the same thing twice.

## The idea
The launch plan answers *what do I need to do*. A founder's next question is *where do I do it*. I'm extending the app into a short path:

1. **Know the market** → see competitors on a map. *(built, branch `map-view`)*
2. **Find customers** → see farmers markets, schools, offices, BIDs, events near the spot. *(built, needs tuning: finds competitors well, customer hubs poorly)*
3. **Pick a location** → click a spot or neighborhood on the map.
4. **Find a space** → search for commercial space for rent or sale nearby, and which storefronts look vacant or newly opened/closed.
5. **Find people** → search for job postings and hiring signals in the area, and typical roles and pay for this business type.
6. **Move forward** → for the chosen address, explain how to apply and what rules apply there.

## The checklist must move people forward, not just inform
The launch checklist is a working tool, not a document. Built so far:
- Every step has: the first concrete action, documents to have ready, the official page to do it on, and which earlier steps it depends on.
- Tick steps off; progress bar; a "Next up" step; steps show "after step N" until their prerequisites are done. Progress is saved in the browser.
- **Walk me through it** on any step: reads the official page (Tavily Extract) and writes exact steps, documents, common mistakes and a ready-to-paste draft (for example a business description for a form).
- Never shown: a link or fee that the research did not contain.
Next: connect steps to the map ("this step needs a lease: find space"), reminders and deadlines, and filling forms' text for the founder to copy.

## Step 6 in detail: location-specific "how to apply"
- Zoning and whether this business type is allowed at that address (NYC zoning / PLUTO).
- Certificate of Occupancy and DOB requirements for the space and any build-out.
- Agency permits that depend on the location (DOHMH, DCWP, FDNY, SLA if alcohol: community board notice, distance rules).
- Lease basics a first-time renter should check, with a "verify with a lawyer" note.
- Ordered next steps with the agency, fee and source link. Same cited style as the launch plan.

## How it works (planned)
- **Tavily Search** for listings, job posts and local rules; **Tavily Extract** to read the full pages.
- **NYC Open Data** for structured facts that web search can't give reliably: zoning, building info, licensed businesses, health inspection results.
- **Claude** turns sources into a cited answer, and only states what the sources say ("verify with agency" otherwise).
- The map stays the home screen: selecting a marker or address opens a side panel with Space / People / How to apply.

## Status
| Piece | State |
|---|---|
| Three paths (Get started / Find customers & a location / Know the rules) | working locally, our own implementation of the idea |
| Actionable checklist: progress, next-up, blocked steps, walkthrough per step | working locally |
| Rules guide with "what changed in the last 12 months" | working locally (Tavily `time_range=year`) |
| Competitor map (Tavily + Claude + OpenStreetMap geocoding) | working on branch `map-view` |
| Customer hubs on map | partly working, needs prompt and query tuning |
| Location panel (click a marker or list item to open it) | working locally, panel has Space / People / How to apply tabs |
| Outreach helper per listing (`POST /api/outreach`) | working locally |
| API rate limiting | working locally |
| Space-for-rent search (`POST /api/space`) | working locally: Tavily search, Claude extracts listings with price, size and source link |
| Job and hiring search | not started |
| Location-specific apply and regulations | not started |

## How this fits with Meg's work
Decision (Dec 12): we take Meg's **ideas**, not her code. We reimplement them our own way instead of merging her files.
Meg's fork ([built-by-meg/ClaudeBuildDayNYC](https://github.com/built-by-meg/ClaudeBuildDayNYC), her doc: [WORKING_TOWARDS.md](https://github.com/built-by-meg/ClaudeBuildDayNYC/blob/main/WORKING_TOWARDS.md)) turns the homepage into three paths: getting started, finding customers, and local regulations (with recent changes). Her work is the **front door and the text guides**. Mine is the **map and the location-specific steps**.
- Her "finding customers" path is a written plan; my map shows the same idea on a map. They can sit side by side: the map as a tab or panel inside her customers path.
- Her regulations path (rules changed in the last 12 months) can feed my "How to apply" tab, so a chosen address gets both location rules and recent changes.
- Both of us edit `app.py` and `static/index.html`, so expect merge conflicts. Plan: merge her homepage first, then add the map and location panel on top.

## Log
- **2026-12-12** Map view built (competitors and customer hubs). Location panel and rental search built. Test: "bakery in Astoria" returned 7 real listings with asking rents ($3,800 to $12,000 per month), each linked to its source.
  - Known weakness: some sources are Facebook or Instagram posts, which are less reliable than broker sites. Next: prefer broker and listing sites, and show the source type.
  - Code is now on the fork: branch `three-paths` has everything; `map-view` has just the map.

- **2026-12-12** Three paths and actionable checklist built (branch `three-paths`, local). Tested: bakery in Astoria gave 14 checklist steps with dependencies; the walkthrough for the NYS sales tax step read the official DTF-17 instructions; the rules guide returned without errors. Not yet checked in a browser by a person.
- **2026-12-12** Made a local copy of Meg's fork to read it. Nothing of hers has been merged yet.

- **2026-12-12** Pushed `three-paths` and `map-view` to this fork. `INTEGRATION.md` on that branch lists each endpoint and the page function that goes with it, so features can be moved into the main UI one at a time. Also added a free-help card (8 programs for a bakery in Astoria) and the map now shows on the Get started tab.

- **2026-12-12** Map now finds spaces for rent on its own for the chosen area and shows them as blue pins (the address is geocoded), next to competitors and customer hubs. In a bakery-in-Astoria test, 8 listings came back and 5 had a located address; the rest show in the list only. Sai (`sainageshgowrabalaji`) is a collaborator on this fork.

- **2026-12-12** Added "How do I get this space?" on every listing: who to contact (only what the listing page shows, plus ways to find the owner or broker), questions to ask, a message to send, and lease advice including NYC's free Commercial Lease Assistance. Added API rate limiting so the app can go public. Test: a bakery listing in Astoria returned a full plan; it correctly said the listing page had no contact details.

- **2026-12-12** **Live:** https://nyc-business-launchpad.vercel.app (Vercel, built from branch `three-paths`). Rate limited: 20 calls an hour and 60 a day per visitor, 300 a day across everyone. Live test: a food-truck checklist in Bushwick returned 13 steps in 32 seconds. Limits are counted in memory per server instance, so they are approximate; spend limits should also be set in the Anthropic and Tavily dashboards. Redeploy after changes with `vercel deploy --prod` from the repo.

- **2026-12-12** Sai merged the team's features into the original repo's `main` (his UI and copilot, plus the map, space search, step walkthrough and outreach helper from this fork). The live site https://nyc-business-launchpad.vercel.app now runs that merged `main`. Live test: a food-truck plan for Astoria streamed in 26 seconds with no errors. The free-help card and the separate checklist endpoint from `three-paths` are not in the merged version.

- **2026-12-12** Deployment taken down: the Vercel project and the custom domain were removed, so the links above no longer work. Run the app locally with your own keys (see README).

## Open questions
- "Available positions": I'm reading this as **job openings in the area** (hiring and staffing). If we mean something else, change this doc.
- Rental listing sites often forbid scraping. Plan: search and cite with Tavily, link out to the listing, never copy listing content wholesale.
- Listings and permits change fast, so the app must always show the source link and date.

## Not legal or financial advice
The app gives guidance only. Founders must confirm requirements, fees and leases with the agency and a professional.
