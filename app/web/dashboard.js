'use strict';

const $ = (id) => document.getElementById(id);

const VERDICTS = {
    superlike: { label: 'Super-liked', empty: 'No super-likes yet', hint: 'Swipe up, or tap the diamond, on a ring you would choose above all others.' },
    like: { label: 'Liked', empty: 'No likes yet', hint: 'Swipe right, or tap the heart, on rings you like.' },
    pass: { label: 'Passed', empty: 'Nothing passed yet', hint: 'Rings you swipe left on show up here.' },
};

const state = {
    results: [],
    tab: new URLSearchParams(location.search).get('tab') || 'superlike',
    search: '',
    sort: 'recent',
};

function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (c) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
}

function formatMoney(amount, currency) {
    if (amount == null) return '';
    try {
        return new Intl.NumberFormat(undefined, { style: 'currency', currency, maximumFractionDigits: 0 }).format(amount);
    } catch (e) {
        return `${Math.round(amount)} ${currency}`;
    }
}

function priceHtml(ring) {
    const cur = ring.display_currency || ring.currency;
    const rate = ring.price ? ring.display_price / ring.price : 1;
    const from = ring.price_max && ring.price_max > ring.price * 1.01;
    const was = ring.compare_at_price ? formatMoney(ring.compare_at_price * rate, cur) : '';
    return `${from ? '<span class="from">from </span>' : ''}${escapeHtml(formatMoney(ring.display_price, cur))}${was ? ` <s>${escapeHtml(was)}</s>` : ''}`;
}

/* ---------- data ---------- */

async function loadResults() {
    const res = await fetch('/api/results');
    state.results = await res.json();
    render();
}

/* ---------- rendering ---------- */

function tally(rings, key) {
    const counts = new Map();
    rings.forEach((r) => {
        const v = r[key];
        if (!v || v === 'Other' || v === 'None' || v === 'Classic') return;
        counts.set(v, (counts.get(v) || 0) + 1);
    });
    return [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 4);
}

function renderTaste() {
    const loved = state.results.filter((r) => r.action !== 'pass');
    const section = $('taste');
    if (loved.length < 3) { section.hidden = true; return; }
    section.hidden = false;

    $('tasteNote').textContent = `Based on ${loved.length} liked and super-liked rings.`;

    const list = (title, key) => {
        const rows = tally(loved, key);
        if (!rows.length) return '';
        const max = rows[0][1];
        return `<div><h3>${title}</h3><ol>${rows.map(([name, n]) => `
            <li><div class="taste-row"><span>${escapeHtml(name)}</span><span>${n}</span></div>
            <div class="bar"><i style="width:${Math.round((n / max) * 100)}%"></i></div></li>`).join('')}</ol></div>`;
    };

    $('tasteGrid').innerHTML = list('Metal', 'metal') + list('Stone', 'stone') + list('Style', 'style') + list('Brand', 'brand');
}

function render() {
    // Tabs and counts
    Object.keys(VERDICTS).forEach((a) => {
        $(`count-${a}`).textContent = state.results.filter((r) => r.action === a).length;
    });
    document.querySelectorAll('.tab').forEach((t) => {
        t.setAttribute('aria-selected', String(t.dataset.action === state.tab));
    });

    renderTaste();

    const q = state.search.toLowerCase();
    let rings = state.results.filter((r) => r.action === state.tab);
    if (q) {
        rings = rings.filter((r) => [r.title, r.brand, r.metal, r.stone, r.style]
            .join(' ').toLowerCase().includes(q));
    }
    const sorters = {
        recent: () => 0,
        'price-asc': (a, b) => (a.display_price ?? 0) - (b.display_price ?? 0),
        'price-desc': (a, b) => (b.display_price ?? 0) - (a.display_price ?? 0),
        brand: (a, b) => a.brand.localeCompare(b.brand) || a.title.localeCompare(b.title),
    };
    rings = [...rings].sort(sorters[state.sort]);

    const verdict = VERDICTS[state.tab];
    $('resultCount').textContent = `${rings.length} ${rings.length === 1 ? 'ring' : 'rings'}`;
    $('grid').innerHTML = rings.map(ringHtml).join('');

    const empty = rings.length === 0;
    $('empty').hidden = !empty;
    if (empty) {
        $('emptyTitle').textContent = q ? 'No rings match your search' : verdict.empty;
        $('emptyText').textContent = q ? 'Try another word, or clear the search box.' : verdict.hint;
    }
}

function ringHtml(r) {
    const chips = [r.metal !== 'Other' ? r.metal : null, r.stone !== 'None' ? r.stone : null, r.style !== 'Classic' ? r.style : null]
        .filter(Boolean).map((c) => `<span class="chip">${escapeHtml(c)}</span>`).join('');
    const img = r.images[0] || '';
    const fallback = r.remote_images[0] || '';
    const options = Object.entries(VERDICTS).map(([a, v]) =>
        `<option value="${a}" ${a === r.action ? 'selected' : ''}>${v.label}</option>`).join('');
    return `
        <article class="ring">
            <a class="ring-arch" href="${escapeHtml(r.url)}" target="_blank" rel="noopener" aria-label="${escapeHtml(r.title)} in the shop">
                <div><img src="${escapeHtml(img)}" alt="" loading="lazy" data-fallback="${escapeHtml(fallback)}"></div>
            </a>
            <div class="ring-body">
                <p class="ring-brand">${escapeHtml(r.brand)}</p>
                <h2 class="ring-title"><a href="${escapeHtml(r.url)}" target="_blank" rel="noopener">${escapeHtml(r.title)}</a></h2>
                <p class="ring-price">${priceHtml(r)}</p>
                <div class="ring-chips">${chips}</div>
                <div class="ring-foot">
                    <label for="v-${r.id}">Move to</label>
                    <select class="card-verdict" id="v-${r.id}" data-ring="${r.id}">${options}</select>
                </div>
            </div>
        </article>`;
}

/* ---------- events ---------- */

function syncUrl() {
    const params = new URLSearchParams();
    if (state.tab !== 'superlike') params.set('tab', state.tab);
    const qs = params.toString();
    history.replaceState(null, '', qs ? `?${qs}` : location.pathname);
}

document.addEventListener('DOMContentLoaded', async () => {
    document.querySelectorAll('.tab').forEach((t) => t.addEventListener('click', () => {
        state.tab = t.dataset.action;
        syncUrl();
        render();
    }));
    $('searchInput').addEventListener('input', (e) => { state.search = e.target.value.trim(); render(); });
    $('sortSelect').addEventListener('change', (e) => { state.sort = e.target.value; render(); });

    $('grid').addEventListener('change', async (e) => {
        const sel = e.target.closest('.card-verdict');
        if (!sel) return;
        await fetch('/api/change', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ring_id: Number(sel.dataset.ring), action: sel.value }),
        });
        loadResults();
    });

    // If a downloaded photo is missing, load it from the shop instead.
    $('grid').addEventListener('error', (e) => {
        const img = e.target;
        if (img.tagName === 'IMG' && img.dataset.fallback && img.src !== img.dataset.fallback) {
            img.src = img.dataset.fallback;
        }
    }, true);

    await loadResults();

    // Keep up with people swiping on their phones.
    setInterval(() => {
        if (document.visibilityState === 'visible' && !document.activeElement?.matches('select, input')) {
            loadResults();
        }
    }, 20000);
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') loadResults();
    });
});
