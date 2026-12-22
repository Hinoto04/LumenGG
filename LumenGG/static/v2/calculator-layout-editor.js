/* 자율 레이아웃 편집기: 버튼을 2행 4열 칸에 끌어 넣고, 칸을 꾹 눌러 종류와 수치를 바꾼다. 이 기기에 캐릭터별로 저장한다. */
(function () {
    const root = document.querySelector('.lc[data-battle-session]');
    const pads = window.CalculatorPadModel;
    const display = window.calculatorDisplay;
    const drawing = window.calculatorPad;
    if (!root || !pads || !display || !drawing) return;
    const {el, button} = display.ui;
    const words = {
        ko: {title: '자율 레이아웃', character: '캐릭터', palette: '버튼', value: '넣을 수치', grid: '배치', preview: '미리보기', damage: '체력 −', heal: '체력 +', shield_down: '보호막 −', shield_up: '보호막 +', shield_reset: '보호막 리셋', shrink: '열 줄이기', empty: '빈칸', row: '행', column: '열', help: '버튼을 칸으로 끌어 넣으세요. 칸을 꾹 누르면 종류와 수치를 바꿀 수 있습니다. 같은 버튼을 붙여 놓으면 하나로 합쳐집니다.', four: '4버튼 불러오기', eight: '8버튼 불러오기', clear: '비우기', flip: '좌우 뒤집기', mirror: '2P 자리에서는 좌우를 뒤집어 보여주기', remove: '저장된 레이아웃 삭제', cancel: '닫기', save: '저장', slot: '버튼 바꾸기', erase: '비우기', done: '확인', discard: '저장하지 않은 변경이 있습니다. 그대로 닫을까요?', confirmRemove: '이 캐릭터의 레이아웃을 삭제할까요?', needButton: '버튼을 하나 이상 넣어주세요.', failed: '이 기기에 저장하지 못했습니다.'},
        en: {title: 'Custom layout', character: 'Character', palette: 'Buttons', value: 'Value', grid: 'Layout', preview: 'Preview', damage: 'HP −', heal: 'HP +', shield_down: 'Shield −', shield_up: 'Shield +', shield_reset: 'Shield reset', shrink: 'Fewer columns', empty: 'Empty', row: 'Row', column: 'Column', help: 'Drag a button into a cell. Press and hold a cell to change its type and value. Equal buttons placed side by side merge.', four: 'Load 4 keys', eight: 'Load 8 keys', clear: 'Clear', flip: 'Flip', mirror: 'Mirror it on the 2P side', remove: 'Delete saved layout', cancel: 'Close', save: 'Save', slot: 'Change button', erase: 'Clear', done: 'Done', discard: 'You have unsaved changes. Close anyway?', confirmRemove: 'Delete the layout for this character?', needButton: 'Place at least one button.', failed: 'Could not save on this device.'},
        ja: {title: '自由配置', character: 'キャラクター', palette: 'ボタン', value: '数値', grid: '配置', preview: 'プレビュー', damage: 'HP −', heal: 'HP +', shield_down: 'シールド −', shield_up: 'シールド +', shield_reset: 'シールドリセット', shrink: '列を減らす', empty: '空き', row: '行', column: '列', help: 'ボタンをマスへドラッグしてください。マスを長押しすると種類と数値を変更できます。同じボタンを隣に置くと1つにまとまります。', four: '4ボタンを読込', eight: '8ボタンを読込', clear: '空にする', flip: '左右反転', mirror: '2P側では左右を反転して表示', remove: '保存した配置を削除', cancel: '閉じる', save: '保存', slot: 'ボタンを変更', erase: '空にする', done: '決定', discard: '保存していない変更があります。閉じますか？', confirmRemove: 'このキャラクターの配置を削除しますか？', needButton: 'ボタンを1つ以上置いてください。', failed: 'この端末に保存できませんでした。'},
    }[display.language] || {};
    const w = (key) => words[key] || key;
    const CHIPS = [100, 200, 300, 500, 1000];

    let slots = pads.emptySlots();
    let mirror = true;
    let saved = '';
    let characterId = '';
    let side = 'p1';
    let picked = null; // 눌러서 고른 버튼 종류(끌지 않고 칸을 눌러 넣을 때)
    let value = 100;
    let editing = -1;

    const dialog = el('dialog', 'lc-dialog lc-editor');
    dialog.setAttribute('aria-label', w('title'));
    const select = el('select');
    select.setAttribute('aria-label', w('character'));
    const grid = el('div', 'lc-ed-grid');
    const preview = el('div', 'lc-ed-preview lc-pad');
    const palette = el('div', 'lc-ed-palette');
    const config = el('div', 'lc-ed-config');
    config.hidden = true;
    const message = el('p', 'lc-dialog-note lc-ed-message');
    message.setAttribute('role', 'status');
    const ghost = el('div', 'lc-ed-tile lc-ed-ghost');
    ghost.hidden = true;

    const snapshot = () => JSON.stringify([slots, mirror]);
    const dirty = () => snapshot() !== saved;
    const text = (cls, label, onClick) => { const node = button(cls, label, onClick); node.textContent = label; return node; };

    function paint(node, item) {
        node.className = `lc-ed-tile is-${item ? (item.kind === 'shrink' ? 'shrink' : pads.padTone(item.kind)) : 'empty'}`;
        const label = item ? pads.padLabel(item) || w('shrink') : '';
        node.replaceChildren(el('b', '', label));
    }
    /* 수치 입력: − 값 + 와 자주 쓰는 값 */
    function valueField(get, set) {
        const box = el('div', 'lc-ed-value');
        const input = el('input');
        Object.assign(input, {type: 'number', min: '1', max: String(pads.PAD_MAX_VALUE), inputMode: 'numeric'});
        input.setAttribute('aria-label', w('value'));
        const change = (next) => { set(pads.padValue(next, get())); box.sync(); };
        input.addEventListener('change', () => change(input.value));
        const step = (delta) => { const node = button('lc-step', `${w('value')} ${delta}`, () => change(Math.max(1, get() + delta <= 0 ? get() : get() + delta))); node.textContent = delta < 0 ? '−' : '+'; return node; };
        const chips = el('div', 'lc-ed-chips');
        const nodes = CHIPS.map((amount) => { const chip = text('lc-chip', String(amount), () => change(amount)); chip.dataset.amount = amount; return chip; });
        chips.append(...nodes);
        const line = el('div', 'lc-ed-stepper');
        line.append(step(-100), input, step(100));
        box.append(line, chips);
        box.sync = () => { input.value = String(get()); nodes.forEach((chip) => chip.classList.toggle('is-primary', Number(chip.dataset.amount) === get())); };
        box.sync();
        return box;
    }
    const cells = Array.from({length: pads.PAD_SLOTS}, (_, index) => {
        const cell = el('button');
        cell.type = 'button';
        cell.dataset.slot = index;
        grid.append(cell);
        return cell;
    });
    const sources = pads.PAD_KINDS.map((kind) => {
        const node = el('button');
        node.type = 'button';
        node.dataset.kind = kind;
        palette.append(node);
        return node;
    });
    function render() {
        cells.forEach((cell, index) => {
            const item = slots[index];
            paint(cell, item);
            cell.setAttribute('aria-label', `${Math.floor(index / pads.PAD_COLUMNS) + 1}${w('row')} ${index % pads.PAD_COLUMNS + 1}${w('column')} · ${item ? `${w(item.kind)} ${pads.padLabel(item)}` : w('empty')}`);
        });
        sources.forEach((node) => {
            const kind = node.dataset.kind;
            paint(node, pads.padItem(kind, value));
            node.append(el('small', '', w(kind)));
            node.classList.toggle('is-picked', picked === kind);
            node.setAttribute('aria-pressed', String(picked === kind));
            node.setAttribute('aria-label', w(kind));
        });
        drawing.draw(preview, slots, {maxFont: 24, short: display.get().shortNumbers});
        remove.hidden = !display.layouts()[characterId];
        save.disabled = !slots.some(pads.isAction);
    }
    function update(next) { slots = next; message.textContent = ''; render(); }

    /* ---------- 칸 설정(꾹 누르기) ---------- */
    function openConfig(index) {
        editing = index;
        const item = () => slots[editing];
        const kinds = el('div', 'lc-ed-kinds');
        const field = valueField(() => item()?.value || value, (next) => { if (item()) update(pads.placeItem(slots, editing, pads.padItem(item().kind, next))); });
        const sync = () => {
            kinds.childNodes.forEach((node) => node.classList.toggle('is-primary', node.dataset.kind === item()?.kind));
            field.hidden = !item()?.value;
            field.sync();
        };
        for (const kind of pads.PAD_KINDS) {
            const node = text('lc-chip', w(kind), () => { update(pads.placeItem(slots, editing, pads.padItem(kind, item()?.value || value))); sync(); });
            node.dataset.kind = kind;
            kinds.append(node);
        }
        const actions = el('div', 'lc-dialog-actions');
        actions.append(
            text('lc-chip', w('erase'), () => { update(pads.placeItem(slots, editing, null)); closeConfig(); }),
            text('lc-chip is-primary', w('done'), closeConfig),
        );
        const sheet = el('div', 'lc-ed-sheet');
        sheet.append(el('strong', '', `${w('slot')} · ${Math.floor(index / pads.PAD_COLUMNS) + 1}${w('row')} ${index % pads.PAD_COLUMNS + 1}${w('column')}`), kinds, field, actions);
        config.replaceChildren(sheet);
        config.hidden = false;
        sync();
        kinds.firstChild.focus();
    }
    function closeConfig() {
        if (config.hidden) return;
        config.hidden = true;
        cells[editing]?.focus();
    }
    config.addEventListener('click', (event) => { if (event.target === config) closeConfig(); });

    /* ---------- 끌어 넣기 ---------- */
    let press = null;
    // 세로 휴대폰에서는 대화상자를 90° 돌려 그리므로 화면 좌표를 대화상자 안 좌표로 바꾼다.
    function local(x, y) {
        const rect = dialog.getBoundingClientRect();
        const matrix = new DOMMatrixReadOnly(getComputedStyle(dialog).transform);
        const point = new DOMMatrixReadOnly([matrix.a, matrix.b, matrix.c, matrix.d, 0, 0]).inverse()
            .transformPoint(new DOMPoint(x - rect.left - rect.width / 2, y - rect.top - rect.height / 2));
        return {x: point.x + dialog.offsetWidth / 2 - dialog.clientLeft + dialog.scrollLeft, y: point.y + dialog.offsetHeight / 2 - dialog.clientTop + dialog.scrollTop};
    }
    const slotAt = (event) => {
        const cell = document.elementFromPoint(event.clientX, event.clientY)?.closest('[data-slot]');
        return cell && grid.contains(cell) ? Number(cell.dataset.slot) : -1;
    };
    function endPress() {
        clearTimeout(press?.timer);
        press = null;
        ghost.hidden = true;
        cells.forEach((cell) => cell.classList.remove('is-over', 'is-source'));
    }
    dialog.addEventListener('pointerdown', (event) => {
        const node = event.target.closest('[data-slot], .lc-ed-palette [data-kind]');
        if (!node || event.button !== 0 || !config.hidden) return;
        const slot = node.dataset.slot === undefined ? -1 : Number(node.dataset.slot);
        const item = slot >= 0 ? slots[slot] : pads.padItem(node.dataset.kind, value);
        node.setPointerCapture(event.pointerId);
        press = {id: event.pointerId, x: event.clientX, y: event.clientY, slot, item, dragging: false, handled: false, timer: 0};
        if (slot >= 0) press.timer = setTimeout(() => { if (press && !press.dragging) { endPress(); suppressClick = true; openConfig(slot); } }, pads.LONG_PRESS_MS);
    });
    dialog.addEventListener('pointermove', (event) => {
        if (!press || event.pointerId !== press.id) return;
        if (!press.dragging) {
            if (Math.hypot(event.clientX - press.x, event.clientY - press.y) < pads.DRAG_DISTANCE) return;
            clearTimeout(press.timer);
            if (!press.item) { endPress(); suppressClick = true; return; }
            press.dragging = true;
            paint(ghost, press.item);
            ghost.classList.add('lc-ed-ghost');
            ghost.hidden = false;
            if (press.slot >= 0) cells[press.slot].classList.add('is-source');
        }
        const point = local(event.clientX, event.clientY);
        ghost.style.left = `${point.x}px`;
        ghost.style.top = `${point.y}px`;
        const over = slotAt(event);
        cells.forEach((cell, index) => cell.classList.toggle('is-over', index === over));
    });
    let suppressClick = false;
    dialog.addEventListener('pointerup', (event) => {
        if (!press || event.pointerId !== press.id) return;
        const {dragging, slot, item} = press;
        endPress();
        if (!dragging) return;
        suppressClick = true;
        const over = slotAt(event);
        if (slot < 0) { if (over >= 0) update(pads.placeItem(slots, over, item)); }
        else update(over < 0 ? pads.placeItem(slots, slot, null) : pads.moveItem(slots, slot, over));
        window.calculatorFeedback?.play('tap');
    });
    dialog.addEventListener('pointercancel', () => press && endPress());
    dialog.addEventListener('contextmenu', (event) => { if (event.target.closest('[data-slot], [data-kind]')) event.preventDefault(); });
    dialog.addEventListener('pointerdown', () => { suppressClick = false; }, true);
    // 끌지 않고 누르기: 버튼을 고른 뒤 칸을 누르면 들어간다. 고른 버튼이 없으면 칸 설정을 연다.
    grid.addEventListener('click', (event) => {
        const cell = event.target.closest('[data-slot]');
        if (!cell || suppressClick) return;
        const index = Number(cell.dataset.slot);
        if (picked) update(pads.placeItem(slots, index, pads.padItem(picked, value)));
        else openConfig(index);
    });
    palette.addEventListener('click', (event) => {
        const node = event.target.closest('[data-kind]');
        if (!node || suppressClick) return;
        picked = picked === node.dataset.kind ? null : node.dataset.kind;
        render();
    });

    /* ---------- 저장 · 캐릭터 ---------- */
    function load(id) {
        characterId = String(id);
        select.value = characterId;
        const layout = display.layouts()[characterId];
        slots = layout ? layout.slots : pads.PAD_PRESETS['4'];
        mirror = layout ? layout.mirror : true;
        saved = snapshot();
        mirrorInput.checked = mirror;
        message.textContent = '';
        render();
    }
    const leave = () => !dirty() || window.confirm(w('discard'));
    function close() { if (leave()) dialog.close(); }
    const mirrorLabel = el('label', 'lc-check');
    const mirrorInput = el('input');
    mirrorInput.type = 'checkbox';
    mirrorInput.addEventListener('change', () => { mirror = mirrorInput.checked; });
    mirrorLabel.append(mirrorInput, el('span', '', w('mirror')));
    const remove = text('lc-chip is-danger', w('remove'), () => {
        if (!window.confirm(w('confirmRemove'))) return;
        display.saveLayout(characterId, null);
        load(characterId);
    });
    const save = text('lc-chip is-primary', w('save'), () => {
        if (!slots.some(pads.isAction)) { message.textContent = w('needButton'); return; }
        if (!display.saveLayout(characterId, {slots, mirror})) { message.textContent = w('failed'); return; }
        saved = snapshot();
        // 지금 그 캐릭터를 쓰는 자리에는 바로 적용한다.
        const current = String(display.state()?.players?.[side]?.character?.id || '');
        if (current === characterId) display.set({buttons: {...display.get().buttons, [side]: 'custom'}});
        dialog.close();
    });
    select.addEventListener('change', () => { const next = select.value; if (leave()) load(next); else select.value = characterId; });
    dialog.addEventListener('cancel', (event) => {
        event.preventDefault();
        if (!config.hidden) closeConfig(); else close();
    });

    const head = el('div', 'lc-ed-head');
    head.append(el('h2', '', w('title')), select);
    const left = el('div', 'lc-ed-column');
    const presets = el('div', 'lc-ed-chips');
    presets.append(
        text('lc-chip', w('four'), () => update(pads.PAD_PRESETS['4'])),
        text('lc-chip', w('eight'), () => update(pads.PAD_PRESETS['8'])),
        text('lc-chip', w('flip'), () => update(pads.flipSlots(slots))),
        text('lc-chip', w('clear'), () => update(pads.emptySlots())),
    );
    left.append(el('p', 'lc-dialog-label', w('grid')), grid, presets, el('p', 'lc-dialog-label', w('preview')), preview);
    const right = el('div', 'lc-ed-column');
    const field = valueField(() => value, (next) => { value = next; render(); });
    right.append(el('p', 'lc-dialog-label', w('palette')), palette, el('p', 'lc-dialog-label', w('value')), field, el('p', 'lc-dialog-note', w('help')), mirrorLabel);
    const body = el('div', 'lc-ed-body');
    body.append(left, right);
    const actions = el('div', 'lc-dialog-actions');
    actions.append(remove, message, text('lc-chip', w('cancel'), close), save);
    dialog.append(head, body, actions, config, ghost);
    root.append(dialog);
    if ('ResizeObserver' in window) new ResizeObserver(() => dialog.open && render()).observe(preview);

    function characters() {
        const list = new Map();
        const players = display.state()?.players || {};
        for (const target of ['p1', 'p2']) if (players[target]?.character?.id) list.set(String(players[target].character.id), players[target].character.name);
        const options = JSON.parse(document.getElementById('battle-character-options')?.textContent || '{}');
        for (const character of options.p1?.options || []) if (!list.has(String(character.id))) list.set(String(character.id), character.name);
        return list;
    }
    window.calculatorLayoutEditor = {
        open(target) {
            side = target;
            picked = null;
            select.replaceChildren(...[...characters()].map(([id, name]) => { const option = el('option', '', name); option.value = id; return option; }));
            const current = display.state()?.players?.[target]?.character?.id;
            if (!current) return;
            config.hidden = true;
            dialog.showModal();
            load(current);
        },
    };
})();
