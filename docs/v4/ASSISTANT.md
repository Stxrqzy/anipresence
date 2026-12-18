# Desktop AI Assistant

Open **AI Assistant** in the sidebar and check the profile name at the top.
Pick an idea to edit, or type a question. **Enter** sends, **Shift+Enter**
adds a line. Questions can contain up to 1,000 characters. **Stop** discards
the current turn. **Retry** asks the last question again using the current
mode and replaces its answer on success.

## What to ask

| Try this | What the assistant uses |
| --- | --- |
| “Recommend short finished fantasy without horror” | AniList filters, Taste DNA, excluded tags and feedback. Short means up to 12 episodes. |
| “Anime like Frieren” | The matched title as a recommendation seed. Check the title if a name has several adaptations. |
| “Why the second one?” | The most recent result cards in this conversation. |
| “Compare Frieren and Violet Evergarden” | Shared and distinct genres, studios, runtime and scores where available. |
| “Analyze my taste” | List status, ratings, rewatches, genre choices and feedback. |
| “What should I continue?” | Your current, repeating and paused entries, skipping known unreleased episodes. |
| “Plan a 60 minute session” | Up to five library picks, one episode each, counting only known runtimes. |
| “What’s airing next?” | Upcoming episodes from your last library refresh, in local time. Air dates do not guarantee streaming availability. |
| “Watch order for Fullmetal Alchemist” | AniList prequel and sequel links with a release-date tie break. Use **Actions → Watch order** for the larger graph. |

The local assistant understands English patterns. For a specific title try
“Tell me about …”. To improve results, refresh **Library**, rate a few anime
and set your genre preferences. A recommendation is a choice from a bounded
pool, not a search through every anime.

## Choose a provider

- **Local + AniList** is the default. Ranking and answers run on this PC.
  Catalogue requests can send title searches, filters and anime IDs to
  AniList. The assistant does not send chat to Google in this mode.
- **Library only** answers from the current profile's saved list and taste
  preferences. Cards use cached covers only. Actions that could open a site,
  fetch data or sync a change are disabled, including in private sessions.
- **Gemini + AniList** requires a key enabled for the active desktop profile.
  Use **AI settings** and follow [the setup guide](GEMINI.md), then choose this
  mode in the assistant. Enabling recommendations alone does not send chats.
  Google receives the current question, up to four recent unguarded Gemini
  exchanges in this chat, local findings, a taste summary, selected rated or
  dropped examples, and up to 16 candidates with relevant list and catalogue
  facts. Prior local questions are not included as chat messages. A follow-up
  can include facts from earlier result cards.

The desktop uses the existing protected key and selected model. The key goes
in a request header; the request uses `store: false`. [Google's API terms](https://ai.google.dev/gemini-api/terms),
quotas and pricing apply. Free-tier data may be used to improve Google products.
Cancelling cannot recall a request already sent. Keep personal details out of
questions. The assistant filters common credential patterns and excludes private
notes, journals, browsing URLs, cover images and URLs, streaming destinations,
account names and tokens from Gemini's library context.
See [AniPresence privacy](PRIVACY.md).

## Spoilers and actions

**Spoiler guard** is enforced when the current profile uses Standard or Strict
spoiler protection. You can also switch it on manually. Guarded replies use
metadata and local explanations; Gemini can select supplied IDs but cannot
supply prose. Earlier free-form Gemini commentary is hidden while guarded.
The guard does not hide what you typed. The assistant omits synopses, episode
titles, arc names, marked spoiler tags and adult entries from its source data.
With the guard off, generated text may be inaccurate. Check the source cards.

Cards show series covers from AniList's image service through the desktop poster
cache. Missing or invalid covers use a placeholder. In online modes, choose
**Actions → Search on Netflix** (or your selected site) to search for the
card's title in your browser. Choose the provider or a custom search template
in **Settings → Streaming destination**. This searches for the title; it
doesn't confirm availability or resume a previously visited episode.

**Details** opens the desktop title page. **Actions** also offers a follow-up,
Smart Queue, Plan to watch, franchise navigation, the AniList page and taste
feedback. A model cannot execute actions, supply a destination URL or create
an actionable title ID. Queue and AniList edits require confirmation. Plan to
watch requires a connected account; edit existing list entries in Details.
Like or hide updates that profile's taste preferences; **Undo feedback** removes
the vote without changing AniList progress.

## History and troubleshooting

- **New chat** starts without previous context. The conversation picker reopens
  recent chats. **History** deletes one or all conversations for this profile
  after confirmation. Completed turns are stored locally in `private.sqlite3`,
  outside portable backups and Companion sync. The rolling limit is 16 chats
  with 16 turns each, subject to a combined 512,000-byte limit. Older chats
  are removed first. Profile separation is not encryption of the database.
- **Temporary** starts a fresh in-memory chat. It affects history, not provider
  selection. Switching profiles discards unsent drafts and temporary chats.
  Incognito or Privacy mode forces Library only, disables saving actions and
  keeps the session out of history.
- If Gemini is unavailable, over quota, missing a key or returns invalid data,
  use the local answer shown with the status. Check model access in AI settings
  or retry later. If AniList is unavailable, try a library question. The source
  and provider appear on each answer.
- A history conflict or unavailable database leaves the reply on screen
  without overwriting saved chats. Copy it before reopening the page.

Focused checks: `python -m pytest -q tests/test_assistant.py tests/test_assistant_ui.py tests/test_recommendation_engine.py`.
