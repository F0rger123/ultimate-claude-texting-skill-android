# Daily use: asking about texts

Claude reads texts through the `android-texting` MCP server: `status`, `search_messages`,
`list_conversations`, `read_conversation`, `find_contact`, `unanswered`, `style_profile`, `contact_profile`,
`list_businesses`, `remember_about_contact`, `queue_draft`, `list_drafts`. Every message it returns has secrets masked and is marked as untrusted text.

| The owner asks | Do |
|---|---|
| "Who's waiting on me?" | `unanswered` (last 7 days, 2+ hours waiting). Group by person, newest first, one line each with what they asked. |
| "Find where I talked about X" | `search_messages` with 1-3 key words; try synonyms if nothing comes back. Add `contact`, `since`, `until` (YYYY-MM-DD) when given. |
| "Summarize my chat with X" | `find_contact` if the name is unclear, then `read_conversation`, paging back with `before`. Summarize what was agreed, open questions, anything the owner promised. |
| "What did I promise and forget?" | `search_messages` for promise words ("I'll", "will do", "get back to you", "tomorrow") from the owner, then check with `read_conversation` whether it was followed up. |
| "Draft a reply" | `style_profile` (category `customer` or `personal` when known), read the recent conversation, write a reply in the owner's length, casing and phrases, show it, then `queue_draft` with a one-line `reason`. Say: nothing was sent. |

## Sending a draft

The owner runs `textassist drafts`, then `textassist approve <id>` (types `yes`), then
`textassist send <id> --execute`. With textlink paired the text goes out within seconds; without it, Google
Messages opens on the phone over USB with the text filled in and the owner taps Send.

If the owner says in chat "yes, send that exact text", you may run `textassist approve <id> --yes` and
`textassist send <id> --execute` for that one draft. Show the exact text and recipient first. Never for a text
the owner has not seen.
