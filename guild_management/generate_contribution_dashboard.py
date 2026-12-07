#!/usr/bin/env python3
"""Build the static contribution-record data used by the GoE Guild Portal."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
from collections import Counter
from itertools import chain
from pathlib import Path
from typing import Sequence

from build_dashboard import DEFAULT_CONTRIBUTION_DATA_SOURCE, publish_dashboard
from capture_evidence import load_capture_context
from generate_treasury_dashboard import age_mapping, read_export as read_treasury_export


REQUIRED_COLUMNS = (
    "Player ID",
    "Player name",
    "Era",
    "Good",
    "Amount",
    "Message",
    "Date/Time",
)
TRANSACTION_ID_COLUMN = "Transaction ID"
CONTRIBUTION_DATA_PREFIX = "window.CONTRIBUTION_DATA = "
CONTRIBUTION_FILENAME_RE = re.compile(r"^GuildTreasury-(\d{4}-\d{2}-\d{2})\.csv$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Refresh static guild-contribution data from a GuildTreasury export."
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=Path("input/guild-goods-contribution"),
    )
    parser.add_argument(
        "--csv",
        type=Path,
        help="Use only this CSV instead of merging every export in the input directory.",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_CONTRIBUTION_DATA_SOURCE)
    parser.add_argument("--guild-name", default="GoE")
    parser.add_argument(
        "--audit-baseline-contribution",
        type=Path,
        help=(
            "Use this earlier contribution capture as the closed-history baseline for "
            "the newest CSV. Requires both treasury audit arguments."
        ),
    )
    parser.add_argument(
        "--audit-baseline-treasury",
        type=Path,
        help="Treasury snapshot paired with --audit-baseline-contribution.",
    )
    parser.add_argument(
        "--audit-current-treasury",
        type=Path,
        help="Treasury snapshot paired with the newest contribution CSV.",
    )
    return parser.parse_args()


def contribution_csvs(input_dir: Path) -> list[Path]:
    files = [path for path in input_dir.glob("*.csv") if path.is_file()]
    if not files:
        raise FileNotFoundError(f"No CSV files found in {input_dir}")
    return sorted(files, key=contribution_file_sort_key)


def contribution_file_sort_key(path: Path) -> tuple[str, int, str]:
    match = CONTRIBUTION_FILENAME_RE.fullmatch(path.name)
    export_date = match.group(1) if match else ""
    return export_date, path.stat().st_mtime_ns, path.name


def parse_timestamp(value: str) -> dt.datetime:
    for pattern in (
        "%m/%d/%Y %I:%M:%S %p",
        "%m/%d/%Y %I:%M %p",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
    ):
        try:
            return dt.datetime.strptime(value.strip(), pattern)
        except ValueError:
            pass
    raise ValueError(f"Unsupported contribution date/time: {value!r}")


def parse_amount(value: str) -> int:
    return int(value.replace(",", "").strip())


def read_export(path: Path) -> list[dict[str, object]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        header = handle.readline()
        handle.seek(0)
        delimiter = ";" if header.count(";") > header.count(",") else ","
        reader = csv.DictReader(handle, delimiter=delimiter)
        if not reader.fieldnames:
            raise ValueError("Contribution CSV has no header row")
        missing = [column for column in REQUIRED_COLUMNS if column not in reader.fieldnames]
        if missing:
            raise ValueError(f"Contribution CSV is missing columns: {', '.join(missing)}")

        rows: list[dict[str, object]] = []
        for line_number, row in enumerate(reader, start=2):
            try:
                timestamp = parse_timestamp(row["Date/Time"] or "")
                amount = parse_amount(row["Amount"] or "")
            except ValueError as error:
                raise ValueError(f"Invalid contribution row {line_number}: {error}") from error
            rows.append(
                {
                    "timestamp": timestamp,
                    "playerId": (row["Player ID"] or "").strip(),
                    "playerName": (row["Player name"] or "Unknown player").strip(),
                    "era": (row["Era"] or "Unknown era").strip(),
                    "good": (row["Good"] or "Unknown good").strip(),
                    "amount": amount,
                    "message": (row["Message"] or "Unspecified").strip(),
                    "transactionId": (row.get(TRANSACTION_ID_COLUMN) or "").strip(),
                }
            )
    if not rows:
        raise ValueError("Contribution CSV contains no data rows")
    return sorted(rows, key=lambda row: row["timestamp"], reverse=True)


def is_medal_transaction(row: dict[str, object]) -> bool:
    """Forge Hammer logs Medals as a no-age currency outside the goods inventory."""
    return row["era"] == "00 - No age" and row["good"] == "Medals"


def record_key(row: dict[str, object]) -> tuple[object, ...]:
    """Return the strongest transaction signature available in an export."""
    player = str(row["playerId"]) or str(row["playerName"])
    visible_signature = (
        player,
        row["era"],
        row["good"],
        row["amount"],
        row["message"],
        row["timestamp"],
    )
    transaction_id = str(row.get("transactionId") or "")
    if transaction_id:
        # Some game events may share a batch ID across multiple goods, so retain
        # the visible signature as part of the key instead of trusting the ID alone.
        return ("transaction-id", transaction_id, *visible_signature)
    return ("legacy-signature", *visible_signature)


def production_context(row: dict[str, object]) -> tuple[object, ...] | None:
    """Identify one contiguous building-production group in Forge Hammer order."""
    if row["message"] != "Building production" or row.get("transactionId"):
        return None
    player = str(row["playerId"]) or str(row["playerName"])
    return (player, row["era"], row["message"], row["timestamp"])


def malformed_production_indexes(rows: list[dict[str, object]]) -> set[int]:
    """Find suspect five-good batches that may come from unstable pagination.

    Most building production posts an equal amount for each of an era's five
    goods. Offset pagination can splice two batches into a mixed-amount batch,
    but genuine mixed batches also occur. Runs may begin partway through a real
    batch, so choose the alignment that preserves the most complete, uniform
    batches. The inventory audit can later prove that suspect rows are genuine.
    """
    malformed: set[int] = set()
    index = 0
    while index < len(rows):
        context = production_context(rows[index])
        if context is None:
            index += 1
            continue
        end = index + 1
        while end < len(rows) and production_context(rows[end]) == context:
            end += 1

        run_length = end - index
        best_alignment = 0
        best_score: tuple[int, int, int] | None = None
        for alignment in range(min(5, run_length + 1)):
            uniform_count = 0
            complete_count = 0
            for batch_start in range(index + alignment, end - 4, 5):
                batch = rows[batch_start : batch_start + 5]
                if len({row["good"] for row in batch}) != 5:
                    continue
                complete_count += 1
                if len({row["amount"] for row in batch}) == 1:
                    uniform_count += 1
            score = (uniform_count, complete_count, -alignment)
            if best_score is None or score > best_score:
                best_score = score
                best_alignment = alignment

        for batch_start in range(index + best_alignment, end - 4, 5):
            batch = rows[batch_start : batch_start + 5]
            if (
                len({row["good"] for row in batch}) == 5
                and len({row["amount"] for row in batch}) > 1
            ):
                malformed.update(range(batch_start, batch_start + 5))
        index = end
    return malformed


def normalized_export(
    path: Path, *, keep_mixed_production_after: dt.datetime | None = None
) -> tuple[list[dict[str, object]], int]:
    """Read one export, rejecting unproven mixed batches and exact ID duplicates."""
    source_rows = read_export(path)
    malformed_indexes = malformed_production_indexes(source_rows)
    if keep_mixed_production_after is not None:
        malformed_indexes = {
            index
            for index in malformed_indexes
            if source_rows[index]["timestamp"] <= keep_mixed_production_after
        }
    rows: list[dict[str, object]] = []
    seen_transaction_keys: set[tuple[object, ...]] = set()
    for row_index, row in enumerate(source_rows):
        if row_index in malformed_indexes:
            continue
        if row.get("transactionId"):
            key = record_key(row)
            if key in seen_transaction_keys:
                continue
            seen_transaction_keys.add(key)
        rows.append(row)
    return rows, len(source_rows) - len(rows)


def reconcile_closed_history(
    baseline_rows: Sequence[dict[str, object]],
    current_rows: Sequence[dict[str, object]],
) -> tuple[list[dict[str, object]], dt.datetime]:
    """Keep the prior capture immutable and append only newly timed records.

    Forge Hammer's offset pages can return different multiplicities for tied,
    indistinguishable historical rows. The earlier capture is authoritative for
    its closed time window; only rows strictly newer than its high-water mark can
    enter from the later capture.
    """
    if not baseline_rows:
        raise ValueError("Contribution audit baseline contains no valid records")
    cutoff = max(row["timestamp"] for row in baseline_rows)
    rows = [row.copy() for row in baseline_rows]
    rows.extend(
        row.copy() for row in current_rows if row["timestamp"] > cutoff
    )
    rows.sort(key=lambda row: row["timestamp"], reverse=True)
    return rows, cutoff


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inventory_backed_duplicate_indexes(
    rows: Sequence[dict[str, object]],
    cutoff: dt.datetime,
    mismatches: Sequence[dict[str, object]],
) -> list[int]:
    """Identify one unambiguous repeated page fragment, never arbitrary excess.

    Legacy offset pages can repeat equal-amount rows even when the server count
    stays constant. Only consider a contiguous fragment (at most one 10-row
    page) whose exact signatures already occur in the preceding page. Every row
    must be positive, ID-less building production from the same player/time.
    Exclude capture boundaries, where non-simultaneous snapshots are ambiguous.
    The fragment must explain *every* per-good discrepancy exactly; multiple
    possible transaction multisets are deliberately left for manual review.
    """
    if not rows or not mismatches or any(int(item["difference"]) >= 0 for item in mismatches):
        return []
    excess = Counter({str(item["good"]): -int(item["difference"]) for item in mismatches})
    latest = max(row["timestamp"] for row in rows)
    candidates: dict[tuple[object, ...], list[int]] = {}
    for start, first in enumerate(rows):
        timestamp = first["timestamp"]
        if not cutoff < timestamp < latest:
            continue
        player = str(first["playerId"]) or str(first["playerName"])
        preceding = Counter(record_key(row) for row in rows[max(0, start - 10) : start])
        removed: Counter[tuple[object, ...]] = Counter()
        amounts: Counter[str] = Counter()
        for index in range(start, min(start + 10, len(rows))):
            row = rows[index]
            good, amount = str(row["good"]), int(row["amount"])
            if (
                row["timestamp"] != timestamp
                or (str(row["playerId"]) or str(row["playerName"])) != player
                or row["message"] != "Building production"
                or row.get("transactionId")
                or amount <= 0
                or good not in excess
            ):
                break
            key = record_key(row)
            removed[key] += 1
            amounts[good] += amount
            if removed[key] > preceding[key] or amounts[good] > excess[good]:
                break
            if amounts == excess:
                # Different physical copies of identical rows are one outcome;
                # different players/timestamps/signatures are not interchangeable.
                signature = tuple(sorted(removed.items()))
                candidates.setdefault(signature, list(range(start, index + 1)))
                if len(candidates) > 1:
                    return []
                break
    return next(iter(candidates.values()), [])


def without_audited_duplicates(
    rows: list[dict[str, object]], indexes: Sequence[int]
) -> list[dict[str, object]]:
    """Apply indexes recorded by the inventory audit to the same normalized CSV."""
    excluded = set(indexes)
    if len(excluded) != len(indexes) or any(index < 0 or index >= len(rows) for index in excluded):
        raise ValueError("Inventory-backed duplicate row indexes are invalid")
    return [row for index, row in enumerate(rows) if index not in excluded]


def distinct_boundary_rows(
    baseline_rows: Sequence[dict[str, object]],
    current_rows: Sequence[dict[str, object]],
    cutoff: dt.datetime,
) -> list[dict[str, object]]:
    """Find new signatures without interpreting changes in legacy multiplicity."""
    before = Counter(record_key(row) for row in baseline_rows if row["timestamp"] == cutoff)
    boundary = [row for row in current_rows if row["timestamp"] == cutoff]
    after = Counter(record_key(row) for row in boundary)
    if not before or any(after[key] != count for key, count in before.items()):
        return []
    if any(count != 1 for key, count in after.items() if key not in before):
        return []
    return [row for row in boundary if record_key(row) not in before]


def audit_inventory_delta(
    baseline_contribution: Path,
    current_contribution: Path,
    baseline_treasury: Path,
    current_treasury: Path,
    *,
    capture_context: dict[str, object] | None = None,
    baseline_payload: dict[str, object] | None = None,
    allow_boundary_recovery: bool = True,
) -> dict[str, object]:
    """Prove that signed log changes equal treasury changes for every good."""
    baseline_rows, _ = normalized_export(baseline_contribution)
    if cached_audit_matches(baseline_payload, baseline_contribution, baseline_treasury):
        # Canonical history may include inventory-proven mixed production or
        # pending mixed batches that a fresh normalization would discard.
        baseline_rows = payload_rows(baseline_payload)
    current_rows, _ = normalized_export(current_contribution)
    _, cutoff = reconcile_closed_history(baseline_rows, current_rows)
    raw_current = read_export(current_contribution)
    captured_at = (
        dt.datetime.fromisoformat(str(capture_context["treasuryCapturedAt"]))
        if capture_context else None
    )
    def is_pending_good(row: dict[str, object]) -> bool:
        return (captured_at is not None and row["timestamp"] > captured_at
                and row["timestamp"] > cutoff and not is_medal_transaction(row))

    pending = [row for row in raw_current if is_pending_good(row)]
    if pending:
        current_rows, _ = normalized_export(current_contribution, keep_mixed_production_after=captured_at)
        pending = [row for row in current_rows if is_pending_good(row)]
    carried: list[dict[str, object]] = []
    baseline_audit = (baseline_payload or {}).get("meta", {}).get("inventoryAudit") or {}
    if baseline_audit.get("pendingRecordCount"):
        if not cached_audit_matches(baseline_payload, baseline_contribution, baseline_treasury):
            raise ValueError("Pending contribution history does not match the baseline CSV checksums")
        previous_capture = dt.datetime.fromisoformat(baseline_audit["timeAlignment"]["treasuryCapturedAt"])
        carried = [row for row in baseline_rows
                   if row["timestamp"] > previous_capture and not is_medal_transaction(row)]
        if (len(carried) != baseline_audit["pendingRecordCount"]
                or sum(int(row["amount"]) for row in carried) != baseline_audit["pendingSignedAmount"]
                or any(row["timestamp"] > cutoff for row in carried)):
            raise ValueError("Pending contribution history is inconsistent")
        if captured_at is not None and captured_at <= previous_capture:
            raise ValueError("Treasury capture time did not advance")
    if captured_at is not None:
        if captured_at <= cutoff and not carried:
            raise ValueError("Treasury capture predates the closed contribution baseline")
        boundary = captured_at.replace(second=0, microsecond=0)
        if pending and any(row["timestamp"].replace(second=0, microsecond=0) == boundary
                           for row in chain(raw_current, carried) if not is_medal_transaction(row)):
            raise ValueError("Contribution timestamps in the treasury capture minute are ambiguous")
        if any(row["timestamp"] > captured_at for row in carried):
            raise ValueError("New treasury capture still predates pending baseline contributions")

    def in_current_interval(row: dict[str, object]) -> bool:
        return (row["timestamp"] > cutoff and (captured_at is None or row["timestamp"] <= captured_at)
                and not is_medal_transaction(row))

    baseline_goods, baseline_snapshots = read_treasury_export(baseline_treasury)
    current_goods, current_snapshots = read_treasury_export(current_treasury)
    baseline_inventory = baseline_snapshots[-1][1]
    current_inventory = current_snapshots[-1][1]
    if any(str(row["good"]) not in current_goods for row in pending):
        raise ValueError("Pending contribution goods are absent from the treasury schema")
    if not set(baseline_goods).issubset(current_goods):
        removed = sorted(set(baseline_goods) - set(current_goods))
        raise ValueError(
            "All-goods inventory audit cannot continue because goods disappeared: "
            + ", ".join(removed)
        )

    contribution_delta: Counter[str] = Counter()
    for row in carried:
        contribution_delta[str(row["good"])] += int(row["amount"])
    for row in current_rows:
        if in_current_interval(row):
            contribution_delta[str(row["good"])] += int(row["amount"])

    mapping = age_mapping(current_goods)

    def compare_delta(
        logged: Counter[str],
    ) -> tuple[dict[str, dict[str, int]], list[dict[str, object]]]:
        per_age: dict[str, dict[str, int]] = {}
        mismatches: list[dict[str, object]] = []
        for good in current_goods:
            inventory_change = current_inventory.get(good, 0) - baseline_inventory.get(good, 0)
            logged_change = logged[good]
            age = mapping[good]
            totals = per_age.setdefault(
                age,
                {"goodsChecked": 0, "inventoryDelta": 0, "contributionDelta": 0},
            )
            totals["goodsChecked"] += 1
            totals["inventoryDelta"] += inventory_change
            totals["contributionDelta"] += logged_change
            if inventory_change != logged_change:
                mismatches.append(
                    {
                        "age": age,
                        "good": good,
                        "inventoryDelta": inventory_change,
                        "contributionDelta": logged_change,
                        "difference": inventory_change - logged_change,
                    }
                )
        return per_age, mismatches

    per_age, mismatches = compare_delta(contribution_delta)
    retained_mixed_rows = 0
    if mismatches:
        raw_rows = read_export(current_contribution)
        mixed_rows = [
            raw_rows[index]
            for index in sorted(malformed_production_indexes(raw_rows))
            if in_current_interval(raw_rows[index])
        ]
        if mixed_rows:
            candidate_delta = contribution_delta.copy()
            for row in mixed_rows:
                candidate_delta[str(row["good"])] += int(row["amount"])
            candidate_per_age, candidate_mismatches = compare_delta(candidate_delta)
            if not candidate_mismatches:
                contribution_delta = candidate_delta
                per_age = candidate_per_age
                mismatches = candidate_mismatches
                retained_mixed_rows = len(mixed_rows)

    unknown_logged_goods = sorted(set(contribution_delta) - set(current_goods))
    if unknown_logged_goods:
        raise ValueError(
            "All-goods inventory audit found contribution goods absent from treasury: "
            + ", ".join(unknown_logged_goods)
        )
    eligible = [(index, row) for index, row in enumerate(current_rows)
                if captured_at is None or row["timestamp"] <= captured_at]
    duplicate_indexes = [eligible[index][0] for index in inventory_backed_duplicate_indexes(
        [row for _, row in eligible], cutoff, mismatches
    )]
    if duplicate_indexes:
        for index in duplicate_indexes:
            row = current_rows[index]
            contribution_delta[str(row["good"])] -= int(row["amount"])
        per_age, mismatches = compare_delta(contribution_delta)
    boundary_rows: list[dict[str, object]] = []
    previous_alignment = baseline_audit.get("timeAlignment") or {}
    previous_capture_text = previous_alignment.get("treasuryCapturedAt")
    if (
        mismatches
        and allow_boundary_recovery
        and cached_audit_matches(baseline_payload, baseline_contribution, baseline_treasury)
        and captured_at is not None
        and captured_at >= cutoff + dt.timedelta(minutes=1)
        and previous_capture_text
        and not carried
        and not retained_mixed_rows
        and not duplicate_indexes
    ):
        previous_capture = dt.datetime.fromisoformat(previous_capture_text)
        if previous_capture.replace(second=0, microsecond=0) == cutoff:
            # The previous export closed during this minute. Accept only all of
            # its newly observed, distinct signatures, and only if they explain
            # every remaining inventory difference. Never search for a subset.
            candidates = distinct_boundary_rows(baseline_rows, raw_current, cutoff)
            candidate_delta = contribution_delta.copy()
            for row in candidates:
                if not is_medal_transaction(row):
                    candidate_delta[str(row["good"])] += int(row["amount"])
            candidate_per_age, candidate_mismatches = compare_delta(candidate_delta)
            if candidates and not candidate_mismatches and not (set(candidate_delta) - set(current_goods)):
                boundary_rows = candidates
                contribution_delta = candidate_delta
                per_age, mismatches = candidate_per_age, candidate_mismatches
    if mismatches:
        examples = "; ".join(
            f"{item['good']} ({int(item['difference']):+d})"
            for item in mismatches[:10]
        )
        raise ValueError(
            f"All-goods inventory audit failed for {len(mismatches)} of "
            f"{len(current_goods)} goods after {cutoff.isoformat(sep=' ')}: {examples}"
        )

    return {
        "status": "passed",
        "auditVersion": 2,
        "timeAlignment": capture_context,
        "pendingRecordCount": len(pending),
        "pendingSignedAmount": sum(int(row["amount"]) for row in pending),
        "carriedPendingRecordCount": len(carried),
        "carriedPendingSignedAmount": sum(int(row["amount"]) for row in carried),
        "recoveredBoundaryRecordCount": len(boundary_rows),
        "recoveredBoundarySignedAmount": sum(int(row["amount"]) for row in boundary_rows if not is_medal_transaction(row)),
        "cutoffTimestamp": cutoff.isoformat(timespec="seconds"),
        "goodsChecked": len(current_goods),
        "agesChecked": len(per_age),
        "retainedMixedProductionRows": retained_mixed_rows,
        "removedDuplicateProductionRows": len(duplicate_indexes),
        "duplicateProductionRowIndexes": duplicate_indexes,
        "baselineContribution": baseline_contribution.name,
        "currentContribution": current_contribution.name,
        "baselineTreasury": baseline_treasury.name,
        "currentTreasury": current_treasury.name,
        "baselineContributionSha256": file_sha256(baseline_contribution),
        "currentContributionSha256": file_sha256(current_contribution),
        "baselineTreasurySha256": file_sha256(baseline_treasury),
        "currentTreasurySha256": file_sha256(current_treasury),
        "perAge": [
            {"age": age, **totals}
            for age, totals in per_age.items()
        ],
    }


def merge_exports(
    paths: list[Path],
    *,
    closed_history_baseline: Path | None = None,
    keep_latest_mixed_production_after: dt.datetime | None = None,
    drop_latest_duplicate_indexes: Sequence[int] = (),
) -> tuple[list[dict[str, object]], int]:
    """Merge overlapping exports without collapsing repeated real transactions.

    Legacy Forge Hammer CSVs do not contain a transaction ID. For those files,
    identical rows are treated as a multiset: the merged occurrence count is the
    largest count present in any source snapshot. Unproven mixed-amount legacy
    production batches are rejected as possible offset-pagination splices. Rows
    with a transaction ID are exact-deduplicated within and across exports.
    """
    merged_counts: Counter[tuple[object, ...]] = Counter()
    latest_rows: dict[tuple[object, ...], dict[str, object]] = {}
    latest_names: dict[str, str] = {}
    input_count = 0
    for path_index, path in enumerate(paths):
        source_counts: Counter[tuple[object, ...]] = Counter()
        raw_rows = read_export(path)
        input_count += len(raw_rows)
        for row in raw_rows:
            player_id = str(row["playerId"])
            if player_id:
                latest_names[player_id] = str(row["playerName"])
        source_rows, _ = normalized_export(
            path,
            keep_mixed_production_after=(
                keep_latest_mixed_production_after
                if path_index == len(paths) - 1
                else None
            ),
        )
        if path_index == len(paths) - 1:
            source_rows = without_audited_duplicates(source_rows, drop_latest_duplicate_indexes)
        if closed_history_baseline is not None and path_index == len(paths) - 1:
            baseline_rows, _ = normalized_export(closed_history_baseline)
            source_rows, _ = reconcile_closed_history(baseline_rows, source_rows)
        for row in source_rows:
            key = record_key(row)
            if row.get("transactionId"):
                source_counts[key] = 1
            else:
                source_counts[key] += 1
            # Paths are oldest to newest, so a later snapshot supplies the most
            # current display name for every occurrence of an overlapping row.
            latest_rows[key] = row
        merged_counts |= source_counts

    rows = [
        latest_rows[key].copy()
        for key, count in merged_counts.items()
        for _ in range(count)
    ]
    for row in rows:
        player_id = str(row["playerId"])
        if player_id in latest_names:
            row["playerName"] = latest_names[player_id]
    rows.sort(key=lambda row: row["timestamp"], reverse=True)
    return rows, input_count - len(rows)


def build_payload(
    rows: list[dict[str, object]],
    guild_name: str,
    *,
    source_files: list[Path] | None = None,
    duplicate_count: int = 0,
    inventory_audit: dict[str, object] | None = None,
) -> dict[str, object]:
    timestamps = [row["timestamp"] for row in rows]
    first = min(timestamps)
    latest = max(timestamps)
    # Public goods totals and player details consume only the goods records.
    goods_records = []
    medal_records = []
    for row in rows:
        bucket = medal_records if is_medal_transaction(row) else goods_records
        bucket.append([
            row["timestamp"].isoformat(timespec="seconds"), row["playerId"], row["playerName"],
            row["era"], row["good"], row["amount"], row["message"],
        ])
    return {
        "meta": {
            "guildName": guild_name.strip() or "Guild",
            "firstTimestamp": first.isoformat(timespec="seconds"),
            "latestTimestamp": latest.isoformat(timespec="seconds"),
            "availableDays": (latest.date() - first.date()).days + 1,
            "recordCount": len(goods_records),
            "playerCount": len({record[1] for record in goods_records}),
            "medalRecordCount": len(medal_records),
            "sourceFileCount": len(source_files or []),
            "sourceFiles": [path.name for path in source_files or []],
            "duplicateRecordCount": duplicate_count,
            "inventoryAudit": inventory_audit,
        },
        "records": goods_records,
        "medalRecords": medal_records,
    }


def treasury_path_for_contribution(contribution_path: Path, treasury_dir: Path) -> Path:
    match = CONTRIBUTION_FILENAME_RE.fullmatch(contribution_path.name)
    if not match:
        raise ValueError(
            f"Cannot infer treasury audit date from {contribution_path.name}"
        )
    return treasury_dir / f"stats-{match.group(1)}.csv"


def resolve_audit_files(
    args: argparse.Namespace,
    sources: list[Path],
) -> tuple[Path, Path, Path, Path] | None:
    explicit = (
        args.audit_baseline_contribution,
        args.audit_baseline_treasury,
        args.audit_current_treasury,
    )
    if any(explicit):
        if not all(explicit):
            raise ValueError(
                "Contribution audit requires --audit-baseline-contribution, "
                "--audit-baseline-treasury, and --audit-current-treasury together"
            )
        return (
            args.audit_baseline_contribution,
            sources[-1],
            args.audit_baseline_treasury,
            args.audit_current_treasury,
        )
    if args.csv:
        return None
    if len(sources) < 2:
        raise ValueError(
            "All-goods inventory audit requires at least two contribution exports"
        )
    baseline_contribution, current_contribution = sources[-2:]
    treasury_dir = args.input_dir.parent
    baseline_treasury = treasury_path_for_contribution(
        baseline_contribution,
        treasury_dir,
    )
    current_treasury = treasury_path_for_contribution(current_contribution, treasury_dir)
    missing = [
        str(path)
        for path in (baseline_treasury, current_treasury)
        if not path.is_file()
    ]
    if missing:
        raise FileNotFoundError(
            "All-goods inventory audit is missing treasury snapshots: "
            + ", ".join(missing)
        )
    return (
        baseline_contribution,
        current_contribution,
        baseline_treasury,
        current_treasury,
    )


def read_existing_payload(path: Path) -> dict[str, object] | None:
    if not path.is_file():
        return None
    raw = path.read_text(encoding="utf-8").strip()
    if not raw.startswith(CONTRIBUTION_DATA_PREFIX) or not raw.endswith(";"):
        return None
    payload = json.loads(raw[len(CONTRIBUTION_DATA_PREFIX) : -1])
    if not isinstance(payload, dict) or not isinstance(payload.get("meta"), dict):
        return None
    return payload


def payload_rows(payload: dict[str, object]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for record in chain(payload.get("records", []), payload.get("medalRecords", [])):
        if not isinstance(record, list) or len(record) != 7:
            raise ValueError("Existing contribution payload has an invalid record")
        rows.append(
            {
                "timestamp": dt.datetime.fromisoformat(str(record[0])),
                "playerId": str(record[1]),
                "playerName": str(record[2]),
                "era": str(record[3]),
                "good": str(record[4]),
                "amount": int(record[5]),
                "message": str(record[6]),
                "transactionId": "",
            }
        )
    if not rows:
        raise ValueError("Existing contribution payload contains no records")
    if payload.get("medalRecords"):
        rows.sort(key=lambda row: row["timestamp"], reverse=True)
    return rows


def cached_audit_matches(
    payload: dict[str, object] | None,
    contribution_path: Path,
    treasury_path: Path,
) -> bool:
    if payload is None:
        return False
    meta = payload.get("meta")
    if not isinstance(meta, dict):
        return False
    audit = meta.get("inventoryAudit")
    return bool(
        isinstance(audit, dict)
        and audit.get("status") == "passed"
        and audit.get("currentContributionSha256") == file_sha256(contribution_path)
        and audit.get("currentTreasurySha256") == file_sha256(treasury_path)
    )


def append_audited_rows(
    existing_payload: dict[str, object],
    current_contribution: Path,
    cutoff: dt.datetime,
    *,
    keep_mixed_production: bool = False,
    duplicate_indexes: Sequence[int] = (),
    pending_after: dt.datetime | None = None,
    boundary_record_count: int = 0,
) -> list[dict[str, object]]:
    """Extend a previously audited canonical payload without reopening history."""
    rows = payload_rows(existing_payload)
    latest = max(row["timestamp"] for row in rows)
    if latest != cutoff:
        raise ValueError(
            "Existing audited contribution history does not end at the audit baseline "
            f"({latest.isoformat(sep=' ')} != {cutoff.isoformat(sep=' ')})"
        )
    current_rows, _ = normalized_export(
        current_contribution,
        keep_mixed_production_after=cutoff if keep_mixed_production else pending_after,
    )
    current_rows = without_audited_duplicates(current_rows, duplicate_indexes)
    boundary_rows = (
        distinct_boundary_rows(rows, read_export(current_contribution), cutoff)
        if boundary_record_count else []
    )
    if len(boundary_rows) != boundary_record_count:
        raise ValueError("Audited boundary records no longer match the current export")
    latest_names = {
        str(row["playerId"]): str(row["playerName"])
        for row in current_rows
        if str(row["playerId"])
    }
    for row in rows:
        player_id = str(row["playerId"])
        if player_id in latest_names:
            row["playerName"] = latest_names[player_id]
    rows.extend(row.copy() for row in current_rows if row["timestamp"] > cutoff)
    rows.extend(row.copy() for row in boundary_rows)
    rows.sort(key=lambda row: row["timestamp"], reverse=True)
    return rows


def main() -> None:
    args = parse_args()
    sources = [args.csv] if args.csv else contribution_csvs(args.input_dir)
    audit_files = resolve_audit_files(args, sources)
    existing_payload = read_existing_payload(args.output)
    inventory_audit: dict[str, object] | None = None
    rows: list[dict[str, object]]
    duplicate_count: int

    if audit_files is None:
        rows, duplicate_count = merge_exports(sources)
    else:
        (
            baseline_contribution,
            current_contribution,
            baseline_treasury,
            current_treasury,
        ) = audit_files
        explicit_baseline = args.audit_baseline_contribution is not None
        capture_context = load_capture_context(
            args.input_dir.resolve().parent.parent, current_contribution, current_treasury
        )
        if (
            not explicit_baseline
            and cached_audit_matches(
                existing_payload,
                current_contribution,
                current_treasury,
            )
            and existing_payload["meta"]["inventoryAudit"].get("timeAlignment") == capture_context
        ):
            rows = payload_rows(existing_payload)
            meta = existing_payload["meta"]
            inventory_audit = dict(meta["inventoryAudit"])
            duplicate_count = int(meta.get("duplicateRecordCount", 0))
            print(
                f"All-goods inventory audit already passed for {current_contribution.name}; "
                "reusing canonical history."
            )
        else:
            inventory_audit = audit_inventory_delta(
                baseline_contribution,
                current_contribution,
                baseline_treasury,
                current_treasury,
                capture_context=capture_context,
                baseline_payload=existing_payload,
                allow_boundary_recovery=not explicit_baseline,
            )
            if (
                not explicit_baseline
                and cached_audit_matches(
                    existing_payload,
                    baseline_contribution,
                    baseline_treasury,
                )
            ):
                cutoff = dt.datetime.fromisoformat(
                    str(inventory_audit["cutoffTimestamp"])
                )
                rows = append_audited_rows(
                    existing_payload,
                    current_contribution,
                    cutoff,
                    keep_mixed_production=bool(
                        inventory_audit["retainedMixedProductionRows"]
                    ),
                    duplicate_indexes=inventory_audit["duplicateProductionRowIndexes"],
                    pending_after=(dt.datetime.fromisoformat(capture_context["treasuryCapturedAt"])
                                   if inventory_audit["pendingRecordCount"] else None),
                    boundary_record_count=inventory_audit.get("recoveredBoundaryRecordCount", 0),
                )
                old_meta = existing_payload["meta"]
                raw_current_count = len(read_export(current_contribution))
                previous_count = len(existing_payload["records"]) + len(existing_payload.get("medalRecords", []))
                added_count = len(rows) - previous_count
                duplicate_count = (
                    int(old_meta.get("duplicateRecordCount", 0))
                    + raw_current_count
                    - added_count
                )
            else:
                rows, duplicate_count = merge_exports(
                    sources,
                    closed_history_baseline=(
                        baseline_contribution if explicit_baseline else None
                    ),
                    keep_latest_mixed_production_after=(
                        dt.datetime.fromisoformat(
                            str(inventory_audit["cutoffTimestamp"])
                        )
                        if inventory_audit["retainedMixedProductionRows"]
                        else (dt.datetime.fromisoformat(capture_context["treasuryCapturedAt"])
                              if inventory_audit["pendingRecordCount"] else None)
                    ),
                    drop_latest_duplicate_indexes=inventory_audit["duplicateProductionRowIndexes"],
                )
    payload = build_payload(
        rows,
        args.guild_name,
        source_files=sources,
        duplicate_count=duplicate_count,
        inventory_audit=inventory_audit,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        CONTRIBUTION_DATA_PREFIX + json.dumps(payload, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )
    assets = publish_dashboard(contribution_data_source=args.output)
    positive_count = sum(1 for row in rows if int(row["amount"]) > 0)
    negative_count = sum(1 for row in rows if int(row["amount"]) < 0)
    print(f"Contribution data generated: {args.output}")
    print("Published assets: " + ", ".join(path.name for path in assets.values()))
    print(
        f"Sources: {len(sources)} CSV files, {len(rows)} merged transaction rows, "
        f"{duplicate_count} overlapping or malformed copies removed "
        f"({positive_count} positive, {negative_count} negative)"
    )
    if inventory_audit is not None:
        print(
            "All-goods inventory audit passed: "
            f"{inventory_audit['goodsChecked']} goods across "
            f"{inventory_audit['agesChecked']} ages."
        )
        if inventory_audit.get("removedDuplicateProductionRows"):
            print(
                "Inventory-backed page-fragment correction: "
                f"{inventory_audit['removedDuplicateProductionRows']} repeated production rows "
                "excluded from the generated data; source CSV unchanged."
            )
        if inventory_audit.get("pendingRecordCount"):
            print(
                f"Capture-time reconciliation passed; {inventory_audit['pendingRecordCount']} "
                f"later records ({inventory_audit['pendingSignedAmount']:+,} goods) retained "
                "for the next treasury audit. Source CSVs unchanged."
            )
        if inventory_audit.get("carriedPendingRecordCount"):
            print(f"Reconciled {inventory_audit['carriedPendingRecordCount']} pending records from the prior capture.")
        if inventory_audit.get("recoveredBoundaryRecordCount"):
            print(
                f"Recovered {inventory_audit['recoveredBoundaryRecordCount']} distinct records "
                f"({inventory_audit['recoveredBoundarySignedAmount']:+,} goods) from the prior "
                "capture minute; all goods reconcile and source CSVs are unchanged."
            )


if __name__ == "__main__":
    main()
