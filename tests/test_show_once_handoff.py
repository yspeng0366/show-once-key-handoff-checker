import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from show_once_handoff import check_handoff, summarize  # noqa: E402


def ev(**overrides):
    """A safe pre-creation baseline; tests override what they probe."""
    base = {
        "channel": "user_device",
        "show_once": True,
        "user_present": True,
        "user_can_take_over": True,
        "key_created": False,
        "copied": None,
        "saved_to_vault": None,
        "still_on_display_page": None,
    }
    base.update(overrides)
    return base


class TestBeforeCreation(unittest.TestCase):
    def test_safe_on_user_device_present(self):
        r = check_handoff(ev())
        self.assertEqual(r["verdict"], "safe_to_hand_over")

    def test_absent_user_blocks_show_once(self):
        r = check_handoff(ev(user_present=False))
        self.assertEqual(r["verdict"], "user_absent_do_not_create")

    def test_absent_in_cloud_browser_still_absent_verdict(self):
        r = check_handoff(ev(channel="cloud_browser", user_present=False,
                             user_can_take_over=False))
        self.assertEqual(r["verdict"], "user_absent_do_not_create")
        self.assertTrue(any("not the user's own device" in x
                            for x in r["reasons"]))

    def test_wrong_channel_present_but_cannot_take_over(self):
        r = check_handoff(ev(channel="cloud_browser",
                             user_can_take_over=False))
        self.assertEqual(r["verdict"], "wrong_channel_key_unreachable")

    def test_remote_machine_cannot_take_over(self):
        r = check_handoff(ev(channel="remote_machine",
                             user_can_take_over=False))
        self.assertEqual(r["verdict"], "wrong_channel_key_unreachable")

    def test_automation_channel_cannot_take_over(self):
        r = check_handoff(ev(channel="automation",
                             user_can_take_over=False))
        self.assertEqual(r["verdict"], "wrong_channel_key_unreachable")

    def test_cloud_browser_with_takeover_is_safe(self):
        r = check_handoff(ev(channel="cloud_browser",
                             user_can_take_over=True))
        self.assertEqual(r["verdict"], "safe_to_hand_over")

    def test_takeover_unknown_in_cloud_is_insufficient(self):
        r = check_handoff(ev(channel="cloud_browser",
                             user_can_take_over=None))
        self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_presence_unknown_is_insufficient(self):
        r = check_handoff(ev(user_present=None))
        self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_channel_unknown_is_insufficient(self):
        for channel in (None, "unknown"):
            r = check_handoff(ev(channel=channel))
            self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_show_once_unknown_is_insufficient(self):
        r = check_handoff(ev(show_once=None))
        self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_reviewable_key_safe_even_absent(self):
        r = check_handoff(ev(show_once=False, user_present=False,
                             channel="cloud_browser",
                             user_can_take_over=False))
        self.assertEqual(r["verdict"], "safe_to_hand_over")


class TestAfterCreation(unittest.TestCase):
    def test_created_and_saved_completed(self):
        r = check_handoff(ev(key_created=True, saved_to_vault=True))
        self.assertEqual(r["verdict"], "completed_and_saved")

    def test_saved_wins_even_with_unknowns_elsewhere(self):
        r = check_handoff({"key_created": True, "saved_to_vault": True})
        self.assertEqual(r["verdict"], "completed_and_saved")

    def test_copied_but_not_saved_never_safe(self):
        r = check_handoff(ev(key_created=True, copied=True,
                             saved_to_vault=False,
                             still_on_display_page=False))
        self.assertEqual(r["verdict"], "displayed_but_not_saved")

    def test_still_displayed_not_saved(self):
        r = check_handoff(ev(key_created=True, copied=False,
                             saved_to_vault=False,
                             still_on_display_page=True))
        self.assertEqual(r["verdict"], "displayed_but_not_saved")

    def test_display_gone_never_copied_is_lost(self):
        r = check_handoff(ev(key_created=True, copied=False,
                             saved_to_vault=False,
                             still_on_display_page=False))
        self.assertEqual(r["verdict"], "display_gone_key_lost")

    def test_displayed_in_unreachable_channel(self):
        r = check_handoff(ev(channel="cloud_browser",
                             user_can_take_over=False, key_created=True,
                             copied=False, saved_to_vault=False,
                             still_on_display_page=True))
        self.assertEqual(r["verdict"], "wrong_channel_key_unreachable")

    def test_saved_unknown_is_insufficient(self):
        r = check_handoff(ev(key_created=True, copied=True,
                             saved_to_vault=None))
        self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_copied_and_page_both_unknown_is_insufficient(self):
        r = check_handoff(ev(key_created=True, copied=None,
                             saved_to_vault=False,
                             still_on_display_page=None))
        self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_page_unknown_not_copied_is_insufficient(self):
        r = check_handoff(ev(key_created=True, copied=False,
                             saved_to_vault=False,
                             still_on_display_page=None))
        self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_reviewable_not_saved_prompts_save(self):
        r = check_handoff(ev(show_once=False, key_created=True,
                             copied=False, saved_to_vault=False,
                             still_on_display_page=False))
        self.assertEqual(r["verdict"], "displayed_but_not_saved")

    def test_created_unknown_is_insufficient(self):
        r = check_handoff(ev(key_created=None))
        self.assertEqual(r["verdict"], "insufficient_evidence")


class TestMalformedEvidence(unittest.TestCase):
    def test_non_dict_is_insufficient(self):
        for bad in (None, [], "yes", 42):
            r = check_handoff(bad)
            self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_empty_dict_is_insufficient_not_safe(self):
        r = check_handoff({})
        self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_bad_channel_value_is_insufficient(self):
        r = check_handoff(ev(channel="carrier_pigeon"))
        self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_non_bool_field_is_insufficient(self):
        r = check_handoff(ev(user_present="yes"))
        self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_int_is_not_bool(self):
        r = check_handoff(ev(user_present=1))
        self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_extra_field_refused(self):
        # A caller passing an actual key value must be refused, not
        # judged -- this checker only ever handles boolean evidence.
        record = ev()
        record["api_key"] = "placeholder-not-a-real-key"
        r = check_handoff(record)
        self.assertEqual(r["verdict"], "insufficient_evidence")


class TestReviewRegressions(unittest.TestCase):
    """Cases from the pre-publish four-gate review, round 1."""

    def test_non_string_key_is_insufficient_not_crash(self):
        for bad in ({1: True}, {"channel": "user_device", 1: True}):
            r = check_handoff(bad)
            self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_extra_field_name_never_echoed(self):
        # A secret mistakenly passed as a field *name* must not be
        # reflected into reasons (and from there into logs).
        record = ev()
        record["placeholder-secret-as-field-name"] = True
        r = check_handoff(record)
        self.assertEqual(r["verdict"], "insufficient_evidence")
        self.assertFalse(any("placeholder-secret" in x
                             for x in r["reasons"]))

    def test_user_device_cannot_take_over_is_contradiction(self):
        r = check_handoff(ev(user_can_take_over=False))
        self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_user_device_cannot_take_over_after_creation(self):
        r = check_handoff(ev(user_can_take_over=False, key_created=True,
                             copied=False, saved_to_vault=False,
                             still_on_display_page=True))
        self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_rescue_window_user_absent_unreachable(self):
        r = check_handoff(ev(channel="cloud_browser", user_present=False,
                             user_can_take_over=True, key_created=True,
                             copied=False, saved_to_vault=False,
                             still_on_display_page=True))
        self.assertEqual(r["verdict"], "wrong_channel_key_unreachable")

    def test_after_creation_show_once_unknown(self):
        r = check_handoff(ev(show_once=None, key_created=True,
                             copied=False, saved_to_vault=False,
                             still_on_display_page=True))
        self.assertEqual(r["verdict"], "insufficient_evidence")

    def test_copied_unknown_but_page_open_is_rescue(self):
        r = check_handoff(ev(key_created=True, copied=None,
                             saved_to_vault=False,
                             still_on_display_page=True))
        self.assertEqual(r["verdict"], "displayed_but_not_saved")

    def test_rescue_on_user_device_presence_unknown(self):
        # On the user's own device an unknown presence still leaves a
        # blocking displayed_but_not_saved, never a pass.
        r = check_handoff(ev(user_present=None, key_created=True,
                             copied=False, saved_to_vault=False,
                             still_on_display_page=True))
        self.assertEqual(r["verdict"], "displayed_but_not_saved")

    def test_rescue_window_presence_unknown_off_device(self):
        r = check_handoff(ev(channel="cloud_browser", user_present=None,
                             user_can_take_over=True, key_created=True,
                             copied=False, saved_to_vault=False,
                             still_on_display_page=True))
        self.assertEqual(r["verdict"], "insufficient_evidence")


class TestSummarize(unittest.TestCase):
    def test_counts_and_blocking(self):
        results = [check_handoff(ev()),
                   check_handoff(ev(user_present=False)),
                   check_handoff({}),
                   check_handoff(ev(key_created=True,
                                    saved_to_vault=True))]
        s = summarize(results)
        self.assertEqual(s["total"], 4)
        self.assertEqual(s["counts"]["safe_to_hand_over"], 1)
        self.assertEqual(s["counts"]["completed_and_saved"], 1)
        # insufficient_evidence blocks; it is not a pass.
        self.assertEqual([b["index"] for b in s["blocking"]], [1, 2])

    def test_malformed_entries_block(self):
        s = summarize([{"verdict": "nonsense"}, None, {}])
        self.assertEqual(s["counts"]["insufficient_evidence"], 3)
        self.assertEqual(len(s["blocking"]), 3)

    def test_unhashable_verdict_counts_as_insufficient(self):
        s = summarize([{"verdict": []}, {"verdict": {}}])
        self.assertEqual(s["counts"]["insufficient_evidence"], 2)
        self.assertEqual(len(s["blocking"]), 2)

    def test_empty(self):
        s = summarize([])
        self.assertEqual(s["total"], 0)
        self.assertEqual(s["blocking"], [])


if __name__ == "__main__":
    unittest.main()
