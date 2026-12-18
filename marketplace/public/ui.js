export const $ = (selector, parent = document) => parent.querySelector(selector);
export const esc = value => String(value ?? '').replace(/[&<>"']/g, c =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
export const segment = value => encodeURIComponent(value);
export const key = item => `${segment(item.kind)}/${segment(item.id)}`;
export const number = n => Number(n).toLocaleString('en');
export function date(value) {
  const d = new Date(typeof value === 'number' ? value * 1000 : value);
  if (!value || !Number.isFinite(+d)) return 'Not specified';
  return d.toLocaleDateString('en', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
}

const paths = {
  search: 'M17 17l5 5M19 10.5a8.5 8.5 0 1 1-17 0 8.5 8.5 0 1 1 17 0Z',
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  extension: 'M3 4h5a3 3 0 1 1 6 0h5v5a3 3 0 1 1 0 6v6h-6a3 3 0 1 0-6 0H3v-6a3 3 0 1 0 0-6z',
  theme: 'M12 2a10 10 0 1 0 0 20c4 0-1-6 4-6s6-2.6 6-5C22 6 17 2 12 2ZM6 12h.6m1.2-4.2h.6M12 6h.6m3.9 2h.6',
  preset: 'M4 6h5m4 0h7M4 12h10m4 0h2M4 18h2m4 0h10M9 4h4v4H9zM14 10h4v4h-4zM6 16h4v4H6z',
  layout: 'M3 4h18v16H3zM3 9h18M9 9v11',
  right: 'M4 12h16m-6-6 6 6-6 6',
  back: 'M20 12H4m6-6-6 6 6 6',
  external: 'M6 18 18 6M7 6h11v11',
  down: 'm6 9 6 6 6-6',
  close: 'M6 6l12 12M18 6 6 18',
  sort: 'M3 5h12M3 10h8M3 15h5m9-5v10m-4-4 4 4 4-4',
  check: 'm4 12 5 5L20 6',
  verified: 'm12 2 2.5 1.6 3-.1 1.3 2.6 2.5 1.7-.2 3 1.1 2.7-1.9 2.2-.7 3-2.9.7L14 21l-2 1-2-1-2.7-1.6-2.9-.7-.7-3-1.9-2.2 1.1-2.7-.2-3 2.5-1.7 1.3-2.6 3 .1zM8 12l3 3 5-6',
  download: 'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',
  install: 'M3 4h18v13H3zM12 17v4m-4 0h8M8 10l3 3 5-5',
  trending: 'M2 18l8-8 4 4 8-9m-7 0h7v7',
  star: 'm12 2 3 6.5 7 .9-5 5 .9 7-5.9-3.2-6 3.2 1-7-5-5 7-.9Z',
  copy: 'M8 8h13v13H8zM4 16H3V3h13v1',
  expand: 'M3 9V3h6m6 0h6v6m0 6v6h-6M9 21H3v-6',
  thumb: 'M7 10v11H3V10zM7 10l5-8c2 0 3 1 3 3l-1 4h6q2 0 2 2l-2 8q0 2-2 2H7',
  flag: 'M4 22V4q4-3 8 0t8 0v10q-4 3-8 0t-8 0',
  user: 'M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4 21a8 7 0 1 1 16 0',
  security: 'm12 2 9 4v5q0 6-9 11-9-5-9-11V6ZM8 12l3 3 5-6',
  code: 'm7 7-5 5 5 5m10-10 5 5-5 5M14 3l-4 18',
};
export function icon(name, size = 18) {
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`;
}
export const verified = `<span class="verified" title="Verified publisher" role="img" aria-label="Verified publisher">${icon('verified', 16)}</span>`;

export function avatar(url) {
  return `<span class="avatar">${icon('user')}${/^https:\/\/avatars\.githubusercontent\.com\//.test(url)
    ? `<img loading="lazy" referrerpolicy="no-referrer" alt="" src="${esc(url)}">` : ''}</span>`;
}

export const dialog = $('dialog');
export function modal(title, content) {
  dialog.innerHTML = `<div class="row spread"><h2 id="dialog-title">${esc(title)}</h2>
    <button class="quiet" type="button" aria-label="Close dialog" data-close>${icon('close')}</button></div>
    ${content}<div role="alert"></div><div role="status"></div>`;
  if (!dialog.open) dialog.showModal();
  else $('input, textarea, button[type=submit]', dialog)?.focus();
}
let clearNotice;
export function notice(message) {
  if (dialog.open) {
    $('[role=status]', dialog).textContent = message;
    return;
  }
  $('#toast').textContent = message;
  clearTimeout(clearNotice);
  clearNotice = setTimeout(() => { $('#toast').textContent = ''; }, 4000);
}
document.addEventListener('click', async event => {
  if (event.target.closest('[data-close]')) dialog.close();
  const copy = event.target.closest('[data-copy]');
  if (copy) {
    try {
      await navigator.clipboard.writeText(copy.dataset.copy);
      notice('Copied to clipboard.');
    } catch {
      window.prompt('Copy this value:', copy.dataset.copy);
    }
  }
});
document.addEventListener('error', event => {
  const img = event.target;
  if (img instanceof HTMLImageElement) {
    if (img.closest('.preview')) img.alt = 'Preview unavailable';
    else img.remove();
  }
}, true);

export async function request(path, method = 'GET', data = {}) {
  const options = { method, signal: AbortSignal.timeout(15000), credentials: 'same-origin' };
  if (method !== 'GET') {
    options.headers = { 'Content-Type': 'application/json', 'X-Marketplace': '1' };
    options.body = JSON.stringify(data);
  }
  const response = await fetch(path, options);
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) {
    throw new Error(result?.error || 'Service unavailable. Please try again.');
  }
  return result;
}

export function options(values, current) {
  return Object.entries(values).map(([key, label]) =>
    `<option value="${key}" ${current === key ? 'selected' : ''}>${esc(label)}</option>`).join('');
}
export function empty(title, detail = '', action = '') {
  return `<div class="empty"><h2>${esc(title)}</h2>${detail ? `<p>${esc(detail)}</p>` : ''}${action}</div>`;
}
