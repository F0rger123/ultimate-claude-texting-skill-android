# Daily reminder texts to yourself

`scripts/remind_self.py "text"` texts the owner's own number, and only that number.

## Set up (the owner does this)

In `config.toml`:

```toml
owner_number = "+15555550100"            # the owner's own number
auto_send_numbers = ["+15555550100"]     # standing yes for reminders to myself
```

Test it: `python scripts/remind_self.py "Test reminder"`. It prints `sent:` or `not sent:` with the reason
(quiet hours, kill switch, ...). The global mode stays `READ_ONLY`.

## Run it every morning

Create a Claude Code scheduled task (Claude desktop app > Scheduled, or ask Claude to create one), daily at
for example 08:20, with a prompt like this:

```
Send the owner ONE short morning reminder text to their own number.
1. Read today's and tomorrow's events from the calendar connector, if there is one.
2. Read <data folder>\reports\open-items.md (their open to-dos) if it exists.
3. Read <data folder>\reports\reminders-log.md. Do not repeat yesterday's wording or lead with the same item
   two days running. Mention at most 2 open items.
4. Write a plain, friendly text under 320 characters, no markdown. Lead with today's most important item and
   its time. If nothing matters today, send something short and useful, or nothing.
5. Never include passwords, codes, account numbers or private details about other people.
6. Send it with exactly: python scripts/remind_self.py "YOUR TEXT"   (from <repo>, PYTHONIOENCODING=utf-8).
   Never send to any other number or by any other method. Never edit config.toml.
7. Append one line to reminders-log.md: the date and the exact text sent, or "skipped: reason".
8. Do not start, stop or edit textlink. If the send fails, log the error and stop.
```
