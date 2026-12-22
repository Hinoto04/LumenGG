/* 체력 변화 연출(직전 체력 → 지금 체력)과 효과음. 규칙은 공용 모델(CalculatorFeedbackModel)에 있다. */
(function () {
    const root = document.querySelector('.lc[data-battle-session]');
    const model = window.CalculatorFeedbackModel;
    const display = window.calculatorDisplay;
    if (!root || !model || !display) return;
    const base = document.currentScript.dataset.sounds;
    const still = window.matchMedia('(prefers-reduced-motion: reduce)');

    /* ---------- 소리 ---------- */
    const NAMES = ['tap', 'hit1', 'hit2', 'hit3', 'heal', 'shield', 'down'];
    const VOLUME = {tap: .35, hit1: .5, hit2: .65, hit3: .85, heal: .55, shield: .5, down: .8};
    let context = null;
    let output = null;
    const buffers = {};
    // 브라우저는 첫 조작 뒤에만 소리를 허용한다.
    function wake() {
        const Audio = window.AudioContext || window.webkitAudioContext;
        if (!Audio || !display.get().sound) return;
        if (!context) {
            context = new Audio();
            output = context.createGain();
            output.connect(context.destination);
            NAMES.forEach((name) => {
                buffers[name] = fetch(`${base}${name}.wav`)
                    .then((response) => (response.ok ? response.arrayBuffer() : Promise.reject(new Error(name))))
                    .then((data) => new Promise((resolve, reject) => context.decodeAudioData(data, resolve, reject)))
                    .catch(() => null);
            });
        }
        if (context.state === 'suspended') context.resume().catch(() => {});
    }
    function play(name) {
        if (!display.get().sound || !context || document.hidden) return;
        const asked = performance.now();
        buffers[name]?.then((buffer) => {
            // 처음 불러오느라 늦은 소리는 버린다.
            if (!buffer || performance.now() - asked > 400) return;
            const source = context.createBufferSource();
            const gain = context.createGain();
            source.buffer = buffer;
            gain.gain.value = VOLUME[name];
            source.connect(gain).connect(output);
            source.start();
        });
    }
    document.addEventListener('pointerdown', wake, true);
    document.addEventListener('keydown', wake, true);
    root.addEventListener('click', (event) => {
        const pressed = event.target.closest('button, [role="button"]');
        if (pressed && event.isTrusted && !pressed.disabled && pressed.getAttribute('aria-disabled') !== 'true') play('tap');
    }, true);

    /* ---------- 체력 연출 ---------- */
    const views = {};
    for (const target of ['p1', 'p2']) {
        const panel = root.querySelector(`[data-player-panel="${target}"]`);
        if (!panel) continue;
        const badge = document.createElement('div');
        badge.className = 'lc-hit';
        badge.setAttribute('aria-hidden', 'true');
        badge.append(document.createElement('span'), document.createElement('strong'));
        panel.append(badge);
        views[target] = {panel, badge, number: root.querySelector(`[data-player-hp="${target}"]`), change: null, shown: null, frame: 0, timers: [], sudden: null};
    }
    function roll(view, change) {
        cancelAnimationFrame(view.frame);
        const from = view.shown ?? change.from;
        const write = (value) => {
            view.shown = value === change.to ? null : value;
            const text = view.number?.firstChild;
            if (text) text.nodeValue = String(value);
        };
        if (still.matches) { write(change.to); return; }
        write(from);
        const tick = (now) => {
            const progress = (performance.now() - change.at) / model.HP_DRAIN_MS;
            write(model.rolledHp(from, change.to, progress));
            if (progress < 1) view.frame = requestAnimationFrame(tick);
        };
        view.frame = requestAnimationFrame(tick);
    }
    function clear(view) {
        cancelAnimationFrame(view.frame);
        view.timers.splice(0).forEach(clearTimeout);
        view.change = null;
        view.shown = null;
        view.panel.style.setProperty('--lc-bar-ghost', '0');
        view.panel.classList.remove('is-draining', 'is-healing');
        view.badge.classList.remove('is-on');
    }
    function update(target, {hp, before, initial, shield, shieldBefore, sudden}) {
        const view = views[target];
        if (!view) return;
        const suddenChanged = view.sudden !== null && view.sudden !== sudden;
        view.sudden = sudden;
        if (before === undefined) return;
        const change = hp === before ? null : model.hpChange(view.change, before, hp, initial, performance.now());
        // 서든 데스는 체력을 새로 정하는 것이라 대미지처럼 보여 주지 않는다.
        if (suddenChanged) { clear(view); return; }
        if (!change) {
            if (view.shown !== null && view.number?.firstChild) view.number.firstChild.nodeValue = String(view.shown);
            if (shieldBefore !== undefined && shield !== shieldBefore) play('shield');
            return;
        }
        view.change = change;
        view.timers.splice(0).forEach(clearTimeout);
        play(change.sound);
        roll(view, change);
        const {panel, badge} = view;
        const total = Math.max(initial, Math.max(0, hp) + shield, 1);
        panel.classList.remove('is-draining');
        panel.classList.toggle('is-healing', change.amount > 0);
        panel.style.setProperty('--lc-bar-ghost', model.ghostRatio(change, total).toFixed(4));
        badge.className = `lc-hit ${change.amount > 0 ? 'is-heal' : 'is-damage'} is-tier${change.tier}`;
        badge.firstChild.textContent = `${change.from} → ${change.to}`;
        badge.lastChild.textContent = (change.amount > 0 ? '+' : '−') + Math.abs(change.amount);
        badge.style.setProperty('--lc-hit-scale', model.badgeScale(change.ratio));
        void badge.offsetWidth; // 연달아 맞아도 처음부터 다시 움직이게 한다.
        badge.classList.add('is-on');
        if (change.amount < 0 && change.tier && !still.matches && panel.animate) {
            const push = change.tier === 2 ? 9 : 5;
            panel.animate([0, -push, push, -push * .6, push * .4, 0].map((x) => ({transform: `translateX(${x}px)`})), {duration: 180 + change.tier * 90, easing: 'ease-out'});
        }
        view.timers.push(setTimeout(() => { panel.classList.add('is-draining'); panel.style.setProperty('--lc-bar-ghost', '0'); }, model.HP_HOLD_MS));
        view.timers.push(setTimeout(() => { badge.classList.remove('is-on'); panel.classList.remove('is-healing'); }, model.HP_BADGE_MS));
    }
    window.calculatorFeedback = {play: (name) => { wake(); play(name); }, update};
})();
