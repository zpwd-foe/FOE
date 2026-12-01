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

Avoid em dashes in website text. Use 16px main text and at least 14px supporting
reading text; compact badges and chart labels may use smaller sizes.
