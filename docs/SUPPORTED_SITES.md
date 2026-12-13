# Supported sites and detection audit · 4.1.0

This is the bundled inventory introduced in 4.0.1, independent of [community
downloads](community/SETUP.md). [Report a bundled detector issue](https://github.com/Stxrqzy/anipresence/issues/new)
or [request website support](https://github.com/Stxrqzy/anipresence-extensions/issues/new?template=extension-request.yml).

Checked 12 December 2026. **22 → 17 default Extensions**: 16 compiled
adapters (including the custom-site adapter) and one declarative package.
There are 16 named services, two of them legacy. The secondary GoGoAnime
fallback shares its primary adapter's switch. Versions of the same package
are not separate services. AniPresence tracks playback; it does not supply it.

## What was verified

Public HTTP responses, redirects and markup were inspected without accounts,
challenges being solved, or protected media being accessed. A video tag can
be a trailer. **No provider's authenticated episode playback was certified.**
Subscription, region, device, DRM, language and client-side rendering can all
change what is visible. Wildcards below describe bounded hostname families,
not confirmed ownership or a list of recommended mirrors. Only representative
hosts can be inspected for an open-ended family.

| Adapter / host scope | Public inspection | Extraction and changes |
|---|---|---|
| Crunchyroll · `crunchyroll.com` | One Piece series and watch pages challenged (403). | CDP selects the structured episode matching the watch ID, including season and episode name when available. Avoids using adjacent recommendations. Bridge uses page title. |
| HIDIVE · `hidive.com` | `/season/24567` identified Oshi No Ko season 2. `/video/626053` returned a shell. | Skip season listings. Parse `/stream/…/season-N/E` or numeric season and episode; use title on other routes. Opaque video IDs are not episode numbers. |
| Netflix · `netflix.com` | Public listings and previews; Bridge 2.1.0 and CDP tested with sanitized snapshots. Authenticated playback pending. | Adapter 1.1.0 reads `/watch/…` player labels, Media Session, matching JSON-LD and page title. No title-page autoplay or inferred episode offsets. [Troubleshooting and acceptance](v4/NETFLIX.md). |
| Hulu · `hulu.com` | `/hub/anime` returned a catalogue; `/genre/anime` returned 404. | Ignore hub previews. Remove Watch/Streaming/Online wrappers and split explicit episodes from the title. |
| GoGoAnime · `gogoanime`, `gogo-stream`, `gogoplay` with optional digits and one suffix | **Legacy, unverified.** `gogoanime3.co` redirected to a parking-style host, `.cl` failed. `anitaku.to` and `.bz` failed; `.io/browse/` had listings but continuity was unconfirmed. [Reporting on stalled updates](https://torrentfreak.com/animefenix-shuts-down-gogoanime-anitaku-freezes-in-time-241202/). | Tighten host boundaries. Parse `-episode-N`, then title, then the original low-priority generic fallback. No Anitaku mapping added. |
| AnimePahe · `animepahe.ru`, `.su`, `.com`, `.org`, `.pw` | `.ru` redirected to `.su`; `.com` and `.org` to `.pw`. Destination connection failed or was challenged. `.net` redirected to `ww547.animepahe.net`. | Include observed redirect targets, exclude parked `.net`. `/an/` and `/a/` slugs or page title for opaque `/play/` links. Redirects alone do not certify the player. |
| Miruro · `miruro.*` | `www.miruro.com` named `.cx` as primary. `.cx`, `.to` and `.tv` challenged (403). | Match bounded `/watch` or `/info` IDs in paths or queries, including missing slugs. Use explicit `ep` or title; preserve direct AniList identity. |
| ani.pm · `ani.pm`, `www.ani.pm`, `ani.nz`, `ani.vg`, `anipm.pk` | All five challenged (403). | Exact hosts only. Path ordinal before current DOM selection before page title. Keep named episodes and direct AniList IDs. Never treat opaque `ep` tokens as ordinals. |
| Bilibili · `bilibili.tv`, `bilibili.com` | `.tv/en` returned anime listings intermittently; other requests including `.com/bangumi` returned 412. | Anchor both host suffixes. Strip branding from titles; read explicit EP, season/episode or CJK episode labels. |
| Prime Video · `primevideo.com` | `/genre/anime` returned anime titles; root intermittently unavailable. | Ignore genre pages. Remove the Prime Video prefix; use explicit labels and generic slug fallback. |
| Disney+ · `disneyplus.com` | Subscription page available; sampled collection and series paths returned 404. Regional catalogue unconfirmed. | Ignore browse/series routes. Clean branded titles and parse explicit episode labels; never interpret opaque numeric IDs as episode numbers. |
| WCOFun · `wco.*`, `wcostream.*`, `wcofun.*`, `wcoflix.tv` | `www.wcofun.net` and `.com` redirected to `www.wcoflix.tv`; target, `wco.tv` and `wcostream.tv` challenged. | Include the observed WCOFlix destination. Extract `-episode-N` before cleaning fallback slugs. |
| WatchCartoonOnline · `watchcartoononline.*` | `.com/detail/4178` exposed Attack on Titan, a video tag and selected Episode 1; `.io` timed out. | Bridge 2.0.1 and CDP read `#youarewatching` only on the exact `.com` and `www` hosts. Remove the site prefix and preserve “on Titan”. Else title/slug only. |
| AnimeTwist · `animetwist.*` | **Legacy, unverified.** `animetwist.net` and `twist.moe` failed to connect. Insufficient evidence of permanent closure or a successor. | Tighten hostname boundaries; retain generic title/slug rules. No `twist.moe` alias added. |
| KickAssAnime · `kaa.*` | `kaa.to` redirected to `kaa.lt`, which returned an anime-branded shell. `kickassanime.mx` timed out. | Anchor the existing `kaa` family, including both observed hosts; clean branded episode titles. No unrelated prefix matches. |
| Custom sites · account's configured names and domains | User-defined; tested with a synthetic host and a deliberate overlap. | Existing escaped host and subdomain matching; shared title and slug fixes. Exact-host preferences and priority overrides resolve conflicts. |
| RetroCrush 1.2.0 · `retrocrush.tv`, `www.retrocrush.tv` | Public front end returned a JavaScript shell; no server-rendered episode. | Existing reviewed HTTPS `/watch/` rules require an explicit episode. No inferred ordinal for movies. |

The shared parser keeps internal “on” and “at”, ignores common service-only and
challenge titles, and carries explicit season metadata into AniList search.
Episodes and seasons can be absent. A successful title extraction alone cannot
establish player state, catalogue accuracy, or a successful sync.

## Retirement evidence

These are original service identities, not every site subsequently using a name.
Timeouts, challenge pages and expired certificates alone were not retirement criteria.

- **AniWave / 9anime** — [ACE confirmed the original operation's shutdown](https://www.alliance4creativity.com/news/vietnamese-authorities-with-support-from-ace-take-down-worlds-largest-piracy-ring). The sampled domain returned only a domain title.
- **HiAnime / AniWatch / Zoro** — [farewell and closure timeline](https://www.documentarytube.com/blog/what-happened-to-zoro-to-the-aniwatch-and-hianime-rebrand-timeline) and [operator case](https://www.alliance4creativity.com/news/ace-applauds-vietnam-courts-ruling-against-operators-of-notorious-piracy-service).
- **KissAnime** — [original service closed in 2020](https://torrentfreak.com/piracy-giants-kissanime-and-kissmanga-shut-down-200815/).
- **AnimeDao** — [closure reported in 2023](https://torrentfreak.com/pirates-visited-animedao-17m-times-last-month-they-will-visit-no-more-230724/).
- **AnimeKisa** — [operator announced shutdown in 2022](https://torrentfreak.com/animekisa-tv-shuts-down-says-that-pirates-dont-like-to-pay-or-view-ads-220504/).

See [profile migration](v4/MIGRATION.md) for exact-pin retirement and backup handling.

## Reproducing the checks

- `tests/test_controller_extension.py::test_extension_matrix_player_and_anilist_matching`
  passes all 17 adapters through the controller with generated video position
  and duration, a common series/episode and a mocked AniList client. This is
  controlled test input, not a claim that every catalogue carries that series.
- `tests/test_official_extensions.py` covers host variants, structural selection,
  navigation, fallbacks, overlap, account isolation, recovery and migration.
  `tests/extension_metadata.cjs` exercises both shipped DOM readers. Local
  browser fixtures cover actual advancing playback separately from provider pages.
- In **Extensions → Installed**, select an enabled adapter and **Test Detection**
  while a matching Bridge video is open. This isolated check reports extracted
  field types. Refresh for live session diagnostics. It does not publish, write
  watch history, query AniList or poll websites.

## Artwork

The 17 local SVG tiles in `assets/integrations/icons` use four glyphs from
[Simple Icons 13.21.0](https://www.npmjs.com/package/simple-icons/v/13.21.0)
(Crunchyroll, Netflix, Prime Video and Bilibili; CC0) and 13 original illustrations.
These identify adapters, not publisher endorsements. See the [asset notice](../assets/integrations/LICENSE.txt).
Community and development packages supply their own bounded `icon.png`.
