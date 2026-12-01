from __future__ import annotations

import copy
import datetime as dt
import unittest

from member_roster import foestats_membership_date, preserve_reserved_entries, validate_roster


class FoestatsMembershipDateTests(unittest.TestCase):
    def test_calendar_dates_do_not_shift_across_timezones_or_years(self):
        for day in ("2026-11-17", "2026-07-24", "2026-01-01", "2024-02-29"):
            with self.subTest(day=day):
                self.assertEqual(foestats_membership_date(day + "T00:00:00.000Z"), day)
                self.assertEqual(foestats_membership_date(day + "T00:00:00+00:00"), day)

    def test_unknown_dates_remain_unknown(self):
        self.assertIsNone(foestats_membership_date(None))

    def test_unexpected_timestamps_require_review(self):
        for value in ("2026-11-17", "2026-11-17T00:00:00", "2026-11-17T12:00:00Z",
                      "2026-11-17T00:00:00-05:00", "2026-02-30T00:00:00Z", 123):
            with self.subTest(value=value), self.assertRaises(ValueError):
                foestats_membership_date(value)


class MemberRosterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.today = dt.date(2026, 10, 28)
        self.payload = {"schemaVersion": 1, "guildName": "Guardians of Elysium", "timeZone": "America/New_York", "members": [
            {"id": "test-member", "name": "Test Member", "playerId": "123", "joinedOn": "2024-02-29", "status": "current"},
        ]}

    def test_valid_roster_drops_unpublished_fields(self) -> None:
        self.payload["members"][0]["privateNotes"] = "Not for publication"
        self.assertNotIn("privateNotes", validate_roster(self.payload, self.today)["members"][0])

    def test_unknown_date_stays_unknown(self) -> None:
        self.payload["members"][0]["joinedOn"] = None
        self.assertIsNone(validate_roster(self.payload, self.today)["members"][0]["joinedOn"])

    def test_reserved_seat_and_public_status_survive_import(self) -> None:
        member = self.payload["members"][0]
        member.update(seatReserved=True, statusNote="🎓 Educational field trip", tagline="Original tagline")
        clean = validate_roster(self.payload, self.today)["members"][0]
        self.assertTrue(clean["seatReserved"])
        self.assertEqual(clean["statusNote"], member["statusNote"])
        self.assertEqual(clean["tagline"], member["tagline"])
        member["status"] = "former"
        with self.assertRaises(ValueError):
            validate_roster(self.payload, self.today)

    def test_invalid_reservations_and_status_notes_are_rejected(self) -> None:
        for fields in ({"seatReserved": "yes"}, {"statusNote": 123}, {"statusNote": "x" * 301}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                payload = copy.deepcopy(self.payload)
                payload["members"][0].update(fields)
                validate_roster(payload, self.today)

    def test_reserved_record_survives_replacement_and_omission(self) -> None:
        existing = copy.deepcopy(self.payload)
        protected = existing["members"][0]
        protected.update(seatReserved=True, statusNote="Field trip", tagline="Original tagline")
        candidate = copy.deepcopy(self.payload)
        candidate["members"][0].update(name="Source rename", status="former", departedOn="2026-10-20")
        for incoming in (candidate, {**candidate, "members": []}):
            with self.subTest(incoming=incoming):
                result = preserve_reserved_entries(incoming, existing)
                self.assertEqual(result["members"], existing["members"])
        self.assertEqual(candidate["members"][0]["name"], "Source rename")

    def test_reserved_record_changes_require_matching_explicit_override(self) -> None:
        existing = copy.deepcopy(self.payload)
        existing["members"][0].update(seatReserved=True, statusNote="Field trip")
        self.assertTrue(preserve_reserved_entries(self.payload, existing, ["456"])["members"][0]["seatReserved"])
        self.assertEqual(preserve_reserved_entries(self.payload, existing, ["123"]), self.payload)

    def test_invalid_and_future_dates_are_rejected(self) -> None:
        for value in ("2025-02-29", "2027-01-01", "2011-01-01", "2024-2-01", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.payload["members"][0]["joinedOn"] = value
                validate_roster(self.payload, self.today)

    def test_former_member_departure_date_is_preserved(self) -> None:
        member = self.payload["members"][0]
        member.update(status="former", departedOn="2026-10-20")
        clean = validate_roster(self.payload, self.today)["members"][0]
        self.assertEqual(clean["joinedOn"], "2024-02-29")
        self.assertEqual(clean["departedOn"], "2026-10-20")
        del member["departedOn"]
        self.assertIsNone(validate_roster(self.payload, self.today)["members"][0]["departedOn"])

    def test_departure_dates_must_be_valid_and_within_membership(self) -> None:
        member = self.payload["members"][0]
        member["status"] = "former"
        for value in ("2025-02-29", "2027-01-01", "2011-01-01", "2024-02-28", "2026-2-01", "", 123):
            with self.subTest(value=value), self.assertRaises(ValueError):
                member["departedOn"] = value
                validate_roster(self.payload, self.today)
        member["departedOn"] = member["joinedOn"]
        self.assertEqual(validate_roster(self.payload, self.today)["members"][0]["departedOn"], member["joinedOn"])
        member["status"] = "current"
        with self.assertRaises(ValueError):
            validate_roster(self.payload, self.today)

    def test_duplicate_identity_and_player_id_are_rejected(self) -> None:
        duplicate = copy.deepcopy(self.payload["members"][0])
        self.payload["members"].append(duplicate)
        with self.assertRaises(ValueError):
            validate_roster(self.payload, self.today)
        duplicate["id"] = "another-id"
        with self.assertRaises(ValueError):
            validate_roster(self.payload, self.today)

    def test_roster_identity_and_membership_status_are_validated(self) -> None:
        self.payload["members"][0]["status"] = "maybe"
        with self.assertRaises(ValueError):
            validate_roster(self.payload, self.today)
        self.payload["members"][0]["status"] = "former"
        self.assertEqual(validate_roster(self.payload, self.today)["members"][0]["status"], "former")
        self.payload["guildName"] = "Another guild"
        with self.assertRaises(ValueError):
            validate_roster(self.payload, self.today)


if __name__ == "__main__":
    unittest.main()
