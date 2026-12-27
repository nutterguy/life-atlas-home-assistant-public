# Changelog

Notable user-visible changes to Life Atlas are recorded here. Home Assistant
displays this file when an app update is available.

## 0.21.0

- Create people, places, trips and chapters before linking events. Add tags and dated evidence from the event form.
- Require calendar dates in YYYY-MM-DD format, consistent with Windows and Android.

## 0.20.0

- Open large timelines in smaller pages and create a Transfer ZIP containing only the database and linked media.
- Keep Android contact links when merging duplicate people.

## 0.19.1

- Merging duplicate people now keeps Android contact links on the surviving person.

## 0.19.0

- External links on an event now appear as branded chips at the top of the page, beside the date, place, people and trip, instead of only in the list at the foot of the page.
- Hovering a pin on the Places map now names the place and the country it is in.
- Each place card is now watermarked with the outline of its country rather than the same pin icon on every card.
- Country flags are now drawn from bundled graphics, so Windows shows real flags instead of two-letter boxes.

## 0.18.3

- Life Atlas now reports its real version when started outside the add-on wrapper, instead of a fixed placeholder that had fallen twelve releases behind.

## 0.18.2

- Made every clickable card — events, years, places, trips, diary entries, month headings and people summaries — a real control that can be reached with Tab, opened with Enter or Space and announced as a button.
- Life Atlas now runs as an unprivileged account inside the add-on container instead of as root.
- The Life Atlas data directory, database, exports and backups are now created so that only their owner can read them.
- Google Photos connection problems are now explained in the add-on log instead of failing silently.

## 0.18.1

- Fixed connector web-interface links to use Home Assistant's working app route.
- Styled the connector web-interface link consistently with the surrounding actions.

## 0.18.0

- Link a durable WhatsApp conversation to an existing Life Atlas person without
  copying messages or creating timeline events.
- Show and update that identity link alongside nearby-message evidence review.

## 0.17.2

- Recovered direct-chat names from archived incoming-message identity when WhatsApp's chat metadata has no usable name.
- Added **Show nearby messages** to WhatsApp evidence results, with five messages on either side and explicit selection of any useful surrounding message.
- Added the same bounded, read-only conversation context to the private agent API without automatically promoting any message into Life Atlas.

## 0.17.1

- Logged unexpected connector failures with their traceback while keeping internal details out of HTTP responses.
- Made every dialog close button announce itself as **Close** to assistive technology.
- Made toast messages screen-reader-visible and kept them on screen for six seconds.
- Honoured the operating system's reduced-motion setting and enlarged relationship markers to the minimum accessible target size.
- Made relationship lanes, event dots and labels operable with a keyboard and gave each dot an accessible name.
- Removed the hidden, non-functional sidebar pin control now that the Home Assistant layout keeps the sidebar expanded.

## 0.17.0

- Connectors configure themselves. Life Atlas finds the connector apps installed alongside it, registers each under the identity the connector declares, and pairs with it to obtain its key. There is no address to look up, no key to copy and no identifier to get right. **Find connectors** on the Sources page repeats the search on demand, and it also runs quietly at start-up.
- A connector found for the first time is switched on, because one that is installed should simply work. Once you have touched its switch, that decision is yours and discovery never overrides it.

## 0.16.2

- Fixed the WhatsApp archive connector reporting **Incompatible**. Life Atlas registered it under an identifier the connector does not use, and the registry correctly refused a connector whose declared identity did not match its registration. The registration is corrected in place on upgrade, so a stored connector key and the on/off switch survive; nothing needs re-entering.
- Fixed the **Open web UI** link on a connector card, which was missing the trailing slash Home Assistant's app pages expect.

## 0.16.1

- A connector card in **Sources** now links straight to that connector's own Home Assistant page, so managing one no longer means leaving Life Atlas and finding the app yourself. The link appears once the connector records its app slug; the WhatsApp archive is set up for it already, and the slug is editable under **Configure** because its prefix differs between a locally installed app and a repository-installed one.

## 0.16.0

- Connectors are now plug-ins you manage. The new **Sources** view lists every connector as a card: switch it on or off, see its state, address and versions, check it on demand, and search its archive without promoting anything. Adding a connector no longer needs a code change.
- The WhatsApp archive is a separate Home Assistant app again, installed from the Life Atlas Connectors repository. Life Atlas no longer bundles the WAHA bridge, so a WhatsApp problem can no longer stop the timeline, and the Life Atlas image is much smaller. Reviewed WhatsApp evidence still works exactly as before, through the connector.
- Connector addresses and the keys Life Atlas holds for them are stored in `/data/connectors.sqlite3`, separate from your life record, so they never enter a backup, a CSV export or a snapshot moved between editions. A key is write-only and is never shown again once saved.

**Upgrading from 0.15.x:** your existing archive is not lost. Updating Life Atlas leaves the add-on's data directory intact, so the durable archive, pairing state and credentials are still under `/data/whatsapp` in the Life Atlas app; 0.16.0 simply stops using them. The archive app expects the same layout one level up (`/data/whatsapp/archive` becomes `/data/archive`, and likewise for `waha`, `secrets` and `runtime-config.json`), so the contents can be copied across rather than re-paired. Install **Life Atlas WhatsApp Archive** as a local app, copy the data over before first start, then paste its connector key into **Sources → WhatsApp archive** and switch the connector on. Do not remove the Life Atlas app or delete `/data/whatsapp` until the archive app reports the expected message counts. See `docs/WHATSAPP.md`.

## 0.15.0

- Added a five-stage WhatsApp evidence workflow inside Life Atlas: search the durable archive, select messages, draft and review an event, then explicitly create it with immutable evidence excerpts.
- Kept archive searches non-durable until promotion, re-fetched selected messages server-side, limited each event to 20 messages, and preserved stable source IDs and content hashes for replay protection.
- Defaulted WhatsApp-derived events to uncertain review rather than treating message text as proof of attendance.

## 0.14.4

- Prevented demonstration chapters from being inserted into existing timelines that have no chapters.
- Corrected the documented agent API key variable and removed a stale build-file reference.

## 0.14.3

- Replaced the first-run sample timeline with fully synthetic records. The sample data now lives in `sample-seed.json` rather than being embedded in the application, so it is easy to inspect and replace.
- Sample data is still only written to a database that has no events of its own; existing timelines are untouched by this update.

## 0.14.2

- Fixed WAHA startup on older Home Assistant x86-64 hosts that do not provide the CPU features required by an unused WPPConnect image-processing dependency.
- Kept the incompatible image-processing path disabled and fail-closed; Life Atlas continues to use only WAHA NOWEB with message sending denied.

## 0.14.1

- Fixed Life Atlas startup by isolating the Google Photos MCP port setting so it no longer overrides WAHA's private loopback port.
- Added a container startup smoke test to catch bundled-service failures before release.

## 0.14.0

- Added an integrated, read-only WhatsApp archive powered by pinned WAHA NOWEB.
- Added QR linking, chat inventory, automatic archived-chat exclusion, per-chat include/exclude controls, and explicit confirmation before durable message storage.
- Added historical reconciliation, ongoing message capture, immutable message revisions, source-neutral search/change access, and a durable SQLite archive under `/data/whatsapp`.
- Kept WAHA and connector services loopback-only, denied message sending, and excluded only rebuildable WAHA message staging from Home Assistant backups.

## 0.13.2

- Added this Home Assistant-visible changelog.
- Made repository validation reject a release when its version has no changelog entry.
- Added changelog maintenance to the documented release workflow.

## 0.13.1

- Fixed Google Photos MCP readiness detection before the first Google sign-in.
- The Photos screen now recognises the running MCP service while it is waiting for OAuth, allowing **Connect MCP** to start the authorization flow.

## 0.13.0

- Added the write-capable, bearer-key Life Atlas agent API for safe event creation, evidence attachment, search, and detail retrieval.
- Upgraded the database to schema version 2 with durable ingestion provenance, idempotency, audit history, and richer evidence metadata.
- Hardened multi-source ingestion against replay duplicates, invalid date ranges, malformed pagination, connector outages, and protocol mismatches.
- Added the persistent Google Photos MCP service alongside the existing Google Photos Picker workflow.
- Preserved Google Photos OAuth state under the Home Assistant app data directory and kept the service private behind Ingress.
- Improved database restore safety, backup retention, media validation, and startup ordering.
- Fixed responsive layouts, confidence rendering, map tiles, timeline filtering, and several frontend accessibility and security issues.

