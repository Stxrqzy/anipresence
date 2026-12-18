import { esc, icon } from './ui.js';

const repo = 'https://github.com/Stxrqzy/anipresence';
const registry = `${repo}-extensions`;
const commands = `python -m pip install git+${repo}.git
anipresence-ext init my-site --id my-site --template html5 --domain anime.example.com
anipresence-ext validate my-site
anipresence-ext test my-site
anipresence-ext prepare my-site --output review-folder`;

export const developers = `<div class="wrap page guide">
  <h1>Developers</h1>
  <p class="intro">Add support for a website or share a desktop design.</p>
  <div class="row">
    <a class="button primary" href="https://stxrqzy.github.io/anipresence/1.0.0/">SDK reference ${icon('external')}</a>
    <a class="button" href="${repo}-extension-template">Extension template ${icon('external')}</a>
    <a class="button" href="${registry}">Community registry ${icon('external')}</a>
  </div>
  <section>
    <h2>Create an extension</h2>
    <p>In AniPresence, choose <strong>Extensions → Developer → Open Developer Studio</strong>. The <a href="${repo}/blob/main/docs/sdk/1.0.0/BUILDER.md">Visual builder guide</a> walks you through selecting a title, episode and player with Bridge 2.2.0. You can also use the CLI with Python 3.11+ and Git.</p>
    <div class="panel"><div class="row spread"><strong>PowerShell</strong><button class="quiet" data-copy="${esc(commands)}">${icon('copy', 16)}Copy commands</button></div>
    <pre tabindex="0"><code>${esc(commands)}</code></pre></div>
    <p>Replace the example domain, rules, icon and author before submitting. The CLI writes a local review folder. Nothing is uploaded.</p>
    <details><summary>Manifest, rules and permissions</summary>
      <p>Declare your ID, version, compatible desktop and Bridge versions, exact domains and capabilities in the <a href="${repo}/blob/main/anipresence_sdk/schemas/manifest.schema.json">manifest</a>. Subdomains need their own entries. Use <a href="${repo}/blob/main/anipresence_sdk/schemas/rules.schema.json">declarative rules</a> to read the title, episode and playback state. Packages cannot run custom scripts.</p>
      <ul>
        <li><code>anime.detect</code> — required for detection.</li>
        <li><code>document.read</code> — extract selected page elements.</li>
        <li><code>metadata.read</code> — read specified public metadata fields.</li>
        <li><code>player.read</code> — inspect playback snapshots. Declare embedded player domains separately.</li>
      </ul>
    </details>
    <details><summary>Test and package</summary>
      <p>Include synthetic success and no-match fixtures. Import the project in Developer Studio and review permissions. Enable development mode and the project, then try Test Detection on an authorized tab. Remove private data from captured fixtures before sharing them.</p>
      <p>Use <code>anipresence-ext build my-site --output my-site.apext</code> to package a tested project. The developer import is separate from Marketplace installation.</p>
    </details>
  </section>
  <section>
    <h2>Themes, presence presets and dashboard layouts</h2>
    <p>Start with a downloadable example from <a href="#/themes">Themes</a>, <a href="#/presets">Presets</a> or <a href="#/layouts">Layouts</a>. A <code>.apcontent</code> file is UTF-8 JSON with a 4 MB limit.</p>
    <p>Use schema 1, a lowercase hyphenated ID, a major.minor.patch version, name, description, publisher and kind. The <code>data</code> field depends on the kind:</p>
    <ul>
      <li><strong>theme</strong> — base palette, accent and embedded images.</li>
      <li><strong>preset</strong> — Rich Presence templates, timing, buttons, artwork and spoiler settings.</li>
      <li><strong>layout</strong> — section order, hidden and pinned sections, sizes and densities.</li>
    </ul>
    <p><a href="${repo}/blob/main/docs/v4/CREATIVE.md">Create and export a design ${icon('external', 16)}</a></p>
    <a href="${repo}/blob/main/src/core/creative.py">View the validation rules ${icon('external', 16)}</a>
  </section>
  <section>
    <h2>Submit for review</h2>
    <p>Read the <a href="${registry}/blob/main/CONTRIBUTING.md">registry guidelines</a> and fork the registry. For extensions, copy the contents of the prepared <code>source/</code> folder into <code>extensions/&lt;manifest-id&gt;/</code> and include the publisher mapping in <code>publishers.json</code>.</p>
    <p>Include a license, redistributable artwork, release notes, test results and package digest. Explain requested access and known limitations. Maintainers verify ownership and review source before signing. Always bump the version when changing published files.</p>
    <a class="button" href="${registry}/compare">Open a pull request ${icon('external')}</a>
  </section>
  <section>
    <h2>Installation links</h2>
    <p>Share an item page using its Copy link button. To open a listed item directly in the desktop app, use <code>anipresence://install/{kind}/{id}</code>. The app resolves the item independently and asks the user to confirm. Built-in detectors are managed in the app.</p>
  </section>
</div>`;

export const privacy = `<div class="wrap page guide">
  <h1>Marketplace privacy</h1>
  <p class="intro">You can browse, download and open items in the app without signing in.</p>
  <section>
    <h2>Community accounts</h2>
    <p>To sign in, prove ownership of your GitHub account with a temporary gist. The Marketplace checks the gist through GitHub’s API or, when rate limited, its GitHub Gist page and verification file. It stores your numeric GitHub ID and username. The gist URL and contents are discarded. You can delete the gist after verification.</p>
    <p>A secure session cookie lasts seven days or until you sign out. Your profile, ratings and reviews are public. Avatars load from GitHub. Edit or delete your reviews from the item page. Only moderators see reports. Moderation actions are logged.</p>
  </section>
  <section>
    <h2>Downloads, installs and trending</h2>
    <p>A download counts when the service sends a verified attachment. It cannot confirm that the transfer finished. Optional desktop install reports contain the item type, ID, version and SHA-256 checksum.</p>
    <p>The service counts one download per 24 hours and one install per 30 days for each package version and network address. Shared addresses and network changes can affect totals. Trending weights recent downloads and installs across seven UTC days.</p>
    <p>To limit abuse and duplicate counts, the service uses expiring keyed hashes of network addresses and keeps aggregate daily totals. It does not store raw IP addresses in the Marketplace database.</p>
    <a href="${repo}/blob/main/docs/v4/PRIVACY.md">Desktop privacy guide ${icon('external', 16)}</a>
  </section>
</div>`;
