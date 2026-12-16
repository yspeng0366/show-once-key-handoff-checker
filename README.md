# show-once-key-handoff-checker

Offline pure functions that audit whether creating a **show-once API
key** is safe in the channel you are about to use — before the key is
displayed to nobody who can keep it.

Many providers show a newly created key exactly once. Create it in a
cloud browser, on a remote machine, or from an automation run while
the owner is absent or cannot operate that channel, and the one
display is wasted: the key exists, nobody has it, and the only fix is
revoke-and-recreate. This checker turns that judgement into a
decision you can make *before* clicking "create", and re-check after.

You supply evidence you already have — booleans and one enum, never
the key itself:

| Field | Meaning |
|---|---|
| `channel` | `user_device` / `cloud_browser` / `remote_machine` / `automation` / `unknown` |
| `show_once` | The provider displays the key only once |
| `user_present` | The key's owner is present right now |
| `user_can_take_over` | The owner can personally operate and copy from this channel (watching a cloud browser is not copying from it) |
| `key_created` | `False` for a pre-creation check, `True` after |
| `copied` | Someone copied the displayed key |
| `saved_to_vault` | The key is stored in a password manager / vault |
| `still_on_display_page` | The one-time display is still open |

Any field may be `None` (unknown). Missing fields read as unknown.

## Verdicts

| Verdict | Meaning |
|---|---|
| `safe_to_hand_over` | Creation may proceed once the user takes over (or the key can be re-viewed later) |
| `user_absent_do_not_create` | Show-once key, owner absent — do not create yet |
| `wrong_channel_key_unreachable` | The key would be (or is being) displayed where the owner cannot reach it |
| `displayed_but_not_saved` | Key exists, not in a vault — copied-only counts here; a clipboard is not storage |
| `display_gone_key_lost` | Show-once display is gone, never copied or saved — revoke and recreate on the user's device |
| `completed_and_saved` | Created and in the vault; done |
| `insufficient_evidence` | Something needed is unknown or malformed — never treated as safe |

Iron rules: missing evidence is never "safe", and `summarize()`
counts `insufficient_evidence` as **blocking**, so a pipeline cannot
quietly treat "we don't know" as a pass. A record containing
unexpected fields is refused outright — if a caller tries to pass an
actual key value through this checker, it gets
`insufficient_evidence`, not a judgement.

## What this is not

- **No secret handling.** It never sees, stores, copies, or transmits
  a real key. Key-transfer and vault tools solve a different problem:
  moving a key you already hold. This judges the creation moment,
  when nobody holds it yet.
- **No evidence collection.** It does not inspect browsers, detect
  presence, or watch pages. The caller supplies the booleans; if the
  evidence is wrong, the verdict follows the evidence. Garbage in,
  honestly-labelled verdict out.
- **No provider integration.** Nothing here calls an API, creates
  keys, or knows any provider's rules. `show_once` is your input.

## Usage

```python
from show_once_handoff import check_handoff, summarize

# Example evidence only -- illustrative placeholders, not a real setup.
before = {
    "channel": "cloud_browser",
    "show_once": True,
    "user_present": True,
    "user_can_take_over": False,   # can watch, cannot copy from here
    "key_created": False,
}
print(check_handoff(before))
# {'verdict': 'wrong_channel_key_unreachable', 'reasons': [...]}

print(summarize([check_handoff(before)]))
# {'counts': {...}, 'blocking': [{'index': 0,
#   'verdict': 'wrong_channel_key_unreachable'}], 'total': 1}
```

See `config.example.yaml` for the evidence shape. All values in
examples are illustrative placeholders.

## Tests

```bash
python3 -m unittest discover -s tests
```

Zero dependencies; Python 3.9+ standard library only.

## License

MIT
