import { $, avatar, date, dialog, empty, esc, icon, key, modal, number, options, request, segment, verified } from './ui.js';
import { account, loadReviews, loadProfile, moderation } from './community.js';
import { developers, privacy } from './guides.js';

const main = $('#main');
const releases = 'https://github.com/Stxrqzy/anipresence/releases/latest';
const kinds = {
  extension: ['Extensions', 'Detect playback on the sites you watch.'],
  theme: ['Themes', 'Bring a new palette and artwork to your desktop.'],
  preset: ['Presets', 'Choose what your friends see on Discord.'],
  layout: ['Layouts', 'Find a workspace that fits your screen.'],
};
const sorts = {
  default: 'Discover', trending: 'Trending', installs: 'Most installed', downloads: 'Most downloaded',
  rating: 'Top rated', updated: 'Recently updated', name: 'Name A–Z',
};
const filters = { all: 'All sources', official: 'Official', community: 'Community', bundled: 'Built-in', download: 'Downloadable' };
let catalogue, stats;
const metrics = item => stats?.[`${item.kind}/${item.id}`] || {};
const itemLink = item => `#/item/${key(item)}`;
const publisherLink = login => `#/publisher/${segment(login)}`;
const list = values => (values || []).map(v => `<li>${esc(v)}</li>`).join('');
function available(item) {
  if (item.official || item.bundled) return true;
  const registry = item.kind === 'extension' ? catalogue.registry : catalogue.registry?.creative;
  return registry?.expires * 1000 > Date.now();
}

function title(text) {
  document.title = text ? `${text} · AniPresence Marketplace` : 'AniPresence Marketplace';
}
function publisher(login) {
  const profile = Object.hasOwn(catalogue.publishers, login) ? catalogue.publishers[login] : null;
  return `${esc(profile?.name || login)}${profile?.verified ? verified : ''}`;
}
function mark(item) {
  const image = item.icon?.startsWith('/icons/') ? `<img src="${esc(item.icon)}" alt="" loading="lazy">` : '';
  return `<span class="mark">${image || icon(item.kind, 24)}</span>`;
}
function previews(item) {
  return (item.screenshots || []).filter(src => src.startsWith('/previews/'));
}
function rating(item) {
  const { count, rating } = metrics(item);
  return count > 0
    ? `<span class="metric stars" title="Average rating out of 5">${icon('star', 15)}${Number(rating).toFixed(1)} (${number(count)})</span>` : '';
}
function card(item) {
  const { installs, downloads } = metrics(item);
  const image = item.kind !== 'extension' && previews(item)[0];
  return `<article class="card">
    ${image ? `<div class="cover"><img src="${esc(image)}" alt="" loading="lazy"></div>` : ''}
    <div class="card-body">
      <div class="row">${!image || item.icon ? mark(item) : ''}
        <div><h3><a class="full-link" href="${itemLink(item)}">${esc(item.name)}</a></h3>
        <a class="byline" href="${publisherLink(item.publisher)}">${publisher(item.publisher)}</a></div>
      </div>
      <p>${esc(item.description)}</p>
      <div class="row metrics">
        <span class="badge">${item.bundled ? 'Built-in' : item.official ? esc(item.kind) : 'Community'}</span>
        ${rating(item)}
        ${installs > 0 ? `<span class="metric" title="Reported installs">${icon('install', 15)}${number(installs)}</span>`
          : downloads > 0 ? `<span class="metric" title="Downloads">${icon('download', 15)}${number(downloads)}</span>` : ''}
        <span class="forward">${icon('right')}</span>
      </div>
    </div></article>`;
}
const grid = items => `<div class="cards">${items.map(card).join('')}</div>`;

function compare(sort) {
  return (a, b) => {
    if (sort === 'name') return a.name.localeCompare(b.name, 'en');
    if (sort === 'updated') return (b.updated || '').localeCompare(a.updated || '');
    return (metrics(b)[sort] || 0) - (metrics(a)[sort] || 0)
      || (sort === 'rating' ? (metrics(b).count || 0) - (metrics(a).count || 0) : 0);
  };
}
function shelf(name, items, href) {
  if (!items.length) return '';
  return `<section class="shelf"><div class="row spread">
    <h2>${esc(name)}</h2><a class="text-link" href="${href}">View all ${icon('right', 16)}</a></div>
    ${grid(items.slice(0, 3))}</section>`;
}
function browse(kind, params) {
  const [heading, description] = kind ? kinds[kind] : ['Marketplace', 'Discover extensions, themes, presets and layouts for AniPresence.'];
  title(kind && heading);
  main.innerHTML = `<div class="hero"><div class="wrap">
    <h1>${heading}</h1><p>${description}</p>
    <div class="search">${icon('search', 20)}
      <input id="search" type="search" maxlength="150" value="${esc(params.get('q'))}" placeholder="Search ${kind ? heading.toLowerCase() : 'the marketplace'}…" aria-label="Search ${heading}" aria-keyshortcuts="/">
      <kbd>/</kbd>
    </div></div></div>
    <div class="wrap">
      <div class="toolbar">
        <nav aria-label="Categories">
          ${['', ...Object.keys(kinds)].map(k => `<a href="#/${k ? k + 's' : ''}" ${kind === k ? 'aria-current="page"' : ''}>
            ${icon(k || 'grid', 17)}${k ? kinds[k][0] : 'All'}</a>`).join('')}
        </nav>
        <div class="row controls">
          <select id="source" aria-label="Filter by source">${options(filters, params.get('source'))}</select>
          <label>${icon('sort', 17)}<select id="sort" aria-label="Sort items">${options(sorts, params.get('sort'))}</select></label>
        </div>
      </div>
      <div id="results"></div>
      <div class="build row"><span class="mark">${icon('code', 24)}</span>
        <div><h2>Build for AniPresence</h2><p>Start with a template and publish your first extension.</p></div>
        <a class="button" href="#/developers">Developer guide ${icon('right', 16)}</a></div>
    </div>`;

  const search = $('#search'), source = $('#source'), sort = $('#sort');
  function update() {
    const terms = search.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
    const query = new URLSearchParams();
    if (search.value) query.set('q', search.value);
    if (source.value !== 'all') query.set('source', source.value);
    if (sort.value !== 'default') query.set('sort', sort.value);
    const suffix = query.size ? `?${query}` : '';
    const base = `#/${kind ? kind + 's' : ''}`;
    if (suffix || location.hash) history.replaceState(null, '', base + suffix);
    document.querySelectorAll('.toolbar nav a').forEach(a => {
      a.href = a.hash.split('?')[0] + suffix;
    });
    const matches = catalogue.items.filter(item => {
      if (kind && item.kind !== kind) return false;
      if (source.value === 'official' && !item.official || source.value === 'community' && item.official
        || source.value === 'bundled' && !item.bundled || source.value === 'download' && (item.bundled || !item.download || !available(item))) return false;
      const text = [item.name, item.id, item.kind, item.description, item.publisher, catalogue.publishers[item.publisher]?.name,
        ...(item.websites || []), ...(item.permissions || [])].join(' ').toLowerCase();
      return terms.every(term => text.includes(term));
    });
    const results = $('#results');
    if (!matches.length) {
      results.innerHTML = empty('No matches', 'Try another search or change the filters.',
        `<a class="button" href="#/">Browse all items</a>`);
    } else if (!kind && !query.size) {
      const hot = matches.filter(item => metrics(item).trending > 0).sort(compare('trending'));
      results.innerHTML = shelf('Trending', hot, '#/?sort=trending')
        + Object.keys(kinds).map(k => shelf(kinds[k][0], matches.filter(item => item.kind === k), `#/${k}s`)).join('');
    } else {
      if (sort.value !== 'default') matches.sort(compare(sort.value));
      results.innerHTML = `<div class="result-count" role="status">${number(matches.length)} ${matches.length === 1 ? 'item' : 'items'}
        ${query.size ? `<a class="text-link" href="${base}">Clear filters</a>` : ''}
        ${!stats && ['trending', 'rating', 'installs', 'downloads'].includes(sort.value) ? 'Statistics unavailable' : ''}</div>${grid(matches)}`;
    }
  }
  search.oninput = source.onchange = sort.onchange = update;
  update();
}

function gallery(item) {
  const sources = previews(item);
  if (!sources.length) return '';
  return `<section><h2>Preview</h2><div class="gallery">
    ${sources.map((src, i) => `<button class="preview" data-preview="${i}" aria-label="Expand preview ${i + 1}">
      <img src="${esc(src)}" alt="${esc(item.name)} preview ${i + 1}" loading="lazy">${icon('expand')}</button>`).join('')}
  </div></section>`;
}
function expand(item, index) {
  const sources = previews(item);
  modal(`${item.name} · ${index + 1} / ${sources.length}`, `<div class="preview"><img src="${esc(sources[index])}" alt="${esc(item.name)} preview ${index + 1}"></div>
    ${sources.length > 1 ? `<div class="row spread"><button id="prev">${icon('back')} Previous</button><button id="next">Next ${icon('right')}</button></div>` : ''}`);
  if (sources.length > 1) {
    $('#prev').onclick = () => expand(item, (index + sources.length - 1) % sources.length);
    $('#next').onclick = () => expand(item, (index + 1) % sources.length);
  }
}
function detailMetrics(item) {
  const data = metrics(item);
  if (!stats) return 'Statistics unavailable';
  const summary = rating(item) || 'No ratings yet';
  if (item.bundled) return summary;
  return `${summary}
    <span class="metric">${icon('download', 16)}${number(data.downloads || 0)} downloads</span>
    <span class="metric">${icon('install', 16)}${number(data.installs || 0)} reported installs</span>`;
}
function notes(entry) {
  const text = (entry.changelog || 'No release notes provided.').trim()
    .replace(/^# Changelog\s*/i, '').replace(/^## v?[\d.]+\s*\n/i, '');
  return `<p class="prose">${esc(text).replace(/`([^`\n]+)`/g, '<code>$1</code>')}</p>`;
}
function versions(item) {
  const history = (item.history || []).filter(entry => entry.version !== item.version);
  return `<section><h2>Changelog</h2>
    <h3>v${esc(item.version)}</h3>${notes(item)}
    ${history.map(entry => `<details><summary>v${esc(entry.version)}${entry.updated ? ' · ' + date(entry.updated) : ''}</summary>
      ${notes(entry)}</details>`).join('')}</section>`;
}
function detail(item) {
  title(item.name);
  const issueRepo = item.official ? 'anipresence' : 'anipresence-extensions';
  const download = !item.bundled && item.download && available(item);
  main.innerHTML = `<div class="wrap page">
    <a class="text-link" href="#/${item.kind}s">${icon('back', 16)} ${kinds[item.kind][0]}</a>
    <div class="row identity">${mark(item)}<div>
      <h1>${esc(item.name)}</h1>
      <div class="row"><a class="byline" href="${publisherLink(item.publisher)}">${publisher(item.publisher)}</a>
      <span class="badge">${item.official ? 'Official' : 'Community'} ${item.kind}</span></div>
    </div></div>
    <div class="columns">
      <div class="summary">
        <p class="intro">${esc(item.description)}</p>
        <div id="detail-stats" class="row metrics">${detailMetrics(item)}</div>
      </div>
      <div class="content">
        ${gallery(item)}
        ${item.details && item.details !== item.description ? `<section><h2>About</h2><p class="prose">${esc(item.details)}</p></section>` : ''}
        <section><h2>Permissions</h2>
          ${item.permissions?.length ? `<ul class="tags">${list(item.permissions)}</ul>` : '<p>No permissions listed.</p>'}
          ${item.websites?.length ? `<h3>Supported websites</h3><ul class="tags">${list(item.websites)}</ul>` : ''}
        </section>
        ${versions(item)}
        <section id="reviews"></section>
      </div>
      <aside class="panel">
        <a class="button primary" id="install" href="anipresence://install/${key(item)}">${icon('install')}${item.bundled ? 'Manage in app' : 'Install in AniPresence'}</a>
        ${download ? `<a class="button" href="/api/download/${key(item)}">${icon('download')}Download file</a>` : ''}
        <p class="small">${item.bundled ? 'Built into AniPresence. Manage this detector in Extensions. Updates ship with the desktop app.'
          : !available(item) ? 'The signed registry is expired or unavailable. Downloads are paused. Check for a refreshed listing in the app.'
          : 'Review the package and confirm installation in AniPresence 4.2 or newer. If nothing opens, download the file and choose Extensions → Install Local.'}</p>
        <a class="text-link" href="${releases}">Get AniPresence for Windows ${icon('external', 16)}</a>
        <dl>
          <dt>Version</dt><dd>${esc(item.version)}</dd>
          ${item.updated ? `<dt>Updated</dt><dd>${date(item.updated)}</dd>` : ''}
          <dt>Compatibility</dt><dd>${esc(item.compatibility || 'Not specified')}</dd>
          <dt>Package ID</dt><dd>${esc(item.id)}</dd>
        </dl>
        ${item.sha256 ? `<details><summary>SHA-256 checksum</summary><code>${esc(item.sha256)}</code>
          <button class="quiet" data-copy="${esc(item.sha256)}">${icon('copy', 15)}Copy checksum</button></details>` : ''}
        <div class="row spread">
          <button class="quiet" data-copy="${esc(location.origin + '/' + itemLink(item))}">${icon('copy', 15)}Copy link</button>
          <a class="quiet" href="https://github.com/Stxrqzy/${issueRepo}/issues/new">${icon('flag', 15)}Report issue</a>
        </div>
      </aside>
    </div>
  </div>`;
  for (const button of document.querySelectorAll('[data-preview]')) {
    button.onclick = () => expand(item, Number(button.dataset.preview));
  }
  loadReviews(item);
}

function publishers() {
  title('Publishers');
  main.innerHTML = `<div class="wrap page"><h1>Publishers</h1>
    <p class="intro">Meet the people behind the catalogue. ${verified} marks a verified publisher.</p>
    <div class="cards">${Object.entries(catalogue.publishers).map(([login, profile]) => {
      const count = catalogue.items.filter(item => item.publisher === login).length;
      return `<article class="card"><div class="card-body row">${avatar(profile.avatar)}<div>
        <h2><a class="full-link" href="${publisherLink(login)}">${publisher(login)}</a></h2>
        <p>@${esc(login)} · ${count} ${count === 1 ? 'item' : 'items'}</p></div></div></article>`;
    }).join('')}</div></div>`;
}
function profile(login) {
  if (!/^[a-z\d-]{1,39}$/i.test(login)) return missing();
  login = login.toLowerCase();
  const info = Object.hasOwn(catalogue.publishers, login) ? catalogue.publishers[login] : null;
  const items = catalogue.items.filter(item => item.publisher === login);
  title(info?.name || login);
  main.innerHTML = `<div class="wrap page">
    <a class="text-link" href="#/publishers">${icon('back', 16)} Publishers</a>
    <div class="row identity">${avatar(info?.avatar)}<div>
      <h1>${publisher(login)}</h1>
      <a class="text-link" href="https://github.com/${segment(login)}">@${esc(login)} on GitHub ${icon('external', 16)}</a>
    </div></div>
    ${items.length ? `<section><h2>Published items (${items.length})</h2>${grid(items)}</section>` : ''}
    <section class="narrow" id="reviews"></section></div>`;
  loadProfile(login, !!info);
}
function statistics() {
  title('Statistics');
  const { registry, items } = catalogue;
  const sum = field => stats ? number(items.reduce((n, item) => n + (metrics(item)[field] || 0), 0)) : '—';
  main.innerHTML = `<div class="wrap page"><h1>Marketplace stats</h1>
    <p class="intro">Install counts include only reports shared by desktop users who opt in.</p>
    <dl class="totals">${Object.entries({Items: items.length, Downloads: sum('downloads'), 'Reported installs': sum('installs'), Ratings: sum('count')})
      .map(([name, count]) => `<div><dt>${name}</dt><dd>${count}</dd></div>`).join('')}</dl>
    ${stats ? `<section><div class="row spread"><h2>Activity by item</h2>
      <select id="rank" aria-label="Rank by">${options({trending: 'Trending', installs: 'Most installed', downloads: 'Most downloaded', rating: 'Top rated'}, 'trending')}</select></div>
      <div class="table" tabindex="0"><table><thead><tr><th>Item</th><th>Downloads</th><th>Installs</th><th>Rating</th><th>Reviews</th></tr></thead>
        <tbody></tbody></table></div><p class="small">Trending ranks items by recent activity. Built-in detectors ship with the app.</p></section>` : empty('Statistics unavailable', 'Please try again later.')}
    ${registry ? `<section><h2>Registry</h2>
      <p>Sequence ${esc(registry.sequence)} · Issued ${date(registry.issued)} · ${registry.expires * 1000 <= Date.now() ? 'Expired' : 'Expires'} ${date(registry.expires)} · Desktop ${esc(catalogue.desktop)}</p>
    </section>` : ''}</div>`;
  if (stats) {
    const rank = $('#rank');
    rank.onchange = () => {
      $('tbody').innerHTML = [...items].sort(compare(rank.value)).map(item => {
        const data = metrics(item);
        return `<tr><th><a href="${itemLink(item)}">${esc(item.name)}</a></th>
          <td>${item.bundled ? '—' : number(data.downloads || 0)}</td><td>${item.bundled ? '—' : number(data.installs || 0)}</td>
          <td>${data.count ? Number(data.rating).toFixed(1) : '—'}</td><td>${number(data.count || 0)}</td></tr>`;
      }).join('');
    };
    rank.onchange();
  }
}
function missing() {
  title('Not found');
  main.innerHTML = empty('Page not found', 'This page may have moved or been removed.', '<a class="button" href="#/">Back to marketplace</a>');
}
function route() {
  if (dialog.open) dialog.close();
  const [path, query] = location.hash.slice(1).split('?');
  const [, view = '', arg, id] = path.split('/');
  const kind = Object.keys(kinds).find(k => k + 's' === view);
  const active = ['stats', 'developers', 'publishers'].includes(view) ? view
    : ['publisher', 'profile'].includes(view) ? 'publishers' : '';
  for (const link of document.querySelectorAll('header nav a')) {
    if (link.hash === '#/' + active) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  if (view === 'developers' || view === 'privacy') {
    title(view === 'developers' ? 'Developers' : 'Privacy');
    main.innerHTML = view === 'developers' ? developers : privacy;
  } else if (!catalogue) {
    main.innerHTML = empty('Catalogue unavailable', 'Check your connection and try again.', '<button id="retry">Retry</button>');
    $('#retry').onclick = () => location.reload();
  } else if (!view || kind) browse(kind || '', new URLSearchParams(query));
  else if (view === 'item') {
    const item = catalogue.items.find(item => key(item) === `${arg}/${id}`);
    if (item) detail(item);
    else missing();
  } else if (view === 'publishers') publishers();
  else if (view === 'publisher' || view === 'profile') profile(arg || '');
  else if (view === 'stats') statistics();
  else if (view === 'moderation') moderation();
  else missing();
}

$('.skip').onclick = event => {
  event.preventDefault();
  main.focus();
};
document.addEventListener('keydown', event => {
  if (event.key === '/' && $('#search') && !dialog.open && !event.ctrlKey && !event.metaKey
    && !event.target.matches('input,textarea,select')) {
    event.preventDefault();
    $('#search').focus();
  }
});
async function refreshStats() {
  stats = (await request('/api/stats').catch(() => null))?.items;
  const item = catalogue?.items.find(item => itemLink(item) === location.hash);
  if (item && $('#detail-stats')) $('#detail-stats').innerHTML = detailMetrics(item);
}
await Promise.all([
  request('/catalogue.json').then(data => { catalogue = data; }).catch(() => {}),
  refreshStats(),
  account(),
]);
document.addEventListener('reviews-changed', refreshStats);
document.addEventListener('account-changed', route);
window.addEventListener('hashchange', () => {
  route();
  window.scrollTo(0, 0);
  main.focus({ preventScroll: true });
});
route();
