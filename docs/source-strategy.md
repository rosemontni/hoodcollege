# Source And Disambiguation Strategy

## Identity Target

This project covers **Hood College in Frederick, Maryland** only.

The strongest positive disambiguation signals are:

- `hood.edu`
- `hoodathletics.com`
- article text explicitly naming `Hood College`
- article text naming the Hood Blazers or linking to the campus domain
- article text referencing `401 Rosemont Ave.`

A Frederick dateline or the word “Blazers” alone is insufficient. A link or a match can still be incidental. Treat the archive as a discovery aid.

## Collection and verification

Hood News and Stories each have a current listing window and an archive cursor. The weekly sitemap audit independently checks both sections against [Hood’s sitemap](https://www.hood.edu/sitemap.xml). It reports missing URLs in `data/summary/sitemap-audit.json`. The sitemap can include stale pages or omit old articles, so its totals differ from the historical database. Check gaps before treating them as missed articles.

The [Hood Athletics RSS directory](https://hoodathletics.com/rss_feeds.aspx) lists the general feed and 20 team feeds. An article can appear in several. Store one article per URL, using the last matching feed in configuration order for attribution. Team counts describe this attribution, not the complete publication record of each team. Recaps favor the article text over statistics and navigation. Reprocess older sports stories to apply the improved name and school matching.

[The Blue and Grey](https://theblueandgrey.com/) provides a student perspective on campus events. Frederick Pulse, Radio Free Hub City and Frederick Chamber Insights provide publisher search feeds. Check the full RSS post as well as the summary for campus references. DC News Now's Frederick County feed and the city and county announcements use a keyword check before fetching. For these sources a second check examines the article itself. Preserve meaningful query parameters such as CivicAlerts IDs and remove tracking tags.

## Additional venues to evaluate

- Compare the public campus calendar with news coverage to find guest lectures, exhibitions and arts performances. Track cancellations and event dates separately from publication dates.
- Check city and county meeting agendas for campus planning, grants and partnerships. Link each finding to the agenda item and distinguish proposals from decisions.
- Look for faculty publications through Crossref or OpenAlex, matching Hood by affiliation and a persistent institution identifier. Keep publications separate from news and use DOI deduplication.
- Check the college library’s public digital collections for gaps before online archives began. Preserve issue dates, page references and OCR uncertainty.

## Source tiers

### Tier 1: official institutional sources

- `https://www.hood.edu/news`
- `https://www.hood.edu/discover/stories`
- `https://www.hood.edu/campus-events`
- official Hood pages for named campus programs, talks, theatre, and academic initiatives when they publish person-rich updates

### Tier 2: official athletics sources

- `https://hoodathletics.com/news`
- team pages and recaps that identify student-athletes, coaches, and athletics staff

### Tier 3: selective local media

This tier is now appropriate because the official-source pipeline is in place. Prefer direct site feeds or site-search feeds over broad scraping.

Other local feeds and search listings include the following.

- Frederick News-Post search results for `hood college`
- WFMD
- WFRE
- Key 103 / WAFY

### Tier 4: social and community discussion

Use only sources that expose stable public item URLs.

Current active social candidate:

- Reddit search feeds for Hood College and Hood Blazers queries

Current deferred social candidates:

- Facebook public pages
- Instagram public profiles

These Meta surfaces should remain deferred until we have a platform-specific adapter or API-backed access path that yields stable post URLs and reliable post text.

Google News is useful for monitoring discovery gaps, but it should not become a primary ingestion source until publisher URLs can be resolved reliably from Google News wrapper links.

## Negative Disambiguation Signals

Reject or down-rank items when the page refers to:

- another institution with `Hood` in the name
- non-college organizations, businesses, or places named `Hood`
- articles lacking any Frederick or Hood College campus context
- result pages, tag pages, schedule pages, or roster indexes with no article narrative

## Article Inclusion Rules

An article is eligible when it satisfies at least one strong Hood-specific signal and does not trigger a negative disambiguation rule.

Preferred article types:

- institutional news releases
- campus event announcements or recaps
- athletics recaps and athlete recognition stories
- academic program spotlights
- partnership announcements
- faculty expert features
- student achievement stories

## Person Categories To Capture

- student
- student-athlete
- faculty
- staff
- administrator
- alumnus or alumna
- board member
- guest speaker
- visitor
- community partner
- donor
- coach
- recruiter or admissions contact

## Per-Person Capture Rules

For each person mention, record:

- full displayed name
- role category
- article-specific role text
- department, office, team, program, class year, major, or hometown when present
- source article URL
- publication date
- short note describing how the person appears in the article

## Storytelling Rule

Daily discovery writing should read like a short factual story, not a bullet dump. It should connect people through the events, programs, games, recognitions, and partnerships that brought them into the day’s coverage.

## Connection Rule

Weekly connection discovery should be evidence-led. Favor:

- co-appearance in the same article
- shared department or office
- shared athletic team
- shared academic program
- shared event participation
- direct quote or stated relationship

Avoid speculative connections based only on name proximity.
