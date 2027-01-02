/* 3버튼 텐키와 자율 레이아웃 조작부. 모양과 자리는 공용 모델(CalculatorPadModel), 저장은 battle-calculator.js가 맡는다. */
(function () {
    const root = document.querySelector('.lc[data-battle-session]');
    const pads = window.CalculatorPadModel;
    const display = window.calculatorDisplay;
    if (!root || !pads || !display) return;
    const {el, button} = display.ui;
    const words = {
        ko: {damage: '대미지', heal: '회복', shield: '보호막', shieldReset: '보호막 초기화', fp_up: 'FP +', fp_down: 'FP −', fpReset: 'FP 초기화', hp: '체력 입력', apply: '적용', back: '하나 지우기', close: '닫기'},
        en: {damage: 'Damage', heal: 'Heal', shield: 'Shield', shieldReset: 'Reset shield', fp_up: 'FP +', fp_down: 'FP −', fpReset: 'Reset FP', hp: 'Set HP', apply: 'Apply', back: 'Delete one digit', close: 'Close'},
        ja: {damage: 'ダメージ', heal: '回復', shield: 'シールド', shieldReset: 'シールドリセット', fp_up: 'FP +', fp_down: 'FP −', fpReset: 'FPリセット', hp: 'HP入力', apply: '適用', back: '1文字削除', close: '閉じる'},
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
        if (item.kind === 'fp_reset') return w('fpReset');
        return `${item.kind.startsWith('shield') ? w('shield') : item.kind.startsWith('fp') ? 'FP' : 'HP'} ${pads.padLabel(item)}`;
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
            if (focus) (kind === 'hp' ? hpBox : panel.querySelector(`[data-opener="${kind}"]`))?.focus();
        }
        function choose(item) { close(); send(target, item); }
        /* 텐키 틀: 제목 줄과 숫자판. 체력 입력은 제목 줄에 적용 버튼이 더 있다. */
        function frame(kind, keys, name, onKey, extra = []) {
            close();
            const node = el('div', `lc-keypad is-${kind}`);
            node.setAttribute('role', 'dialog');
            node.setAttribute('aria-label', w(kind));
            const head = el('div', 'lc-keypad-head');
            const value = el('strong');
            const exit = button('lc-keypad-close', w('close'), () => close(true));
            exit.textContent = '✕';
            head.append(el('span', '', w(kind)), value, ...extra, exit);
            const grid = el('div', 'lc-keypad-grid');
            grid.style.gridTemplateRows = `repeat(${pads.keyRows(keys)}, minmax(0, 1fr))`;
            for (const key of keys) {
                const cell = button('lc-key', name(key), () => onKey(key));
                cell.textContent = key.label;
                cell.dataset.key = key.id;
                cell.style.gridArea = `${key.row + 1} / ${key.column + 1} / auto / span ${key.span}`;
                grid.append(cell);
            }
            node.append(head, grid);
            panel.append(node);
            keypad = {node, kind, value};
            return {node, grid};
        }
        function open(kind) {
            const {node, grid} = frame(kind, pads.keypadKeys(kind), (key) => describe(key.item), (key) => choose(key.item));
            node.addEventListener('keydown', (event) => {
                if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close(true); return; }
                const cell = /^[0-9]$/.test(event.key) && grid.querySelector(`[data-key="${event.key === '0' ? 'reset' : event.key}"]`);
                if (cell) { event.preventDefault(); cell.click(); }
            });
            refresh();
            return grid;
        }
        /* 체력 숫자를 누르면 여는 텐키. 입력한 값이 그대로 체력이 된다. */
        function openHp() {
            if (locked()) return;
            let text = '';
            const apply = button('lc-keypad-apply', w('apply'), () => {
                if (!text) return;
                const amount = Number(text);
                close(true);
                window.dispatchEvent(new CustomEvent('lumen-calculator-input', {detail: {target, kind: 'hp_set', amount}}));
            });
            apply.textContent = w('apply');
            const type = (key) => { text = pads.typeHp(text, key, display.state().players[target].initial_hp); refresh(); };
            const {node, grid} = frame('hp', pads.HP_KEYS, (key) => (key.id === 'back' ? w('back') : key.label), (key) => type(key.id), [apply]);
            keypad.sync = (player) => {
                keypad.value.textContent = text || player.hp;
                keypad.value.classList.toggle('is-empty', !text);
                keypad.value.append(el('small', '', ` / ${player.initial_hp}`));
                apply.disabled = !text;
            };
            node.addEventListener('keydown', (event) => {
                const key = /^[0-9]$/.test(event.key) ? event.key : event.key === 'Backspace' ? 'back' : '';
                if (key) { event.preventDefault(); type(key); }
                else if (event.key === 'Enter' && text) { event.preventDefault(); apply.click(); }
                else if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close(true); }
            });
            refresh();
            grid.querySelector('button').focus({preventScroll: true});
        }
        const hpBox = panel.querySelector('[data-hp-box]');
        hpBox?.addEventListener('click', openHp);
        hpBox?.addEventListener('keydown', (event) => {
            if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); openHp(); }
        });
        function syncHpBox() {
            if (!hpBox) return;
            const off = locked();
            hpBox.classList.toggle('is-editable', !off);
            if (off) { ['role', 'tabindex', 'aria-label'].forEach((name) => hpBox.removeAttribute(name)); return; }
            hpBox.setAttribute('role', 'button');
            hpBox.tabIndex = 0;
            const player = display.state().players[target];
            const shield = window.CalculatorShieldModel?.shieldAmount(player) || 0;
            hpBox.setAttribute('aria-label', `HP ${player.hp}${shield ? ` · ${w('shield')} ${shield}` : ''} · ${w('hp')}`);
        }
        function refresh() {
            if (!keypad) return;
            if (locked()) { close(); return; }
            const player = display.state().players[target];
            if (keypad.sync) keypad.sync(player);
            else keypad.value.textContent = keypad.kind.startsWith('fp') ? player.fp : player.hp;
        }
        /* 누르면 텐키를 열고, 누른 채 끌면 텐키 위로 옮겨 놓은 숫자를 바로 쓴다. */
        function opener(kind) {
            const node = button(`lc-opener is-${kind}`, w(kind), (event) => {
                const grid = open(kind);
                if (event.detail === 0) grid.querySelector('button').focus();
            });
            node.textContent = pads.KEYPAD_SYMBOLS[kind];
            node.dataset.padTarget = target;
            return draggable(node, kind);
        }
        function draggable(node, kind) {
            let start = null;
            let dragged = false;
            node.dataset.opener = kind;
            // 끌기가 끝난 뒤 따라오는 click은 누르기로 보지 않는다(원래 click 동작보다 먼저 막는다).
            window.addEventListener('click', (event) => {
                if (!dragged || !node.contains(event.target)) return;
                dragged = false;
                event.preventDefault();
                event.stopImmediatePropagation();
            }, true);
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
                setTimeout(() => { dragged = false; }, 0);
            });
            node.addEventListener('pointercancel', () => { start = null; if (dragged) close(); dragged = false; });
            node.addEventListener('contextmenu', (event) => event.preventDefault());
            return node;
        }
        // FP의 +·−는 누르면 1씩 바뀌고, 끌면 텐키가 열린다(모든 버튼 방식 공통).
        panel.querySelectorAll('[data-fp-step]').forEach((node) => draggable(node, Number(node.dataset.fpStep) > 0 ? 'fp_up' : 'fp_down'));
        function render() {
            const mode = panel.dataset.buttons;
            // 대미지·회복·보호막 텐키만 3버튼 전용이다. 체력과 FP 텐키는 어느 방식에서나 쓴다.
            if (mode !== '3' && keypad && keypad.kind in pads.KEYPAD_SYMBOLS) close();
            refresh();
            syncHpBox();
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
