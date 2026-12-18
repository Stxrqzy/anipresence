import { $, avatar, date, dialog, empty, esc, icon, key, modal, notice, number, options, request, segment } from './ui.js';

let user;
const writable = () => user && !user.banned;
const profileLink = login => `#/profile/${segment(login)}`;
const sortNames = { newest: 'Newest', helpful: 'Most helpful', highest: 'Highest rated', lowest: 'Lowest rated' };

// Keep the form and its input on screen when a write fails.
function promptForm(title, content, submit, onSubmit) {
  modal(title, `<form>${content}<button type="submit" class="primary">${esc(submit)}</button></form>`);
  const form = $('form', dialog);
  form.onsubmit = async event => {
    event.preventDefault();
    const button = $('button[type=submit]', form);
    if (button.disabled) return;
    button.disabled = true;
    $('[role=alert]', dialog).textContent = '';
    try {
      await onSubmit(Object.fromEntries(new FormData(form)), form);
    } catch (error) {
      if (form.isConnected && dialog.open) $('[role=alert]', dialog).textContent = error.message;
    } finally {
      button.disabled = false;
    }
  };
}
function signIn() {
  promptForm('Sign in with GitHub', `<p>Verify your username with a temporary GitHub gist. Your handle, avatar and reviews will be public.</p>
    <label>GitHub username<input name="login" autocomplete="username" maxlength="39" pattern="[a-zA-Z0-9\\-]+" required autofocus></label>`,
  'Get verification code', async ({ login }, form) => {
    const proof = await request('/api/auth/challenge', 'POST', { login });
    if (!form.isConnected || !dialog.open) return;
    const copy = value => `<button type="button" class="proof" data-copy="${esc(value)}"><code>${esc(value)}</code>${icon('copy', 16)}</button>`;
    promptForm('Verify your GitHub account', `<p>As <strong>@${esc(login)}</strong>, create a secret or public gist. Use this filename and put just the code in the file.</p>
      <div>Filename${copy(proof.filename)}</div>
      <div>Code${copy(proof.code)}</div>
      <a class="text-link" href="https://gist.github.com/" target="_blank" rel="noopener noreferrer">Create gist in a new tab ${icon('external')}</a>
      <p class="small">Keep this tab open. Code expires at ${esc(new Date(proof.expiresAt * 1000).toLocaleTimeString())}. You can delete the gist after signing in.</p>
      <label>Gist URL or ID<input name="gist" required maxlength="256" autocomplete="off"></label>`,
    'Verify and sign in', async ({ gist }) => {
      const result = await request('/api/auth/verify', 'POST', { gist: gist.trim() });
      updateAccount(result.user);
      notice('Signed in. You can now delete your verification gist.');
    });
  });
}
function updateAccount(next) {
  dialog.close();
  user = next;
  renderAccount();
  document.dispatchEvent(new Event('account-changed'));
}
function renderAccount() {
  $('#account').innerHTML = `<a class="button get" href="https://github.com/Stxrqzy/anipresence/releases/latest">${icon('download', 16)}Get the app</a>
    ${user ? `<button id="account-menu" aria-label="Account menu">${avatar(user.avatar)}<span>${esc(user.login)}</span>${icon('down', 14)}</button>`
    : `<button id="signin">${icon('user', 16)}Sign in</button>`}`;
  if (!user) {
    $('#signin').onclick = signIn;
    return;
  }
  $('#account-menu').onclick = () => {
    promptForm(`@${user.login}`, `<a class="button" data-close href="${profileLink(user.login)}">${icon('user')}My profile</a>
      ${user.moderator ? `<a class="button" data-close href="#/moderation">${icon('security')}Moderation</a>` : ''}`,
    'Sign out', async () => {
      await request('/api/auth/logout', 'POST');
      updateAccount(null);
    });
  };
}
export async function account() {
  user = (await request('/api/me').catch(() => null))?.user;
  renderAccount();
}

const stars = [1, 2, 3, 4, 5];
function reviewEditor(item, mine, done) {
  promptForm(mine ? 'Edit your review' : 'Write a review', `<p>${esc(item.name)} · Posting publicly as @${esc(user.login)}</p>
    <fieldset><legend>Rating</legend><div class="star-input">
      ${stars.map(n => `<label><input type="radio" name="rating" value="${n}" aria-label="${n} out of 5" ${mine?.rating === n ? 'checked' : ''} required>${icon('star', 30)}</label>`).join('')}
    </div></fieldset>
    <label>Review (optional)<textarea rows="5" name="body" maxlength="1500" placeholder="What worked well? What could be better?">${esc(mine?.body)}</textarea></label>
    <p class="small">Keep feedback specific and respectful. Leave out personal information.${mine ? ' Changes reset helpful votes.' : ''}</p>`,
  mine ? 'Save changes' : 'Post review', async ({ rating, body }) => {
    await request(`/api/reviews/${key(item)}`, 'PUT', { rating: Number(rating), body });
    done('Review saved.');
  });
}
function reviewCard(review, showItem, report) {
  const { id, author, rating, updatedAt, createdAt, viewerHelpful, helpful, reported } = review;
  const own = user?.id === author.id;
  return `<article class="review" data-review="${Number(id)}">
    <div class="row spread">
      <a class="byline" href="${profileLink(author.login)}">${avatar(author.avatar)}@${esc(author.login)}</a>
      <span class="small">${updatedAt > createdAt ? 'Edited ' : ''}${date(updatedAt || createdAt)}</span>
    </div>
    <div class="row">
      <span class="rating" role="img" aria-label="${Number(rating)} out of 5 stars">
        ${stars.map(i => `<span class="${i <= rating ? 'filled' : ''}">${icon('star', 16)}</span>`).join('')}
      </span>
      ${showItem ? `<a class="text-link" href="#/item/${segment(review.kind)}/${segment(review.itemId)}">${esc(review.itemId)}</a>` : ''}
      ${review.hidden ? '<span class="badge">Hidden</span>' : ''}
    </div>
    ${review.body ? `<p class="prose">${esc(review.body)}</p>` : ''}
    <div class="row">
      <button class="quiet" data-act="helpful" aria-pressed="${!!viewerHelpful}" ${own || user?.banned || review.hidden || author.banned ? 'disabled' : ''}>${icon('thumb', 15)}Helpful (${number(helpful)})</button>
      ${own && writable() ? `${showItem ? '' : '<button class="quiet" data-act="edit">Edit</button>'}<button class="quiet" data-act="delete">Delete</button>` : ''}
      ${!own && !user?.banned && !report && !review.hidden ? `<button class="quiet" data-act="report" ${reported ? 'disabled' : ''}>${icon('flag', 15)}${reported ? 'Reported' : 'Report'}</button>` : ''}
      ${user?.moderator ? `<span class="small">#${Number(id)}</span>
        ${report ? '<button class="quiet" data-act="dismiss">Dismiss reports</button>' : ''}
        ${review.hidden ? '<button class="quiet" data-act="restore">Restore</button>' : '<button class="quiet" data-act="hide">Hide</button>'}
        ${!own ? `<button class="quiet" data-act="${author.banned ? 'unban' : 'ban'}">${author.banned ? 'Unban' : 'Ban'} @${esc(author.login)}</button>` : ''}` : ''}
    </div>
  </article>`;
}
const actions = { hide: 'Hide review', restore: 'Restore review', dismiss: 'Dismiss reports', ban: 'Ban user', unban: 'Unban user' };
function moderate(action, review, done) {
  const target = ['ban', 'unban'].includes(action) ? { userId: review.author.id } : { reviewId: review.id };
  const who = target.userId ? `@${review.author.login} (GitHub ID ${target.userId})` : `review #${target.reviewId}`;
  promptForm(actions[action], `<p>Confirm this action for ${esc(who)}.</p>
    ${action === 'ban' ? '<p>This hides all their reviews and blocks further community activity.</p>' : ''}`,
  actions[action], async () => {
    await request('/api/moderation', 'POST', { action, ...target });
    done('Moderation action saved.');
  });
}
function reviewAction(button, review, item, done) {
  if (!user) return signIn();
  const action = button.dataset.act;
  const url = `/api/reviews/${Number(review.id)}`;
  if (action === 'edit') return reviewEditor(item, review, done);
  if (action === 'delete') {
    promptForm('Delete review?', '<p>Your rating and review will be removed.</p>', 'Delete review', async () => {
      await request(url, 'DELETE');
      done('Review deleted.');
    });
  } else if (action === 'report') {
    promptForm('Report review', '<label>What should the moderator know?<textarea rows="4" name="reason" required maxlength="500"></textarea></label>',
      'Send report', async ({ reason }) => {
        await request(url + '/report', 'POST', { reason });
        done('Report sent.');
      });
  } else if (action === 'helpful') {
    const helpful = !review.viewerHelpful;
    button.disabled = true;
    request(url + '/helpful', 'POST', { helpful }).then(() => {
      review.viewerHelpful = helpful;
      review.helpful += helpful ? 1 : -1;
      button.setAttribute('aria-pressed', String(helpful));
      button.innerHTML = `${icon('thumb', 15)}Helpful (${number(review.helpful)})`;
    }).catch(error => notice(error.message)).finally(() => { button.disabled = false; });
  } else if (user.moderator && Object.hasOwn(actions, action)) moderate(action, review, done);
}

// All three lists share pagination and actions. Bind updates to this view's
// element, so a slow response never overwrites the next route.
const queues = { reports: 'Open reports', hidden: 'Hidden reviews', banned: 'Banned accounts' };
function feed({ item, login, publisher, queue }) {
  const root = $('#reviews');
  root.innerHTML = '<p role="status">Loading community activity…</p>';
  let sort = 'newest';
  const endpoint = () => queue ? `/api/moderation?view=${queue}&` : item ? `/api/reviews/${key(item)}?sort=${sort}&` : `/api/profiles/${segment(login)}?`;
  const done = message => {
    dialog.close();
    notice(message);
    document.dispatchEvent(new Event('reviews-changed'));
    if (root.isConnected) load(0);
  };
  async function load(offset) {
    const url = endpoint();
    const more = $('.more', root);
    if (more) more.disabled = true;
    let data;
    try {
      data = await request(`${url}offset=${offset}`);
    } catch (error) {
      if (!root.isConnected || url !== endpoint()) return;
      if (more) {
        notice(error.message);
        more.disabled = false;
      } else if (publisher) root.innerHTML = '<p>No community profile available.</p>';
      else {
        root.innerHTML = empty('Community activity unavailable', error.message, '<button>Retry</button>');
        $('button', root).onclick = () => load(0);
      }
      return;
    }
    if (!root.isConnected || url !== endpoint()) return;
    more?.remove();
    if (!offset) {
      if (item) {
        root.innerHTML = `<div class="row spread"><h2>Reviews (${number(data.total)})</h2>
          <select aria-label="Sort reviews">${options(sortNames, sort)}</select></div>
          ${user?.banned ? '<p>Community posting is disabled for this account.</p>' : data.mine?.hidden ? ''
            : `<button class="write">${user ? data.mine ? 'Edit your review' : 'Write a review' : 'Sign in to review'}</button>`}
          ${data.mine?.hidden ? '<p>Your review is hidden by moderation.</p>' : ''}`;
        $('select', root).onchange = event => {
          sort = event.target.value;
          load(0);
        };
        const write = $('.write', root);
        if (write) write.onclick = () => user ? reviewEditor(item, data.mine, done) : signIn();
      } else if (queue) root.innerHTML = `<h2>${queues[queue]}</h2>`;
      else {
        if (!publisher) $('.identity .avatar').outerHTML = avatar(data.user.avatar);
        root.innerHTML = `<h2>Reviews (${number(data.total)})</h2><p>${number(data.helpful)} helpful votes received</p>`;
      }
    }
    const entries = queue ? data[queue] : data.reviews;
    const reports = queue === 'reports';
    if (!offset && !entries.length) root.insertAdjacentHTML('beforeend', `<p>${queue ? 'Nothing in this queue.' : 'No reviews yet.'}</p>`);
    for (const entry of entries) {
      if (queue === 'banned') {
        root.insertAdjacentHTML('beforeend', `<div class="row spread review">
          <a class="byline" href="${profileLink(entry.login)}">${avatar(entry.avatar)}@${esc(entry.login)}</a><button>Unban</button></div>`);
        $('button', root.lastElementChild).onclick = () => moderate('unban', { author: entry }, done);
        continue;
      }
      const review = reports ? entry.review : entry;
      if (reports) root.insertAdjacentHTML('beforeend', `<div class="panel">
        <strong>Report #${Number(entry.id)} · ${date(entry.createdAt)} · @${esc(entry.reporter.login)}</strong>
        <p class="prose">${esc(entry.reason)}</p></div>`);
      root.insertAdjacentHTML('beforeend', reviewCard(review, !item, reports));
      root.lastElementChild.onclick = event => {
        const button = event.target.closest('[data-act]');
        if (button) reviewAction(button, review, item, done);
      };
    }
    if (data.next != null) {
      root.insertAdjacentHTML('beforeend', '<button class="more">Load more</button>');
      root.lastElementChild.onclick = () => load(Number(data.next));
    }
  }
  load(0);
}
export const loadReviews = item => feed({ item });
export const loadProfile = (login, publisher) => feed({ login, publisher });
export function moderation() {
  if (!user?.moderator) {
    $('#main').innerHTML = empty('Moderator access required', 'Sign in with an authorized account.');
    return;
  }
  $('#main').innerHTML = `<div class="wrap page narrow"><h1>Moderation</h1>
    <select id="queue" aria-label="Moderation queue">${options(queues)}</select>
    <section id="reviews"></section></div>`;
  $('#queue').onchange = event => {
    $('#reviews').replaceWith($('#reviews').cloneNode(false));
    feed({ queue: event.target.value });
  };
  feed({ queue: 'reports' });
}
