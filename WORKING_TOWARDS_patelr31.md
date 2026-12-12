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
| Competitor map (Tavily + Claude + OpenStreetMap geocoding) | working on branch `map-view` |
| Customer hubs on map | partly working, needs prompt and query tuning |
| Location panel (click a marker or list item to open it) | working locally, panel has Space / People / How to apply tabs |
| Space-for-rent search (`POST /api/space`) | working locally: Tavily search, Claude extracts listings with price, size and source link |
| Job and hiring search | not started |
| Location-specific apply and regulations | not started |

## Log
- **2026-12-12** Map view built (competitors and customer hubs). Location panel and rental search built. Test: "bakery in Astoria" returned 7 real listings with asking rents ($3,800 to $12,000 per month), each linked to its source.
  - Known weakness: some sources are Facebook or Instagram posts, which are less reliable than broker sites. Next: prefer broker and listing sites, and show the source type.
  - Code lives on local branch `map-view`; not pushed to the fork yet.

## Open questions
- "Available positions": I'm reading this as **job openings in the area** (hiring and staffing). If we mean something else, change this doc.
- Rental listing sites often forbid scraping. Plan: search and cite with Tavily, link out to the listing, never copy listing content wholesale.
- Listings and permits change fast, so the app must always show the source link and date.

## Not legal or financial advice
The app gives guidance only. Founders must confirm requirements, fees and leases with the agency and a professional.
