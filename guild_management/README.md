# GoE Guild Portal

This project provides `generate_treasury_report.py`, which creates:
- A guild-member PDF report (polished, visual, 2 pages)
- A technical Markdown report (detailed metrics and tables)

It also includes the no-runtime static GoE Guild Portal in `dashboard/`,
ready for Cloudflare Pages. The portal provides a home page, a treasury module,
an individual goods-contribution module, a member-anniversary module, and a resource library. The library
includes the Official GoE Guild Expedition Lottery Rules and an eight-day GBG
coin-trial field report. Treasury tools include
7/30/90-day period controls, age drill-downs, and a short goods watch list.
Contribution tools rank members using up to 30 days of positive goods records, including
building production and direct treasury contributions, and provide public
member-level aggregates. The most recent 500 contribution records per member and
aggregated guild-goods usage by purpose, good, and era are hidden behind a
client-side assigned-passcode prompt; this is a convenience gate, not secure
authentication, because the static data is delivered to the browser. Keep
Cloudflare Access enabled for real access control. Successful member validation
is remembered in session storage for the current browser tab, including across
period changes and same-tab navigation.
Bronze Age goods are excluded from the treasury balance using the same rule as
the PDF report.

## Prerequisites

- The shared `../CityAnalysis/.venv` environment with the project dependencies installed

## How To Run

From this folder:

```bash
../CityAnalysis/.venv/bin/python generate_treasury_report.py
```

This uses defaults:
- `--guild-name GoE`
- `--days 60`
- `--input-dir input`
- `--output-dir output`
- `--dip-threshold 110000`

## Static Dashboard

### Forge Hammer treasury and contribution export (recommended)

`export_forge_hammer_treasury.py` reuses Forge Hammer's real Chrome storage and
CSV exporters. The scheduled job and `--built-in-controls` start a dedicated
Chrome profile and drive Forge Hammer's built-in exporters over an inherited
DevTools pipe. The browser workflow uses the game's own requests and IDs.

For treasury balances, the browser workflow dispatches the game's own **open Guild
Treasury** action exactly once. Immediately beforehand it dispatches the game's
close-all-windows action once, which clears the visible window stack and queued
popups, then waits for window disposal to settle. It correlates Forge Hammer's
outgoing request and incoming response by the game-assigned request ID, waits
for the matching hourly and daily records, and exports `input/stats-YYYY-MM-DD.csv`. Because a
new Chrome profile begins with no Forge Hammer history, the launcher merges the
download into the longest compatible prior treasury CSV before rebuilding. A
current-day snapshot can therefore extend, but never replace, saved history.
The scheduled browser opens the market's official world selector directly
(`https://us0.forgeofempires.com/page/` for Yorkton). It waits up to two minutes
for a supported page to load. If Chrome reports `ERR_NETWORK_CHANGED` while
opening the selector, the launcher waits five seconds and retries in the same
tab, up to five times after the initial attempt. All six attempts share the
two-minute limit. If a supported page loads during a wait, the export continues
immediately. On the selection page it clicks the official
**Play** action once and selects the configured world display name (`Yorkton`
for `us24`) once before continuing. Both navigation steps are guarded against
repetition and persist only across that launched tab's redirects.

For contribution logs, the launcher reads the newest record timestamp from the
latest prior `input/guild-goods-contribution/GuildTreasury-*.csv` and subtracts
one hour. The workflow opens the game's Message Center once so its contribution
module is initialized, opens the official Guild Contribution window, resets
Forge Hammer's in-memory export log, and advances through 10-row pages in
order. Each page is requested once with the game client's own request ID. It
stops when the first row on the current page is at or before the overlap cutoff,
or when the server reports that no page remains, then invokes Forge Hammer's
Guild Treasury Export Log feature. The launcher validates and imports the file
as `input/guild-goods-contribution/GuildTreasury-YYYY-MM-DD.csv`.

Set up the dedicated Chrome profile as described under Daily automatic refresh
and deployment. With Forge Hammer enabled and the profile signed in to the
configured world, run:

```bash
../CityAnalysis/.venv/bin/python -B export_forge_hammer_treasury.py \
  --built-in-controls --close-running-profile
```

The manual diagnostic mode uses the unpacked extension in
`chrome/forge-hammer-treasury-exporter/`. In the chosen profile, open
`chrome://extensions`, enable Developer mode, and select the folder with
**Load unpacked**. Use `--live-debug` with this mode.

The command is intentionally fail-closed:

- If both of today's validated CSVs already exist, it skips Chrome and refreshes
  both dashboards from those local inputs. If only one exists, it requests only
  the missing export.
- It launches the browser once and triggers each required game action once.
  The startup retries apply only to loading the initial world selector.
  A failed login, treasury refresh, contribution page, or export ends the run.
- It exports only after Forge Hammer observes the matching response and stores
  its resource map in both the current-hour and current-day records.
- Contribution offsets must be `0, 10, 20, ...` with exactly one matching
  response each. If new records increase the server's total between pages, the
  companion removes only the exact page-boundary overlap proven by that increase.
  Boundary comparison ignores parsing-time milliseconds introduced by Forge
  Hammer's minute-label date parser; differences in seconds still fail the check.
  A shrinking count, a full-page shift, or an overlap mismatch fails closed
  instead of exporting ambiguous rows. Paging stops only at the requested
  overlap or when the response's total count proves that the server has no next
  page.
- It requires the 115-good Stellar Age: Discovery schema and a unique
  current-date row. During the one-age transition, the importer accepts only an
  exact 110-column prefix and appends five zeroes to older history rows.
- It requires Forge Hammer's **Guild Treasury Export Log** setting to be enabled.
- A failed or interrupted attempt is recorded in the Git-ignored, mode-600
  `.foe-forge-hammer-state.json`; another automatic attempt that day is refused.
  A user-authorized diagnostic retry requires the explicit
  `--allow-same-day-retry` flag and retains the previous attempt in the state file.

After saving `stats-YYYY-MM-DD.csv` directly under `input/` and
`GuildTreasury-YYYY-MM-DD.csv` under `input/guild-goods-contribution/`, the
command builds and validates both dashboards in private staging before replacing
the live output pair. Treasury uses the validated
current-date CSV. Contribution refresh merges every CSV in its input directory
because those exports are overlapping partial snapshots. Use `--no-refresh`
only when CSV download and validation are intentionally being separated from
dashboard generation; `--rebuild` remains as a compatibility alias.
Custom export destinations require `--no-refresh`; the paired builder expects
the standard project input directories.

The contribution CSVs do not provide transaction IDs, and observed timestamps
are minute-granular. A visible row signature is **not** a unique transaction
identifier. Identical-looking production rows can be legitimate and must not be
globally deduplicated. The browser workflow records passive page evidence: page
offsets, response counts, page request IDs, observed source timestamps, and row
order. Page request IDs identify requests, not transactions; local capture times
do not add precision to transaction times. This evidence makes no additional game
requests and does not authorize automatic row removal.

The evidence download is copied to private, Git-ignored `.foe-refresh/evidence/`
with mode 600. It contains player IDs but excludes names, cookies, headers, and
URLs; it is never included in the dashboard or published. The original JSON also
remains in the configured Downloads folder. If evidence cannot be saved, the
exporter records that fact and still requires exact CSV/treasury reconciliation.

Contribution generation reconciles signed log changes against treasury changes
for every good before publishing. A legacy export can repeat a same-amount
page fragment even when the server's total row count does not change. The
generator may exclude that fragment only when its exact signatures already
appear in the preceding 10 rows, all rows are positive building production for
one player and timestamp away from either capture boundary, and one unique
correction makes every good balance exactly. It never applies a numerical
tolerance, removes donations or usage, or guesses between different possible
transactions. Genuine repeated production is retained when inventory supports
it. Ambiguous or unexplained differences still stop the update.

The audit records the removed count and zero-based normalized-row indexes in
`inventoryAudit`, along with checksums of the original exports. Source CSVs are
never rewritten. The corrected canonical history is used by later refreshes;
rebuilding the same files reuses its matching audit.

When the contribution capture extends past the treasury response, the paired
builder automatically reconciles the signed records through the observed treasury
capture time. It checks the saved CSV and evidence checksums and reads the
browser timezone from the evidence, including evidence inherited by a
contribution-only retry. It never uses the treasury CSV's midnight date label as
the actual capture time. New exports record the treasury checksum immediately,
even if contribution collection later fails.

Later contribution records remain in the canonical history and dashboard totals.
The audit records their signed total and count as pending; the next treasury
audit includes them exactly once along with new records. Positive contributions
and negative usage are both preserved. This local recovery makes no game
requests and does not edit either CSV or synthesize treasury balances. All goods
must still balance exactly. Missing or changed evidence, transactions in an
ambiguous capture minute, and unexplained differences stop publication.

A later export can reveal distinct records from the previous export's final
minute. Recovery requires the checksum-matching, audited canonical baseline
and its observed treasury capture time within that minute, plus verified current
capture evidence. Every old boundary signature must retain its multiplicity;
each new signature must occur once. The generator accepts all new boundary
records only when their signed amounts explain every inventory difference
exactly. It never chooses a subset, infers repeated transaction identities, or
reopens older history. The audit records the recovered count and signed amount,
and later refreshes retain these records exactly once.

The private staging input manifest includes the exporter state and referenced
page evidence, so changed evidence invalidates a cached build. Keep the last-good
canonical contribution payload and private capture evidence for pending records.
If a saved pair failed with a capture-time mismatch, resume it using the command
below; supported cases recover automatically. Other failures still require
diagnosis. Do not delete the CSVs or bypass the audit to force a retry.

Use `--live-debug` for an explicitly authorized diagnostic attempt. It records
the one-shot navigation, game-assigned request IDs, matching responses, Forge
Hammer storage, pagination, and export milestones to a local
`foe-export-debug-*.json` download. Chrome remains open at the final success or
error state for manual inspection; the mode does not retry any game action.

Use `--dry-run` to validate the Chrome profile, Forge Hammer installation,
existing CSVs, and calculated contribution cutoff without opening the browser
or writing state. Browser paths, the profile directory, download directory, and
timeout can be overridden with the optional settings documented in
`.env.foe.example`. Each requested CSV download has a 20-minute timeout by
default; `FOE_FORGE_HAMMER_TIMEOUT_SECONDS` accepts 30 through 1200 seconds.

### Daily automatic refresh and deployment

`automation/run_daily_refresh.py` is the fail-closed orchestration entry point
for unattended updates. A scheduled run requires a clean `main` branch that
exactly matches `origin/main`, runs the offline test suite before touching the
game, invokes the Forge Hammer exporter exactly once in download-only mode, validates both generated
datasets, and permits changes only under `dashboard/` plus the two source data
payloads. When publishing is enabled, it creates a generated-data-only `FOE-30`
commit and pushes it so Cloudflare Pages can deploy the refreshed dashboard.

Before an export, the runner gracefully closes a stale Chrome process only
when that process was launched with the configured automation data directory
and profile. It refuses to close Chrome processes that do not match
both settings. A failed login, unresolved Chrome profile conflict, export,
validation, commit, or push ends that day's scheduled run and produces a local
notification. `KeepAlive` and `RunAtLoad` are deliberately disabled in the
LaunchAgent. Before publishing, the runner also compares the rebuilt treasury
dates with the previously published payload and refuses any update that drops a
historical snapshot. Logs and the process lock are local and ignored by Git.

#### Checkpoints and safe recovery

Download, paired build, validation, and publishing are separate stages.
The paired build copies and fingerprints the sibling Prime & Post runtime under
`../GBAnalysis/future-updates/gb-prestige/dist/` along with the portal source.
Its manifest and assets remain available in the private recovery workspace;
changes to that build invalidate saved validation before publication.

Failures report the stage, reason, and last recorded successful run. A failure before
joint validation leaves the existing dashboard untouched. Promotion uses
recoverable backups; interrupted file moves are rolled back on recovery. This
is not an atomic multi-file filesystem swap, so a local file server could see a
brief gap during promotion. Remote publication happens only after validation,
in one generated-data commit. Unexpected user edits stop automatic recovery.

For a failed scheduled run whose two CSVs were saved:

```bash
../CityAnalysis/.venv/bin/python -B automation/run_daily_refresh.py --resume
```

Add `--publish` when publication is intended. A publishing-stage checkpoint
requires `--resume --publish`; if a commit succeeded but its push failed, this
pushes the same verified commit without rebuilding or exporting again. Diverged
history, unexpected staged changes, and a missing privacy hook require review.
Resume never launches Chrome, downloads missing CSVs, retries game actions, or
force-pushes. Commit a code fix before resuming the strict scheduled workflow.
Preflight accepts a last-good dashboard even when new CSVs are awaiting processing;
post-build validation still requires every available contribution CSV.

For a saved pair without a daily-run checkpoint, or to test a code fix locally:

```bash
../CityAnalysis/.venv/bin/python -B automation/build_pair.py \
  --csv input/stats-YYYY-MM-DD.csv --check-only
```

Remove `--check-only` to promote the validated local result. File checksums bind
recovery to the inputs, build code, and outputs; unchanged verified checkpoints
can be reused. The matching dated contribution CSV must exist. Neither command
edits the source CSVs. `.foe-refresh/` retains snapshots, backups, and build logs;
`.foe-daily-refresh.json` retains the daily checkpoint. Both are local-only and
Git-ignored. Keep these for a failed run until recovery is complete; older run
directories can then be archived manually. They are not automatically deleted.

#### Separate automation checkout (opt-in)

To keep development edits from blocking the scheduled job, first commit and
push the safeguards, then prepare a fresh directory **outside** the development
repository:

```bash
../CityAnalysis/.venv/bin/python -B automation/prepare_checkout.py \
  --destination /absolute/path/to/foe-automation
```

The helper clones `origin/main`, carries over the existing privacy pre-push hook,
and copies only ignored CSV inputs, `.env.foe`, browser-attempt state, and a
completed daily checkpoint with private permissions. It preserves the
no-repeat-game-attempt guard. It does not
copy a browser profile, migrate an unfinished daily checkpoint, install a job,
or launch Chrome. Resolve any pending publish in the original checkout first.
Uncommitted development files and staged changes stay in the source checkout;
the helper never copies them or changes the source index. The source branch
must still match `origin/main` so the deployed code is known.

Only a checkout created with the helper's `.foe-isolated-checkout.json` marker
can automatically fast-forward to newer `origin/main` commits. It requires a
clean repository, refuses local commits or divergence, and restarts the runner
with the updated code before validation or game access. Development checkouts
and saved-checkpoint recovery retain the strict branch-equality check.

Validate the clone with `--validate-only`, then explicitly reinstall the same
LaunchAgent label with `--project-dir` pointing to its `guild_management`
folder and an existing Python environment. Preserve your actual current schedule
when setting `--hour`/`--minute`; the example below is not a migration default.
Keep only one scheduled job. The clone deliberately does not auto-merge code:
after future code pushes, update its clean `main` with `git pull --ff-only` before
the next run. Divergence stops the job rather than discarding local work.

The scheduled exporter uses a dedicated Chrome data directory. Add these
local-only settings to `.env.foe`:

```dotenv
FOE_CHROME_USER_DATA_DIR=~/.foe-automation-chrome
FOE_CHROME_PROFILE_DIRECTORY=Default
FOE_WORLD_NAME=Yorkton
```

Open that profile once for setup:

```bash
open -na "Google Chrome" --args \
  --user-data-dir="$HOME/.foe-automation-chrome" \
  --profile-directory=Default
```

Install Forge Hammer in that profile, enable its **Guild Treasury Export Log**
setting, sign in to the configured world, then quit that Chrome instance. If Chrome
prompts for automatic downloads when exporting, allow them for the configured
world so its CSVs and capture evidence can be saved. The scheduled launcher
uses the dedicated profile and leaves other Chrome instances open.

Validate the complete scheduled path without making a game request:

```bash
../CityAnalysis/.venv/bin/python -B automation/run_daily_refresh.py --validate-only
```

Install the daily 2:15 AM local-time job with automatic generated-data
publishing:

```bash
../CityAnalysis/.venv/bin/python -B automation/install_launch_agent.py \
  --hour 2 --minute 15
```

Installation replaces the same LaunchAgent if it already exists, but never
starts it immediately. Use `--no-publish` for local-only dashboard generation,
or `--uninstall` to unload and remove the job.

### Direct game download

`sync_foe_treasury.py` logs in to Forge of Empires, downloads the current
guild-treasury snapshot and recent overlapping treasury transactions, and then
rebuilds both dashboard datasets. The overlap is intentional: contribution
exports are merged and deduplicated by the existing generator.

The treasury output mirrors Forge Hammer's Statistics export. It takes the
authoritative goods IDs and names from `StartupService.getData.goodsList`,
stores the `ClanMain` treasury resource map as a daily snapshot, fills omitted
resource IDs with zero, and writes `stats-YYYY-MM-DD.csv` in the same
semicolon-delimited format while retaining the existing daily history.

Create the local credential file once:

```bash
cp .env.foe.example .env.foe
chmod 600 .env.foe
```

Fill in `FOE_USERNAME` and `FOE_PASSWORD` in `.env.foe`. `FOE_WORLD` defaults
to `us24`. The credential file is ignored by Git, must not be committed, and is
parsed directly rather than sourced by a shell. Login cookies stay in memory
for the duration of the command.

On every run, the sync reads the exact ForgeHX bundle referenced by the logged-in
game page and extracts its client version and request-signature secret. It does
not use cached or hard-coded fallback values. If the bundle cannot be loaded or
parsed, the command stops before sending any game API request. Optional
`FOE_CLIENT_VERSION` and `FOE_SIGNATURE_SECRET` values are safety assertions:
the command aborts if either one differs from the live bundle.

Validate authentication without writing data:

```bash
../CityAnalysis/.venv/bin/python -B sync_foe_treasury.py --login-only
```

Send exactly one startup gateway request and write a permission-restricted,
Git-ignored diagnostic record containing only redacted protocol metadata:

```bash
../CityAnalysis/.venv/bin/python -B sync_foe_treasury.py --gateway-probe
```

Download only the current treasury snapshot using the startup, clan, and
treasury gateway sequence, then exit before any contribution request:

```bash
../CityAnalysis/.venv/bin/python -B sync_foe_treasury.py --treasury-only
```

Download both CSVs and rebuild the portal:

```bash
../CityAnalysis/.venv/bin/python -B sync_foe_treasury.py
```

Use `--download-only` to stop after writing the input CSVs. The treasury file
keeps the accumulated daily history and replaces today's row when rerun. The
contribution file contains a configurable overlap with existing history so a
rerun remains deterministic. Optional settings are documented in
`.env.foe.example`.

Build the portal from the templates and content in `site/` without changing
treasury data:

```bash
../CityAnalysis/.venv/bin/python build_dashboard.py
```

Refresh the dashboard after adding a treasury export to `input/`:

```bash
../CityAnalysis/.venv/bin/python generate_treasury_dashboard.py
```

Refresh contribution records after adding a `GuildTreasury-*.csv` export to
`input/guild-goods-contribution/`:

```bash
../CityAnalysis/.venv/bin/python generate_contribution_dashboard.py
```

Contribution exports are non-cumulative snapshots and may overlap. The refresh
script merges every CSV in that directory, removes duplicate transactions both
within and across files, and lets the newest overlapping copy supply the current
player display name. Do not remove older exports or select only the newest file
for a normal refresh.

The refresh script selects the newest CSV by modified time, writes
`site/data/treasury-data.js`, and rebuilds every portal page. Source assets stay
under `site/`; the deployable `dashboard/` directory contains only
content-fingerprinted CSS, JavaScript, data, icons, and responsive banner files.
This lets browsers cache assets efficiently without showing an older dashboard
after a deployment.
The Member Contributions page embeds its 30-day overview in the HTML and loads
a compact pre-aggregated summary for range changes and search. Detailed transaction
history is capped to the most recent 500 contributions in each fingerprinted
per-member JSON file and is fetched only after that member's passcode is
accepted, keeping raw history off the initial page-loading path.
The script supports both the older comma-delimited exports and the current
semicolon-delimited FoE export format. The contribution dashboard offers 3-,
7-, and 30-day windows, using the available history when it contains fewer than
30 days.

Treasury data is operational guild information. Protect the deployed dashboard
with a Cloudflare Access policy before adding a public custom domain. Static
headers prevent indexing, but they do not authenticate visitors.

### Cloudflare Pages deployment

The production portal is served from the root of `https://goe.z301.uk/`. Use
these Cloudflare Pages build settings:

```text
Build command: [leave empty]
Build output directory: dashboard
Root directory: guild_management
```

The committed `dashboard/` directory is the complete, deploy-ready site. Portal
links and fingerprinted assets are intentionally rooted at `/`. The included
`dashboard/_redirects` file permanently redirects old `/guild-management/...`
bookmarks to their corresponding root URLs, while `dashboard/_headers` defines
the production security and caching policy. The generated top-level `404.html`
also prevents Cloudflare Pages from treating missing asset paths as SPA routes
and returning the portal HTML with an incorrect MIME type. HTML responses use
`Cache-Control: no-transform` so Cloudflare does not inject an analytics beacon
that conflicts with the portal's strict Content Security Policy. Run the local
build and commit its generated dashboard files before deploying because
Cloudflare does not run a build command in this configuration.

In the Cloudflare dashboard, add `goe.z301.uk` under the Pages project's
**Custom domains** settings. If the `z301.uk` zone is managed by the same
Cloudflare account, Cloudflare creates the required DNS record during setup.

For a local preview:

```bash
../CityAnalysis/.venv/bin/python -m http.server 8001 --directory dashboard
```

Portal routes:

- `/` — Guild Portal home
- `/treasury/` — live treasury dashboard
- `/treasury/contributions/` — individual guild goods contribution rankings and member drill-downs
- `/contributions/` — compatibility redirect to the Treasury contribution section
- `/members/` — member join dates and guild anniversaries
- `/tools/` — guild tools
- `/tools/gb-prime-post/` — Great Building priming calculator and promotion messages
- `/resources/` — guild resource library
- `/resources/guild-chronicle/` — chapter index, with a reserved first chapter
- `/resources/guild-chronicle/chapter-2/` — 3 Point’s dinosaur race, finish-line panorama, and interactive seating guide
- `/resources/road-efficiency/` — illustrated guide to road efficiency and space-saving city layouts
- `/resources/guild-expedition-lottery-rules/` — lottery rules
- `/resources/foe-tools-copper-gold-rate-setup/` — illustrated FOE Tools setup, priming, and promotion-message guide

Track all Guild Chronicle updates in [FOE-60](https://zpwd.atlassian.net/browse/FOE-60).

### Great Building Prime & Post

The Tools navigation and homepage card open `/tools/gb-prime-post/`. It uses the
same tested build as `GBAnalysis/future-updates/gb-prestige`, including all GOE
rates, treasury routing, the final-flip reserve, and the sniping warning. Names
and light/dark choices are stored only in the visitor's browser. Each tab remembers
its own player name, GB and target level across refreshes. New tabs start from the
last completed setup with a nonblank name and valid level, saved locally between
visits; refreshing another tab does not change that default. Existing saved names
migrate automatically. These fixed-size storage entries replace earlier values.
Its compact cost dataset loads independently of treasury and contribution data.

To update the tool, run `npm run build` in the prestige project, then rebuild
this portal. `portal_tools.py` imports only the tool's fingerprinted dependencies
from that checked-in `dist/`, checks their hashes, and reuses the portal emblem.
It does not duplicate the calculation source or load the full prestige explorer.
Theme initialization uses a small external script before paint, preserving the
portal's existing Content Security Policy. The calculator uses the shared portal
header template with Tools active, including the mobile menu. Its theme toggle
sits beside the calculator title, preserving the standard header layout.

Resource metadata lives in `site/resources.json`; policy text lives in
`site/content/`. Add a resource entry and an HTML content fragment to extend
the library without changing the shared navigation or page layout.
Use `"layout": "guide"` for instructional resources that share the article
layout without policy labels or a policy review banner. Guide screenshots live
in `site/assets/resources/`; the builder fingerprints these assets and resolves
`{{filename_with_underscores_asset}}` tokens in resource content. The Copper and
Gold guide uses the supplied document's four annotated screenshots and its
1.90 Copper / 1.10 Gold example, with percentage inputs of 90 and 10. Embedded
screenshots use 768, 1280, and 2048 pixel WebP variants through `srcset`; later
screenshots load lazily, and each image opens at full resolution when selected.

The homepage combines treasury balances, member contributions, and the next
guild anniversary in one overview, followed by the resource library. Its
anniversary spotlight uses the shared roster and Eastern-time anniversary
model, refreshing when the date changes or the page becomes visible again.

### Member join dates and anniversaries

`/members/` shows current members, recorded join dates, years with the guild,
today's anniversaries, and the next celebrations. The roster defaults to join
date, oldest first, with unknown dates last. Search and filters include
members whose dates are unknown and former members. Former members do not appear
in upcoming celebrations. The calendar follows `America/New_York`; February 29
anniversaries fall on February 28 in non-leap years. First anniversaries occur
after a full year. A festive guild banner and anniversary medallions highlight
upcoming celebrations. The page does not send messages or schedule notifications.

The initial shared roster was imported on 2026-10-29 from the
[Foestats guild page](https://foestats.com/us/us24/guilds/2516), using its
45 listed current members: 42 recorded join dates and three unknown dates
(Icarus the Great, King Glenn 69, and Lilchick989). The source header reports
46 members, but its member list and API contain 45; no extra member was inferred.
The guild summary in that response was dated 2026-10-28.

On 2026-10-29, guild leadership confirmed Icarus the Great joined on
2026-09-22, King Glenn 69 joined on 2026-04-02, Twogelius joined on
2024-02-26, WeRBorg joined on 2022-03-10, Lilchick989 joined on
2026-07-12, and 3 Point joined on 2018-03-01. These manually confirmed dates supersede the Foestats values;
preserve them in future imports. GinnyR (player ID `857244717`) was added on
2026-10-29 with a confirmed join date of 2026-10-15. At that point, all 46 current
members had known join dates.

On 2026-11-06, the roster was refreshed against Foestats data dated 2026-11-05.
Oliveboy, Messalina 5303 the Fair, and The High Jackel were marked as former
members after their departures were confirmed in the source's previous-member
list. Their records and join dates remain available under the former-member
filter. Foestats lists 42 current members while its guild summary reports 43;
GinnyR is still absent from its player data, so the leadership-confirmed record
was retained. The shared roster now has 43 current members and three former
members, with all join dates, stable IDs, names, and taglines preserved.
Their departure dates are recorded in Eastern Time: The High Jackel on
2026-10-31, Messalina 5303 the Fair on 2026-11-02, and Oliveboy on 2026-11-04.
The former-member view shows only Member, Joined, and Departed columns. In the
all-members view, former members show their departure date in the membership
details instead of years together or an upcoming anniversary.

On 2026-11-07, the roster was refreshed against Foestats data dated 2026-11-06.
Princess Pomp (`14711031`) and Tawatinaw (`852613367`) were added with join
dates of 2026-11-05 in Eastern Time. No new departures were found. The source
lists 44 current members and its guild summary reports 45; retaining GinnyR's
leadership-confirmed record gives 45 current members and three former members,
all with known join dates. Existing join dates, IDs, taglines, and earlier-date
flags were preserved.

On 2026-11-17, the roster was refreshed against Foestats data dated 2026-11-17.
Rolf Joergensen (`857297839`) was added with a join date of 2026-11-16, and
Tawatinaw was marked as a former member with a departure date of 2026-11-10
(Eastern Time). The source lists all 45 current members, including GinnyR.
The shared roster has 45 current members and four former members, all with known
join dates. Existing confirmed dates, IDs, and taglines were preserved.

On 2026-11-17, guild leadership confirmed SirWalter929 (`15857412`) joined on
2018-07-01. This date supersedes the Foestats value and removes his earlier-date
uncertainty flag; preserve this confirmed date in future imports.

The 2026-11-24 refresh added Robear of Alaska (`9973727`) from the 2026-11-23
Foestats snapshot. Guild leadership added Mealla (`17468393`) and cleared
Robear’s tagline. Both members joined on 2026-11-23. The roster has 47 current
members and four former members.

On 2026-11-30, the roster was refreshed against Foestats data dated 2026-11-30.
Octavius XV (`10230638`) was added with a join date of 2026-11-28. No new
departures were found. The shared roster has 48 current members and four former
members. Historical date differences caused by the retired Eastern conversion
were reviewed and preserved under the existing date policy.

On 2026-12-10, the roster was refreshed against Foestats data dated 2026-12-10.
BlaQuenest (`857332837`) was added with a join date of 2026-12-10. Princess Pomp
was marked as former with a departure date of 2026-12-01; GinnyR and Rolf
Joergensen departed on 2026-12-08. Guild leadership confirmed that Bulgoki
(`852925920`) deleted his city and departed on 2026-12-10. His recorded join date
remains 2024-11-07. WeRBorg's reserved entry remains unchanged despite source
departure evidence. The source lists 44 current members. Including Borg gives
45 current roster members and eight former members, all with known join dates. Existing
confirmed dates, names, taglines, and historical date anchors were preserved.

On 2026-12-24, the [Foestats guild page](https://foestats.com/us/us24/guilds/2516)
listed 44 current members, including Lilchick989. JudgeJuryAGDAPros
(`21124462`) joined on 2026-12-24. Foestats dates 427troy's return to
2026-12-20. [ScoreDB's guild history](https://foe.scoredb.io/US24/Player/854838909/History)
records the return on 2026-12-22 and shows no intervening guild. Keep the
original 2026-02-14 join date for 427troy (`854838909`).
[Tiberius the Fisher](https://foe.scoredb.io/US24/Player/19909277/History)
left on 2026-12-22. Leadership confirmed that lord pea (`856113398`) deleted
his city and departed on 2026-12-09, one day before Bulgoki. Including
WeRBorg's reserved seat, the roster has 45 current members and ten former
members. All current join dates are known.

The refresh checked all 44 current and 258 previous member rows on Foestats.
Of the previous members, 223 had player IDs. The 35 unidentified departures
were all dated 2026-08-22 or earlier. The browser displayed midnight UTC dates
on the previous evening in Eastern time. The conversion back to calendar dates
matched all 39 comparable joins and 222 comparable departures in the saved
2026-12-10 data.

Leadership reserved WeRBorg’s (`852268218`) seat during his educational field
trip to Corner Bar. Keep him current with `seatReserved: true`, preserving his
2022-03-10 join date and original tagline, even if a later source lists a
departure. His approved `statusNote` is:
“🎓 On an educational field trip to Corner Bar. His seat is saved, but GoE’s
venison stew and two kinds of apple pie depend on his grades. No pressure,
Borg; the forks are watching.” Preserve the reservation and note until leadership
changes them; the note appears beneath his tagline in the roster.

The importer preserves complete reserved entries, including Borg's, even if a
candidate changes or omits them. Only an explicit user instruction permits
`import_member_roster.py --override-reserved-seat 852268218 <reviewed-file>`
to change his entry. Ordinary refresh or publish requests do not override it.

Theoutdoorsman71 retains the recorded join date of 2019-06-22 with
`joinedOnMayBeEarlier: true`. The date links to the footnote “Actual join
date may be earlier than recorded.” Preserve this flag in future imports.

Foestats membership fields (`join_date` and `left_date`) encode calendar dates
as midnight UTC. Preserve their UTC calendar date when importing; converting
these values to Eastern Time incorrectly subtracts one day. On 2026-11-17,
leadership confirmed Rolf Joergensen joined that day, so his anniversary anchor
was corrected from 2026-11-16 to 2026-11-17. New imports use
`member_roster.foestats_membership_date`; actual snapshot/capture timestamps
still use timezone conversion. The anniversary UI continues to use Eastern Time.
Previously stored dates and leadership overrides remain stable unless explicitly
corrected; do not shift every existing date automatically. Earlier refresh notes
above describe the old import convention. Game player IDs identify members
independently of names.

Do not infer join dates from the first contribution or the first observed
record. Leave unknown dates blank. When a member returns after a break spent
entirely without a guild, keep their original GoE join date for anniversaries.
Verify the break through the player's guild history or leadership confirmation.
If the member joined another guild or the history is unclear, check with
leadership before changing the recorded date.

The Members page is read-only and always displays the published shared roster.
It provides search, filtering, and sorting, with no roster editing or message-copy controls.
Older browser drafts are ignored and are not modified or deleted.

Guild taglines appear beneath member names in the roster and anniversary cards
when available. Fourteen were transcribed from the five screenshots in
`input/member_tag_line/` on 2026-10-29, preserving their spelling, punctuation,
and emojis. The screenshots show ranks 1–32 and 39–46; ranks 33–38 are absent.
Only visible taglines were added, matched to existing members by name. Keep the
screenshots as local source material; they are not published with the dashboard.

Maintain join dates and membership in `site/data/members.json`, or use the
command-line importer below with a reviewed roster JSON file. Stable record IDs
survive name changes; optional game player IDs help identify members.

To publish a reviewed roster, use the project's configured Python environment:

```bash
../CityAnalysis/.venv/bin/python -B import_member_roster.py /path/to/goe-members-YYYY-MM-DD.json
../CityAnalysis/.venv/bin/python -B build_dashboard.py
../CityAnalysis/.venv/bin/python -B -m unittest discover -s tests -p 'test_*.py'
node --test tests/test_anniversaries.js
```

The importer validates before writing `site/data/members.json`. Commit that
source file with the rebuilt `dashboard/` assets when publication is requested.
Daily treasury builds retain the member module and its roster through the shared
site build. The source schema is
version 1 with `guildName`, `timeZone`, and `members`; each member has a unique
`id`, `name`, optional `playerId` (text), optional `tagline` (up to 200 characters),
`joinedOn` (ISO date or null), and `status` (`current` or `former`).
An optional boolean `joinedOnMayBeEarlier` marks a recorded join date with the
shared earlier-date footnote. Former members
also have `departedOn` (ISO date or null when unknown). A recorded departure must
be on or after the join date and cannot be in the future; current members cannot
have a departure date. Taglines are
rendered as plain text; omitted or blank values leave no empty label. The roster uses the existing portal access
policy; do not include private notes.

## Common Examples

Run with a custom guild name:

```bash
../CityAnalysis/.venv/bin/python generate_treasury_report.py --guild-name "GoE"
```

Run a different window:

```bash
../CityAnalysis/.venv/bin/python generate_treasury_report.py --guild-name "GoE" --days 30
```

Run against a specific CSV:

```bash
../CityAnalysis/.venv/bin/python generate_treasury_report.py --csv "input/guild-treasury-daily (6).csv"
```

Use a custom dip threshold:

```bash
../CityAnalysis/.venv/bin/python generate_treasury_report.py --dip-threshold 125000
```

## Input Rules

- The script reads the latest `*.csv` in `input/` by modified time unless `--csv` is provided.
- Bronze Age goods are always excluded from all calculations:
  - `Wine`, `Dye`, `Marble`, `Lumber`, `Stone`
- Goods-level CSV is recommended.
- Optional mapping file for goods-to-age:
  - `input/good-age-map.csv` with headers: `Good,Age`
  - If missing, the script attempts to infer age groups by FoE goods column order.

## Output Files

Files are written to `output/` and include guild name + analysis date range:

- PDF:
  - `<guild-slug>-guild-treasury-report-<YYYYMMDD>-to-<YYYYMMDD>-<days>d.pdf`
- Technical Markdown:
  - `<guild-slug>-guild-treasury-report-<YYYYMMDD>-to-<YYYYMMDD>-<days>d-technical.md`

Example:
- `goe-guild-treasury-report-20251218-to-20260216-60d.pdf`
- `goe-guild-treasury-report-20251218-to-20260216-60d-technical.md`

## Script Options

```text
--guild-name      Guild name shown in report title and filename
--input-dir       Folder containing treasury CSV files
--csv             Specific CSV file to analyze
--days            Analysis window in days (default: 60)
--output-dir      Folder to write reports
--good-age-map    Optional Good->Age mapping CSV
--dip-threshold   Threshold for low-stock goods list (default: 110000)
```

### Text readability and punctuation

Use 16px main body text and form inputs, with at least 14px for explanatory
notes, descriptions, dates, and supporting text. Compact badges, chart labels,
and decorative markers may use 12px. Membership notes use a 1.5 line height.
Check desktop and mobile layouts after changes. Avoid em dashes in published
text, including status notes and empty-value placeholders.
