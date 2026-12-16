"""Offline audit of "show-once" API key creation hand-off safety.

Many providers display a newly created API key exactly once. If that
creation happens in a channel the key's owner cannot reach -- a cloud
browser, a remote machine, an automation run -- the key is shown to
nobody who can keep it, and it is lost the moment the page moves on.

This module judges *evidence* about a planned or finished creation. It
never sees, stores, or transmits a real key: every input is a boolean
or a small enum. It does no I/O and no network access. Collecting the
evidence (which channel, whether the user is present, whether the page
is still showing the key) is the caller's job; this code only decides
what the evidence means.

Iron rules:

- Missing or malformed evidence is never "safe". It is
  ``insufficient_evidence``, and ``summarize()`` counts it as blocking.
- A show-once key must not be created while the user is absent, or in
  a channel the user cannot take over. That decision belongs *before*
  creation, not after.
- Copied-but-not-saved is never safe. A clipboard is not a vault.
"""

CHANNELS = ("user_device", "cloud_browser", "remote_machine",
            "automation", "unknown")

VERDICTS = (
    "safe_to_hand_over",
    "wrong_channel_key_unreachable",
    "displayed_but_not_saved",
    "user_absent_do_not_create",
    "display_gone_key_lost",
    "completed_and_saved",
    "insufficient_evidence",
)

# Verdicts that do not block a workflow. Everything else blocks,
# including insufficient_evidence: "we don't know" must never be
# treated as a pass.
NON_BLOCKING = ("safe_to_hand_over", "completed_and_saved")

_BOOL_FIELDS = (
    "show_once",
    "user_present",
    "user_can_take_over",
    "key_created",
    "copied",
    "saved_to_vault",
    "still_on_display_page",
)
_FIELDS = ("channel",) + _BOOL_FIELDS


def _result(verdict, reasons):
    return {"verdict": verdict, "reasons": list(reasons)}


def _validate(evidence):
    """Return a list of problems; empty means the evidence is usable.

    A missing field is not a problem by itself: it reads as "unknown"
    (None) and the decision logic treats unknown as never-safe.
    Unknown *extra* fields are a problem -- in particular, if a caller
    tries to pass an actual key value through this checker, the record
    is refused rather than judged.
    """
    if not isinstance(evidence, dict):
        return ["evidence is not a dict"]
    problems = []
    extra = set(evidence) - set(_FIELDS)
    if extra:
        # Count only, never echo the names: a caller that mistakenly
        # passes a secret as a field *name* must not get it reflected
        # back into reasons, logs, or CI output. (Also keeps non-string
        # keys from crashing the validation itself.)
        problems.append("%d unexpected field(s) refused" % len(extra))
    channel = evidence.get("channel")
    if channel is not None and channel not in CHANNELS:
        problems.append("channel must be one of %s or None"
                        % "/".join(CHANNELS))
    for field in _BOOL_FIELDS:
        value = evidence.get(field)
        if value is not None and not isinstance(value, bool):
            problems.append("%s must be True, False, or None" % field)
    return problems


def check_handoff(evidence):
    """Judge one key-creation hand-off from boolean/enum evidence.

    Evidence fields (all optional; missing reads as unknown):

    - ``channel``: where creation happens or happened -- one of
      CHANNELS, or None if unknown.
    - ``show_once``: the provider displays the key only once.
    - ``user_present``: the key's owner is present right now.
    - ``user_can_take_over``: the owner can personally operate the
      creation channel (click, copy) -- being able to *watch* a cloud
      browser is not the same as being able to copy from it.
    - ``key_created``: False for a pre-creation check, True after.
    - ``copied``: someone copied the displayed key.
    - ``saved_to_vault``: the key is stored in a password manager or
      equivalent vault.
    - ``still_on_display_page``: the one-time display is still open.

    Returns ``{"verdict": ..., "reasons": [...]}``.
    """
    problems = _validate(evidence)
    if problems:
        return _result("insufficient_evidence", problems)

    channel = evidence.get("channel")
    show_once = evidence.get("show_once")
    present = evidence.get("user_present")
    takeover = evidence.get("user_can_take_over")
    created = evidence.get("key_created")
    copied = evidence.get("copied")
    saved = evidence.get("saved_to_vault")
    still = evidence.get("still_on_display_page")

    # Already created and in the vault: done, whatever else is unknown.
    if created is True and saved is True:
        return _result("completed_and_saved",
                       ["key created and saved to vault"])

    if created is None:
        return _result("insufficient_evidence",
                       ["unknown whether the key was created yet"])

    if created is False:
        return _check_before_creation(channel, show_once, present,
                                      takeover)
    return _check_after_creation(channel, show_once, present, takeover,
                                 copied, saved, still)


def _check_before_creation(channel, show_once, present, takeover):
    if show_once is None:
        return _result("insufficient_evidence",
                       ["unknown whether the key is shown only once"])
    if show_once is False:
        return _result("safe_to_hand_over", [
            "key can be viewed again later, so the creation channel "
            "cannot strand it; still save it to a vault after creation"])
    # Show-once from here: the creation moment is the only chance.
    if channel is None or channel == "unknown":
        return _result("insufficient_evidence",
                       ["creation channel unknown for a show-once key"])
    if present is None:
        return _result("insufficient_evidence",
                       ["unknown whether the user is present"])
    if present is False:
        reasons = ["show-once key must not be created while the user "
                   "is absent; nobody can keep what is displayed"]
        if channel != "user_device":
            reasons.append("channel is also not the user's own device")
        return _result("user_absent_do_not_create", reasons)
    if channel != "user_device":
        if takeover is None:
            return _result("insufficient_evidence", [
                "unknown whether the user can take over the %s channel"
                % channel])
        if takeover is False:
            return _result("wrong_channel_key_unreachable", [
                "show-once key would be displayed in %s, which the "
                "user cannot operate or copy from; create it on the "
                "user's own device instead" % channel])
        return _result("safe_to_hand_over", [
            "user is present and can take over the %s channel; hand "
            "over before creating so the user copies and saves the "
            "key personally" % channel])
    if takeover is False:
        return _result("insufficient_evidence", [
            "contradictory evidence: channel is the user's own device "
            "but the user reportedly cannot take it over"])
    return _result("safe_to_hand_over", [
        "show-once key will be created on the user's own device with "
        "the user present; hand over before creating"])


def _check_after_creation(channel, show_once, present, takeover, copied,
                          saved, still):
    # saved is True was handled by the caller.
    if saved is None:
        return _result("insufficient_evidence",
                       ["unknown whether the key reached a vault"])
    # Created, definitely not saved.
    if show_once is None:
        return _result("insufficient_evidence",
                       ["unknown whether the key is shown only once"])
    if show_once is False:
        return _result("displayed_but_not_saved", [
            "key exists but is not in a vault; it can be viewed again, "
            "so save it now"])
    if copied is True:
        return _result("displayed_but_not_saved", [
            "key was copied but not saved to a vault; a clipboard is "
            "not storage -- save it now"])
    if copied is None and still is not True:
        return _result("insufficient_evidence", [
            "unknown whether the show-once key was copied, and the "
            "display page is not confirmed open"])
    if copied is False:
        if still is None:
            return _result("insufficient_evidence", [
                "show-once key not copied or saved, and unknown "
                "whether the display page is still open"])
        if still is False:
            return _result("display_gone_key_lost", [
                "show-once key was created, never copied or saved, "
                "and the display is gone; revoke it and create a new "
                "one on the user's own device"])
    # Display still open (copied False or unknown): rescue window.
    # A rescue needs a person: absent user means nobody can act on
    # "save it before leaving the page", whatever the channel.
    if present is False:
        return _result("wrong_channel_key_unreachable", [
            "show-once key is displayed but not saved and the user is "
            "absent, so nobody can rescue it before the page moves on"])
    if channel is None or channel == "unknown":
        return _result("insufficient_evidence", [
            "key is displayed but not saved, and the channel is "
            "unknown, so reachability cannot be judged"])
    if channel != "user_device":
        if takeover is None:
            return _result("insufficient_evidence", [
                "key is displayed in %s but not saved, and unknown "
                "whether the user can take over that channel" % channel])
        if takeover is False:
            return _result("wrong_channel_key_unreachable", [
                "show-once key is displayed in %s, which the user "
                "cannot operate or copy from, and it is not saved; "
                "it will be lost when the page moves on" % channel])
        if present is None:
            return _result("insufficient_evidence", [
                "key is displayed in %s but not saved, and unknown "
                "whether the user is present to rescue it" % channel])
    elif takeover is False:
        return _result("insufficient_evidence", [
            "contradictory evidence: channel is the user's own device "
            "but the user reportedly cannot take it over"])
    return _result("displayed_but_not_saved", [
        "show-once key is still displayed but not saved; copy it into "
        "a vault before leaving the page"])


def summarize(results):
    """Count verdicts and list the blocking ones.

    ``results`` is an iterable of dicts as returned by
    ``check_handoff``. Malformed entries count as
    ``insufficient_evidence`` -- and therefore blocking -- rather than
    being silently dropped.
    """
    counts = {verdict: 0 for verdict in VERDICTS}
    blocking = []
    total = 0
    for index, entry in enumerate(results):
        total += 1
        verdict = entry.get("verdict") if isinstance(entry, dict) else None
        if not isinstance(verdict, str) or verdict not in counts:
            verdict = "insufficient_evidence"
        counts[verdict] += 1
        if verdict not in NON_BLOCKING:
            blocking.append({"index": index, "verdict": verdict})
    return {"counts": counts, "blocking": blocking, "total": total}
