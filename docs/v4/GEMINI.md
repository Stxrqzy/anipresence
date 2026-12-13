# Taste DNA 2.0 and optional Gemini

Start in **Discovery → For you**. AniList supplies catalogue data, public
favorites when available and recommendations related to up to four watched
titles. “Local” means ranking on your PC; uncached catalogue data still needs
AniList. Without a library, start from popular anime and favorite genres.
Only sections with eligible entries appear. **Plan to watch** is the exception
to excluding already-listed anime.

**Settings → AI Recommendations · Taste DNA 2.0** adjusts genre, theme,
studio, rating, popularity, recency, length and diversity weights (0–200%).
Enter comma-separated AniList tag names to exclude. Use **Reset weights**
then **Save recommendations** to undo weight changes. Edit genre choices in
Discovery's taste dialog. **More like this** strengthens related signals;
**Not interested**, fewer, hidden and already-watched choices remove that pick.
Feedback never changes your actual AniList progress. The taste dialog can
reset feedback.

## Connect your own key

1. Select the intended desktop profile. Open [Google AI Studio](https://aistudio.google.com/apikey)
   and create a key for a project you control. Check [pricing and quotas](https://aistudio.google.com/docs/pricing).
2. Paste it into the masked key field. Choose `gemini-3.8-flash` (default),
   `gemini-3.5-flash-lite` or `gemini-4-hydrogen` according to your project's
   access. **Test connection** asks for a short reply without library data.
3. Review [what Google receives](PRIVACY.md), check **Enable Gemini for this
   profile**, then **Save recommendations**. Return to **For you**. Look for
   **Gemini + local**, the explanation and the last generation time in Settings.
4. Uncheck and save for local ranking. **Clear key** removes the stored key and
   disables Gemini for this profile. Revoke a lost key in Google AI Studio too.

Gemini can rank up to 12 of 24 supplied IDs. Local ordering fills the rest.
The percentage is a model estimate, not a calibrated probability. Check
facts on AniList. Unknown IDs, duplicates, invalid scores, unexpected fields,
unsafe markup or invalid JSON discard the response. Network failures, missing
keys, denied models and quota limits fall back to local ranking.

Results are cached in memory per account for up to six hours (five minutes
after Gemini fallback). Library, preference and model changes affect reuse.
**Clear cache** invalidates the profile's ranked results; the public AniList
catalogue cache has its own lifetime. **Regenerate** can change the pool.
Wait at least a minute between generations. Incognito suppresses Gemini.
For authorization errors check model access and the key; for quota errors
wait or switch to local ranking. If Windows protection fails, restore access
to the original Windows profile before saving credentials.
