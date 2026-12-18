// Suggestions under the Search tab's text field, from `/search/suggest`, in
// the name and phrase modes: the categories and the objects whose name starts
// with what is typed. A category picked sets the category picker; an object
// picked searches for its name and selects that very object.
//
// Asked 200 ms after the last keystroke, and only the latest answer is shown.
// The view goes along as `bbox`: the server puts what lies in it first.

import * as api from './api.js';
import { lang, t } from './i18n.js';
import * as mapview from './mapview.js';

const DEBOUNCE_MS = 200;
// The server answers nothing below three letters; no request for them.
const MIN_CHARS = 3;

export function attach(input, list, { enabled, onCategory, onObject }) {
  let timer = null;
  let seq = 0;
  let items = [];
  let active = -1;

  function close() {
    clearTimeout(timer);
    seq++;
    items = [];
    active = -1;
    list.replaceChildren();
    list.classList.add('hidden');
    input.setAttribute('aria-expanded', 'false');
  }

  function highlight(index) {
    active = index;
    list.querySelectorAll('.suggest-item').forEach((row, i) => {
      row.classList.toggle('active', i === index);
      row.setAttribute('aria-selected', String(i === index));
    });
  }

  function pick(index) {
    const item = items[index];
    close();
    if (item.kind === 'category') {
      onCategory(item.category);
    } else {
      onObject(item.feature);
    }
  }

  function row(item, index) {
    const element = document.createElement('div');
    element.className = 'suggest-item';
    element.setAttribute('role', 'option');
    if (item.icon) {
      const icon = document.createElement('img');
      icon.src = item.icon;
      icon.alt = '';
      element.appendChild(icon);
    }
    const label = document.createElement('span');
    label.className = 'suggest-name';
    label.textContent = item.name;
    element.appendChild(label);
    const detail = document.createElement('span');
    detail.className = 'suggest-detail';
    detail.textContent = item.detail;
    element.appendChild(detail);
    // mousedown, not click: a click comes after the input's blur has closed the list.
    element.addEventListener('mousedown', (event) => {
      event.preventDefault();
      pick(index);
    });
    element.addEventListener('mousemove', () => highlight(index));
    return element;
  }

  function show(body) {
    items = [
      ...body.categories.map((category) => ({
        kind: 'category', category, icon: category.icon, name: category.name,
        detail: t('suggest_category'),
      })),
      ...body.results.features.map((feature) => {
        const p = feature.properties;
        const place = (p.places || []).at(-1);
        return {
          kind: 'object', feature, icon: p.icon, name: p.name,
          detail: [p.category_name, place && place.name].filter(Boolean).join(' • '),
        };
      }),
    ];
    if (!items.length) {
      close();
      return;
    }
    list.replaceChildren(...items.map(row));
    list.classList.remove('hidden');
    input.setAttribute('aria-expanded', 'true');
    active = -1;
  }

  async function ask() {
    const text = input.value.trim();
    if (!enabled() || text.length < MIN_CHARS) {
      close();
      return;
    }
    const body = { text, lang };
    const map = mapview.getMap();
    if (map) {
      const b = map.getBounds();
      body.bbox = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
    }
    const mine = ++seq;
    try {
      const answer = await api.request('/search/suggest', { method: 'POST', body });
      if (mine === seq && document.activeElement === input) {
        show(answer);
      }
    } catch {
      // A failed suggestion is no error to show: the search itself still works.
      if (mine === seq) close();
    }
  }

  input.setAttribute('role', 'combobox');
  input.setAttribute('aria-autocomplete', 'list');
  input.setAttribute('aria-controls', list.id);
  input.setAttribute('aria-expanded', 'false');
  input.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(ask, DEBOUNCE_MS);
  });
  input.addEventListener('blur', close);
  // Registered before the search's own Enter handler, so a picked
  // suggestion stops the plain search of the half-typed text.
  input.addEventListener('keydown', (event) => {
    if (list.classList.contains('hidden')) {
      return;
    }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      // Up from the first row goes back to the text: -1 is "none".
      highlight(event.key === 'ArrowDown'
        ? Math.min(active + 1, items.length - 1) : Math.max(active - 1, -1));
    } else if (event.key === 'Enter' && active >= 0) {
      event.preventDefault();
      event.stopImmediatePropagation();
      pick(active);
    } else if (event.key === 'Escape' || event.key === 'Enter') {
      close();
    }
  });
  return { close };
}
