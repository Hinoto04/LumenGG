/* 3버튼 텐키와 자율 레이아웃 조작부. 모양과 자리는 공용 모델(CalculatorPadModel), 저장은 battle-calculator.js가 맡는다. */
(function () {
    const root = document.querySelector('.lc[data-battle-session]');
    const pads = window.CalculatorPadModel;
    const display = window.calculatorDisplay;
    if (!root || !pads || !display) return;
    const {el, button} = display.ui;
    const words = {
        ko: {damage: '대미지', heal: '회복', shield: '보호막', shieldReset: '보호막 초기화', close: '닫기'},
        en: {damage: 'Damage', heal: 'Heal', shield: 'Shield', shieldReset: 'Reset shield', close: 'Close'},
        ja: {damage: 'ダメージ', heal: '回復', shield: 'シールド', shieldReset: 'シールドリセット', close: '閉じる'},
    }[display.language] || {};
    const w = (key) => words[key] || key;

    /* 병합된 버튼 하나. 누르는 영역은 clip-path로 실제 모양과 같게 자른다. 편집기 미리보기도 함께 쓴다. */
    function shape(entry, onClick) {
        const node = onClick ? button('', '', onClick) : el('span');
        node.className = `lc-pad-button is-${entry.tone}`;
        const box = (rect, cls, inset) => {
            const part = el('i', cls);
            const [x, y, width, height] = [rect.x + inset, rect.y + inset, rect.w - inset * 2, rect.h - inset * 2];
            part.style.cssText = `left:${x}px;top:${y}px;width:${width}px;height:${height}px;`;
            if (rect.corners) part.style.borderRadius = rect.corners.map((round) => (round ? 12 - inset : 0) + 'px').join(' ');
            return part;
        };
        const seam = (rect) => ({...rect, y: rect.y - 2, h: rect.h + 4});
        node.append(...entry.pieces.map((piece) => box(piece, 'is-edge', 0)), ...entry.seams.map((rect) => box(rect, 'is-edge', 0)));
        node.append(...entry.pieces.map((piece) => box(piece, 'is-face', 1)), ...entry.seams.map((rect) => box(seam(rect), 'is-face', 1)));
        const label = el('b', '', entry.label);
        label.style.cssText = `left:${entry.box.x}px;top:${entry.box.y}px;width:${entry.box.w}px;height:${entry.box.h}px;font-size:${entry.fontSize}px;`;
        node.append(label);
        const outline = [...entry.pieces, ...entry.seams].map((r) => `M${r.x} ${r.y}h${r.w}v${r.h}h${-r.w}z`).join('');
        node.style.clipPath = `path("${outline}")`;
        return node;
    }
    function draw(holder, slots, options, onInput) {
        const [width, height] = [holder.clientWidth, holder.clientHeight];
        const entries = pads.padButtons(slots, {width, height, gap: width < 260 ? 4 : 6, ...options});
        holder.replaceChildren(...entries.map((entry) => {
            const node = shape(entry, onInput && (() => onInput(entry.item)));
            if (onInput) node.setAttribute('aria-label', describe(entry.item));
            return node;
        }));
    }
    function describe(item) {
        if (item.kind === 'shield_reset') return w('shieldReset');
        return `${item.kind.startsWith('shield') ? w('shield') : 'HP'} ${pads.padLabel(item)}`;
    }
    window.calculatorPad = {draw};

    function send(target, item) {
        const input = pads.padInput(item);
        if (input) window.dispatchEvent(new CustomEvent('lumen-calculator-input', {detail: {target, ...input}}));
    }

    const boards = ['p1', 'p2'].map((target) => {
        const panel = root.querySelector(`[data-player-panel="${target}"]`);
        const holder = root.querySelector(`[data-pad="${target}"]`);
        if (!panel || !holder) return null;
        const mirrored = target === 'p2';
        let keypad = null;
        let drawn = '';

        const locked = () => {
            const state = display.state();
            return !state || !state.can_control || !!state.is_expired || !state.players?.[target]?.character;
        };
        function close(focus) {
            if (!keypad) return;
            keypad.node.remove();
            const kind = keypad.kind;
            keypad = null;
            if (focus) holder.querySelector(`[data-opener="${kind}"]`)?.focus();
        }
        function choose(item) { close(); send(target, item); }
        function open(kind) {
            close();
            const node = el('div', `lc-keypad is-${kind}`);
            node.setAttribute('role', 'dialog');
            node.setAttribute('aria-label', w(kind));
            const head = el('div', 'lc-keypad-head');
            const hp = el('strong');
            const exit = button('lc-keypad-close', w('close'), () => close(true));
            exit.textContent = '✕';
            head.append(el('span', '', w(kind)), hp, exit);
            const grid = el('div', 'lc-keypad-grid');
            for (const key of pads.keypadKeys(kind)) {
                const cell = button('lc-key', describe(key.item), () => choose(key.item));
                cell.textContent = key.label;
                cell.dataset.key = key.id;
                cell.style.gridArea = `${key.row + 1} / ${key.column + 1} / auto / span ${key.span}`;
                grid.append(cell);
            }
            node.append(head, grid);
            node.addEventListener('keydown', (event) => {
                if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close(true); return; }
                const cell = /^[0-9]$/.test(event.key) && grid.querySelector(`[data-key="${event.key === '0' ? 'reset' : event.key}"]`);
                if (cell) { event.preventDefault(); cell.click(); }
            });
            panel.append(node);
            keypad = {node, kind, hp};
            refresh();
            return grid;
        }
        function refresh() {
            if (!keypad) return;
            if (locked()) { close(); return; }
            keypad.hp.textContent = display.state().players[target].hp;
        }
        /* 누르면 텐키를 열고, 누른 채 끌면 텐키 위로 옮겨 놓은 숫자를 바로 쓴다. */
        function opener(kind) {
            let start = null;
            let dragged = false;
            const node = button(`lc-opener is-${kind}`, w(kind), (event) => {
                if (dragged) { dragged = false; return; }
                const grid = open(kind);
                if (event.detail === 0) grid.querySelector('button').focus();
            });
            node.textContent = pads.KEYPAD_SYMBOLS[kind];
            node.dataset.opener = kind;
            node.dataset.padTarget = target;
            const keyAt = (event) => {
                const found = document.elementFromPoint(event.clientX, event.clientY)?.closest('[data-key]');
                return found && keypad?.node.contains(found) ? found : null;
            };
            node.addEventListener('pointerdown', (event) => {
                if (event.button !== 0 || node.disabled) return;
                dragged = false;
                start = {x: event.clientX, y: event.clientY, id: event.pointerId};
                node.setPointerCapture(event.pointerId);
            });
            node.addEventListener('pointermove', (event) => {
                if (!start || event.pointerId !== start.id) return;
                if (!dragged) {
                    if (Math.hypot(event.clientX - start.x, event.clientY - start.y) < pads.DRAG_DISTANCE) return;
                    dragged = true;
                    open(kind);
                }
                const over = keyAt(event);
                keypad?.node.querySelectorAll('[data-key]').forEach((cell) => cell.classList.toggle('is-over', cell === over));
            });
            node.addEventListener('pointerup', (event) => {
                if (!start || event.pointerId !== start.id) return;
                start = null;
                if (!dragged) return;
                const over = keyAt(event);
                if (over) { window.calculatorFeedback?.play('tap'); over.click(); } else close();
                // 끌기가 끝난 뒤 따라오는 click은 여는 동작으로 보지 않는다.
                setTimeout(() => { dragged = false; }, 0);
            });
            node.addEventListener('pointercancel', () => { start = null; if (dragged) close(); dragged = false; });
            node.addEventListener('contextmenu', (event) => event.preventDefault());
            return node;
        }
        function render() {
            const mode = panel.dataset.buttons;
            if (mode !== '3') close();
            refresh();
            if (mode !== '3' && mode !== 'custom') { if (drawn) { drawn = ''; holder.replaceChildren(); } return; }
            const layout = display.layoutOf(target);
            const next = JSON.stringify([mode, mode === 'custom' && [layout, display.get().shortNumbers, holder.clientWidth, holder.clientHeight]]);
            if (next !== drawn) {
                drawn = next;
                holder.classList.toggle('is-keypad', mode === '3');
                if (mode === '3') holder.replaceChildren(...pads.keypadOpeners(mirrored).map(opener));
                else {
                    draw(holder, layout.slots, {mirrored: mirrored && layout.mirror, short: display.get().shortNumbers}, (item) => send(target, item));
                    holder.querySelectorAll('button').forEach((node) => { node.dataset.padTarget = target; });
                }
            }
            holder.querySelectorAll('button').forEach((node) => { node.disabled = locked(); });
        }
        if ('ResizeObserver' in window) new ResizeObserver(render).observe(holder);
        return render;
    }).filter(Boolean);
    const renderAll = () => boards.forEach((render) => render());
    window.addEventListener('lumen-calculator-state', renderAll);
    window.addEventListener('resize', renderAll);
    display.onChange(renderAll);
})();
