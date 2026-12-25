# Guild portal instructions

Use the dedicated Chrome profile named `codex` for all FOE browser work,
including previews, tests, and screenshots. Launch with both
`--user-data-dir="$HOME/.foe-automation-chrome"` and
`--profile-directory="Profile 8"`. Verify those settings before reusing a browser.

## Borg's reserved seat

Preserve WeRBorg's entire roster entry (player ID `852268218`) during automatic
updates. His seat is reserved during his educational field trip to Corner Bar.
Keep his name, membership status, join date, tagline, reserved-seat flag, and
approved status note unchanged unless the user specifically instructs a change
to his entry. Absence, departure evidence, name changes, and source taglines do
not override this instruction.

Use `import_member_roster.py` to import reviewed roster updates; its default
behavior preserves complete reserved entries, even if a candidate omits them.
Use `--override-reserved-seat 852268218` only when the user explicitly authorizes
changing Borg's entry. Normal roster-refresh and publish requests do not grant
that authorization.

## Members missing from Foestats

On every roster refresh, review the helper's `retainedMissing` list. If a
current roster member is missing from Foestats and has no confirmed departure,
ask the user to verify that member's status and departure date before changing
the entry. Always prompt for these cases, including possible city deletions.
Keep the entry current while waiting and continue with confirmed changes.

## Returning members

When a member rejoins GoE after a break and stayed guildless the entire time,
keep their original GoE join date for anniversaries. Match by player ID and
verify the gap using guild history or leadership confirmation. If the member
joined another guild or the history is unclear, ask leadership before changing
the recorded join date.

Avoid em dashes in website text. Use 16px main text and at least 14px supporting
reading text; compact badges and chart labels may use smaller sizes.
