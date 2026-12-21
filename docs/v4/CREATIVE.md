# Themes, presence presets and dashboard layouts

Open **Settings → Appearance & fonts**. Choose **Manage…** next to Themes,
Presence presets or Dashboard layouts to preview and apply built-ins, local
creations and Marketplace installs. **Browse Marketplace** opens the matching
[themes](https://anipresence-marketplace.tnahexy.workers.dev/#/themes),
[presets](https://anipresence-marketplace.tnahexy.workers.dev/#/presets) or
[layouts](https://anipresence-marketplace.tnahexy.workers.dev/#/layouts) page.

## Using a package

1. Choose Install on the site and review the item and account in AniPresence.
   For a downloaded Marketplace file, choose **Manage… → Import verified…**.
2. Installing adds the package to the active account's library. Choose **Apply**
   to copy its settings into the live editor. Themes pin the accent; presence
   changes take effect on the next playback update. Existing limits on public
   sharing still apply.
3. You can also select an installed theme in **Atmospheric artwork**, load a
   preset into the **Presence designer** draft, or use **Customize dashboard →
   Layout preset → Apply preset to draft**. Save the draft to keep edits.
4. **Update / reinstall** requests the item through the Marketplace verifier.
   Apply the updated version when ready. **Remove** deletes the installed
   package; your applied settings and editable copies are kept.

The local profile and each AniList account have separate libraries, custom
themes, accent settings, presence designs and dashboard layouts. Switching
accounts closes the previous account's editors. Existing preferences belong
to the first active profile. Package receipts and contents are stored locally
in the private database, outside portable account backups.

## Creating and sharing

1. In **Manage…**, choose **Customize…**. Save the theme, presence design or
   dashboard arrangement in its editor. In the theme editor, **Colors &
   transparency…** sets the background, panel, text, muted text and border
   colors and the transparency of the banner, sidebar artwork and panels.
   The preview also shows glass opacity, blur intensity and corner radius.
   **Wallpaper** replaces playback artwork until reset. Exported themes
   include a still copy of your wallpaper, so check the image before sharing.
2. Select **Save current as package…**, enter a name, description and version,
   and save. The new local package is selected. **Export…** writes that
   selection as a `.apcontent` file. Review artwork and any custom text or
   public artwork URLs before sharing.
3. Use **Import local…** in the corresponding category to load a local creation.
   Local files use publisher `local` and IDs beginning `local-`. They cannot
   replace another publisher's installation. A publisher name in a file alone
   does not confer Marketplace verification.

The standalone theme editor's `.json` import/export remains available for
older portable themes. To make one into a package, save and apply it first,
then use **Save current as package…**.

Local wallpapers can be animated GIF or WebP files up to 8 MB and 2.1
megapixels. AniPresence copies the animation into the local themes folder.
The editor and portable exports use the first frame. Playback is capped at
12.5 frames per second and pauses while the desktop is minimized or hidden.
Turn off **Smooth transitions** for a still wallpaper. Incognito, OLED and
Low resource mode hide the wallpaper. To see the theme's own corner radius
and opacity, move the corresponding sliders in Appearance & fonts to **Theme**.

## Schema 1

One UTF-8 JSON object, at most **4,000,000 bytes** including images. All
envelope keys are required. Unknown fields, duplicate keys and non-finite
numbers are rejected. IDs are lowercase ASCII slugs of 3–57 characters;
publishers use 3–64. Start with a letter, use digits or letters and single
interior hyphens. Versions use `major.minor.patch` with 1–4 digits per component
and no leading zeroes. Name and description are plain text, 1–60 and 1–500
characters respectively. For example:

```json
{
  "schema": 1,
  "kind": "theme",
  "id": "local-soft-violet",
  "version": "1.0.0",
  "name": "Soft Violet",
  "description": "Violet with a quiet sidebar.",
  "publisher": "local",
  "data": {
    "base": "Midnight Violet",
    "accent": "#987aff",
    "images": {},
    "colors": {"background": "#100e18", "surface": "#201d30"},
    "transparency": {"top_banner": 10, "sidebar": 45, "panels": 15}
  }
}
```

- **`theme`**: `base` is one of the eight built-in palette names, `accent`
  is `#RRGGBB`, and `images` optionally contains `top_banner`, `sidebar` and `wallpaper`
  as base64 PNG, JPEG or WebP rasters (up to 40 megapixels each). Omitted
  artwork falls back to the base. `colors` and `transparency` are optional
  maps. Color keys are `background`, `surface`, `text`, `muted`, `border`;
  values are six-digit hex colors. Transparency keys are `top_banner`,
  `sidebar`, `panels`, with integer percentages from 0 (opaque) to 100
  (hidden). Optional `effects` accepts integer `opacity` and `blur` values
  from 0 to 100 and a `radius` from 0 to 19 pixels. No paths or stylesheets
  are accepted.
- **`preset`**: `enabled`, `spoiler_free`, `watch_button` and `anilist_button`
  are booleans. `timing` is `progress`, `elapsed` or `hidden`. Each of
  `profiles.watching`, `paused`, `rewatching` and `spoiler` has `details` and
  `state` (up to 256 characters, using only designer placeholders). `artwork`
  maps up to 100 positive decimal AniList IDs to HTTPS image URLs on public
  DNS names, without credentials, queries, fragments or nonstandard ports.
- **`layout`**: `order` lists each dashboard section exactly once. `hidden`
  and `pinned` are unique section lists. `sizes` maps section IDs to `small`,
  `medium` or `large`; `densities` maps them to `comfortable` or `compact`.
  Export a built-in layout to get the section IDs. No library entries or
  watch history are included.

Schema 1 retains legacy presence fields and dashboard slots so previously
published file hashes remain valid. The editor skips retired sections when
previewing or applying a layout. Old public sharing restrictions remain in place.

## Catalogue integration

`src.core.creative.builtins()` returns fresh `stxrqzy` packages. Use
`encode(package)` for deterministic compact, sorted UTF-8 bytes before
hashing or signing. `decode(raw)` validates content, not registry trust.
Registry IDs prefix the package ID with `kind-`; desktop links use
`anipresence://install/<kind>/<id>`. After verification, call
`src.ui.creative.install(owner, package, digest)` with the lowercase SHA-256
of the canonical bytes. Offer `apply(owner, kind, identity)` separately.
`list_installed(owner)` returns the account's kind, ID, version and digest
receipts. `account_changed(owner)` binds the live editor settings at startup
and switches them on account transitions.
