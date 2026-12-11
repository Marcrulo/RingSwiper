'use strict';

/* ---------- helpers ---------- */

const $ = (id) => document.getElementById(id);

function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (c) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
}

function deviceId() {
    let id = localStorage.getItem('ringswiper.device');
    if (!id) {
        id = Math.random().toString(36).slice(2) + Date.now().toString(36);
        localStorage.setItem('ringswiper.device', id);
    }
    return id;
}

function formatMoney(amount, currency) {
    if (amount == null) return '';
    try {
        return new Intl.NumberFormat(undefined, {
            style: 'currency', currency, maximumFractionDigits: 0,
        }).format(amount);
    } catch (e) {
        return `${Math.round(amount)} ${currency}`;
    }
}

/** Price in display currency; "from" when variants differ; original price when on sale. */
function priceParts(ring) {
    const rate = ring.price ? ring.display_price / ring.price : 1;
    const cur = ring.display_currency || ring.currency;
    return {
        now: formatMoney(ring.display_price, cur),
        from: ring.price_max && ring.price_max > ring.price * 1.01,
        was: ring.compare_at_price ? formatMoney(ring.compare_at_price * rate, cur) : '',
    };
}

function priceHtml(ring) {
    const p = priceParts(ring);
    return `${p.from ? '<span class="from">from </span>' : ''}${escapeHtml(p.now)}${p.was ? ` <s>${escapeHtml(p.was)}</s>` : ''}`;
}

async function api(path, body) {
    const opts = body ? {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
    } : {};
    const res = await fetch(path, opts);
    if (!res.ok) throw new Error(`${path} answered ${res.status}`);
    return res.json();
}

/* ---------- the swiper ---------- */

const SWIPE_DISTANCE = 100;   // px a card must travel to count as a swipe
const STACK_SIZE = 3;         // cards rendered at once
const REFILL_AT = 6;          // fetch more when the queue gets this short

class RingSwiper {
    constructor() {
        this.deck = $('deck');
        this.queue = [];          // rings waiting to be shown; queue[0] is on top
        this.loading = false;
        this.exhausted = false;
        this.progress = { total: 0, swiped: 0 };
        this.undoCount = 0;
        this.drag = null;
        this.person = 'me';   // single user

        this.bindControls();
        this.start();
    }

    async start() {
        try {
            this.progress = await api(`/api/progress?person=${encodeURIComponent(this.person)}`);
        } catch (e) { /* progress is optional */ }
        await this.refill();
        this.render();
    }

    /* --- data --- */

    async refill() {
        if (this.loading || this.exhausted) return;
        this.loading = true;
        try {
            const exclude = this.queue.map((r) => r.id).join(',');
            const rings = await api(`/api/rings?person=${encodeURIComponent(this.person)}&n=12&exclude=${exclude}`);
            if (rings.length === 0) this.exhausted = true;
            this.queue.push(...rings);
            rings.forEach((r) => { if (r.images[0]) new Image().src = r.images[0]; });
        } catch (e) {
            console.error(e);
        } finally {
            this.loading = false;
        }
    }

    /* --- rendering --- */

    render() {
        const wanted = this.queue.slice(0, STACK_SIZE);
        const wantedIds = new Set(wanted.map((r) => String(r.id)));
        this.deck.querySelectorAll('.card:not(.leaving)').forEach((el) => {
            if (!wantedIds.has(el.dataset.id)) el.remove();
        });

        wanted.forEach((ring, depth) => {
            let el = this.deck.querySelector(`.card[data-id="${ring.id}"]:not(.leaving)`);
            if (!el) {
                el = this.buildCard(ring);
                this.deck.prepend(el);   // new cards go to the back of the stack
            }
            el.style.zIndex = String(100 - depth);
            el.classList.toggle('behind', depth > 0);
            el.style.transition = 'transform 0.35s var(--ease-out)';
            el.style.transform = depth === 0 ? '' : `translateY(${depth * 10}px) scale(${1 - depth * 0.04})`;
        });

        const empty = this.queue.length === 0;
        $('empty').hidden = !empty || this.loading;
        if (empty) {
            const none = this.progress.total === 0;
            $('emptyTitle').textContent = none ? 'No rings yet' : "You've seen every ring";
            $('emptyText').textContent = none
                ? 'Run 1_download_rings.py on the computer running Ring Swiper, then reload this page.'
                : 'Your favourites are waiting on the dashboard. Download new rings any time to keep going.';
        }
        this.setButtonsEnabled(!empty);
        this.updateProgress();
    }

    buildCard(ring) {
        const el = document.createElement('article');
        el.className = 'card';
        el.dataset.id = ring.id;
        el.setAttribute('aria-label', `${ring.title} by ${ring.brand}`);
        const photo = ring.images[0] || '';
        const chips = [ring.metal !== 'Other' ? ring.metal : null, ring.stone !== 'None' ? ring.stone : null]
            .filter(Boolean).map((c) => `<span class="chip">${escapeHtml(c)}</span>`).join('');

        el.innerHTML = `
            <div class="arch">
                <div class="photo">
                    <img src="${escapeHtml(photo)}" alt="" draggable="false" class="shown">
                </div>
                <div class="stamp like">Like</div>
                <div class="stamp pass">Pass</div>
                <div class="stamp super">Super-like</div>
            </div>
            <div class="info">
                <p class="brand">${escapeHtml(ring.brand)}</p>
                <h2 class="title">${escapeHtml(ring.title)}</h2>
                <div class="meta"><span class="price">${priceHtml(ring)}</span>${chips}</div>
            </div>`;

        el.querySelector('img').addEventListener('error', (e) => {
            // Local copy missing or broken: use the shop's own image instead.
            const fallback = ring.remote_images?.[0];
            if (fallback && e.target.src !== fallback) e.target.src = fallback;
        }, { once: true });
        el.addEventListener('pointerdown', (e) => this.onPointerDown(e, el, ring));
        return el;
    }

    updateProgress() {
        const { total, swiped } = this.progress;
        $('progress').textContent = total
            ? `${swiped.toLocaleString()} of ${total.toLocaleString()} rings seen`
            : '';
    }

    setButtonsEnabled(on) {
        ['passBtn', 'superBtn', 'likeBtn'].forEach((id) => { $(id).disabled = !on; });
    }

    /* --- dragging --- */

    onPointerDown(e, el, ring) {
        if (el !== this.topCard() || e.button > 0) return;
        el.setPointerCapture(e.pointerId);
        this.drag = {
            el, ring, id: e.pointerId,
            x0: e.clientX, y0: e.clientY, dx: 0, dy: 0, t0: performance.now(),
            stamps: {
                like: el.querySelector('.stamp.like'),
                pass: el.querySelector('.stamp.pass'),
                super: el.querySelector('.stamp.super'),
            },
        };
        el.classList.add('dragging');
        el.onpointermove = (ev) => this.onPointerMove(ev);
        el.onpointerup = (ev) => this.onPointerUp(ev);
        el.onpointercancel = (ev) => this.onPointerUp(ev, true);
    }

    onPointerMove(e) {
        const d = this.drag;
        if (!d || e.pointerId !== d.id) return;
        d.dx = e.clientX - d.x0;
        d.dy = e.clientY - d.y0;
        if (d.raf) return;
        d.raf = requestAnimationFrame(() => {
            d.raf = null;
            d.el.style.transform = `translate(${d.dx}px, ${d.dy}px) rotate(${d.dx * 0.06}deg)`;
            const up = -d.dy > Math.abs(d.dx);
            d.stamps.like.style.opacity = !up && d.dx > 0 ? Math.min(d.dx / SWIPE_DISTANCE, 1) : 0;
            d.stamps.pass.style.opacity = !up && d.dx < 0 ? Math.min(-d.dx / SWIPE_DISTANCE, 1) : 0;
            d.stamps.super.style.opacity = up ? Math.min(-d.dy / SWIPE_DISTANCE, 1) : 0;
        });
    }

    onPointerUp(e, cancelled = false) {
        const d = this.drag;
        if (!d || e.pointerId !== d.id) return;
        this.drag = null;
        if (d.raf) cancelAnimationFrame(d.raf);
        d.el.classList.remove('dragging');
        d.el.onpointermove = d.el.onpointerup = d.el.onpointercancel = null;

        const moved = Math.hypot(d.dx, d.dy);
        if (!cancelled && moved < 8 && performance.now() - d.t0 < 400) {
            this.onTap(e, d.el, d.ring);
            d.el.style.transform = '';
            return;
        }

        let action = null;
        if (-d.dy > SWIPE_DISTANCE && -d.dy > Math.abs(d.dx)) action = 'superlike';
        else if (d.dx > SWIPE_DISTANCE) action = 'like';
        else if (d.dx < -SWIPE_DISTANCE) action = 'pass';

        if (action && !cancelled) {
            this.commit(action, d.dx, d.dy);
        } else {
            d.el.style.transition = 'transform 0.35s var(--ease-out)';
            d.el.style.transform = '';
            Object.values(d.stamps).forEach((s) => { s.style.opacity = 0; });
        }
    }

    onTap(e, el, ring) {
        this.openDetail(ring);
    }

    topCard() {
        return this.queue[0] ? this.deck.querySelector(`.card[data-id="${this.queue[0].id}"]:not(.leaving)`) : null;
    }

    /* --- swiping --- */

    swipe(action) {
        if (this.drag || !this.queue.length) return;
        const dx = action === 'like' ? 1 : action === 'pass' ? -1 : 0;
        const dy = action === 'superlike' ? -1 : 0;
        const el = this.topCard();
        if (el) {
            const stamp = el.querySelector(`.stamp.${action === 'superlike' ? 'super' : action}`);
            if (stamp) stamp.style.opacity = 1;
        }
        this.commit(action, dx, dy);
    }

    commit(action, dx, dy) {
        const ring = this.queue.shift();
        const el = this.deck.querySelector(`.card[data-id="${ring.id}"]:not(.leaving)`);
        if (el) {
            el.classList.add('leaving');
            el.style.pointerEvents = 'none';
            const w = window.innerWidth;
            const h = window.innerHeight;
            let tx = 0, ty = 0, rot = 0;
            if (action === 'superlike') { ty = -h * 1.2; tx = dx * 0.5; }
            else { tx = Math.sign(dx) * w * 1.2; ty = dy * 0.6 + (dy === 0 ? 40 : 0); rot = Math.sign(dx) * 24; }
            el.style.transition = 'transform 0.42s cubic-bezier(0.4, 0.1, 0.6, 1), opacity 0.42s';
            el.style.transform = `translate(${tx}px, ${ty}px) rotate(${rot}deg)`;
            el.style.opacity = '0.2';
            setTimeout(() => el.remove(), 450);
        }

        this.progress.swiped += 1;
        this.undoCount += 1;
        api('/api/swipe', { ring_id: ring.id, person: this.person, device_id: deviceId(), action })
            .catch((e) => console.error('Could not save swipe', e));

        this.render();
        if (this.queue.length < REFILL_AT) this.refill().then(() => this.render());
    }

    async undo() {
        if (this.undoCount === 0) return;
        this.undoCount -= 1;
        try {
            const res = await api('/api/undo', { person: this.person });
            if (!res.ring) return;
            this.queue = this.queue.filter((r) => r.id !== res.ring.id);
            this.queue.unshift(res.ring);
            this.progress.swiped = Math.max(0, this.progress.swiped - 1);
            this.exhausted = false;
            this.render();
            const el = this.topCard();
            if (el) {
                el.classList.add('entering');
                el.addEventListener('animationend', () => el.classList.remove('entering'), { once: true });
            }
        } catch (e) {
            console.error(e);
        }
    }

    /* --- details sheet --- */

    openDetail(ring) {
        $('detailBrand').textContent = ring.brand;
        $('detailTitle').textContent = ring.title;
        $('detailPrice').innerHTML = priceHtml(ring);
        const facts = [
            ['Metal', ring.metal !== 'Other' ? ring.metal : ''],
            ['Stone', ring.stone !== 'None' ? ring.stone : 'No stone'],
            ['Style', ring.style],
            ['Sizes', (ring.sizes || []).slice(0, 14).join(', ') + ((ring.sizes || []).length > 14 ? '…' : '')],
            ['Shop price', ring.currency !== ring.display_currency ? formatMoney(ring.price, ring.currency) : ''],
        ].filter(([, v]) => v);
        $('detailFacts').innerHTML = facts.map(([k, v]) => `<dt>${escapeHtml(k)}</dt><dd>${escapeHtml(v)}</dd>`).join('');
        $('detailDesc').textContent = ring.description || '';
        $('detailLink').href = ring.url;
        $('detailOverlay').hidden = false;
    }

    /* --- controls --- */

    bindControls() {
        const press = (btn, fn) => {
            btn.addEventListener('click', () => {
                btn.classList.add('pressed');
                setTimeout(() => btn.classList.remove('pressed'), 140);
                fn();
            });
        };
        press($('passBtn'), () => this.swipe('pass'));
        press($('superBtn'), () => this.swipe('superlike'));
        press($('likeBtn'), () => this.swipe('like'));
        $('fullscreenBtn').addEventListener('click', toggleFullscreen);
        const showFullscreenState = () => {
            const on = Boolean(document.fullscreenElement || document.webkitFullscreenElement);
            document.body.classList.toggle('is-fullscreen', on);
            $('fullscreenBtn').setAttribute('aria-label', on ? 'Exit full screen' : 'Full screen');
            $('fullscreenBtn').title = on ? 'Exit full screen' : 'Full screen';
        };
        document.addEventListener('fullscreenchange', showFullscreenState);
        document.addEventListener('webkitfullscreenchange', showFullscreenState);
        $('closeDetailBtn').addEventListener('click', () => { $('detailOverlay').hidden = true; });

        document.querySelectorAll('.overlay').forEach((ov) => {
            ov.addEventListener('click', (e) => {
                if (e.target === ov) ov.hidden = true;
            });
        });

        document.addEventListener('keydown', (e) => {
            const openOverlay = [...document.querySelectorAll('.overlay')].find((o) => !o.hidden);
            if (openOverlay) {
                if (e.key === 'Escape') openOverlay.hidden = true;
                return;
            }
            if (e.key === 'ArrowLeft') this.swipe('pass');
            else if (e.key === 'ArrowRight') this.swipe('like');
            else if (e.key === 'ArrowUp') { e.preventDefault(); this.swipe('superlike'); }
            else if (e.key === 'Backspace' || (e.key === 'z' && (e.ctrlKey || e.metaKey))) { e.preventDefault(); this.undo(); }
            else if ((e.key === 'Enter' || e.key === ' ') && this.queue[0]) {
                e.preventDefault();
                this.openDetail(this.queue[0]);
            }
        });
    }
}

function toggleFullscreen() {
    const doc = document;
    const el = doc.documentElement;
    if (doc.fullscreenElement || doc.webkitFullscreenElement) {
        (doc.exitFullscreen || doc.webkitExitFullscreen).call(doc);
    } else if (el.requestFullscreen) {
        el.requestFullscreen().catch(() => {});
    } else if (el.webkitRequestFullscreen) {
        el.webkitRequestFullscreen();
    } else {
        alert('To use Ring Swiper full screen on iPhone, tap Share and then "Add to Home Screen".');
    }
}

document.addEventListener('DOMContentLoaded', () => { window.ringSwiper = new RingSwiper(); });
