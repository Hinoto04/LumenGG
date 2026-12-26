(() => {
    const root = document.querySelector("[data-rule-lab]");
    if (!root) return;

    const lang = ["ko", "en", "ja"].includes(root.dataset.lang) ? root.dataset.lang : "ko";
    const T = {
        ko: {
            atk: "공격", def: "수비", high: "상단", mid: "중단", low: "하단",
            refSpeed: "참조 속도 (FP 전)", judgeSpeed: "판정 속도 (FP 후)",
            fpNote: "배틀에서 양쪽 FP는 모두 0으로 소모됩니다 (수비·고정 속도 포함).",
            grabNote: "그랩 무효: 상대가 패의 그랩 1장을 브레이크하면 판정 효과·데미지를 중단하고 같은 턴 레디 페이즈를 다시 진행합니다 (이미 쓴 사용 시 효과·FP는 유지).",
            comboNote: "콤보 판정 공격이 히트/카운터하면 콤보 타임이 시작되며, 이 배틀에서는 캐치를 할 수 없습니다.",
            step: "판정 흐름",
            resBothDef: "무승부 · 서로 수비",
            resBothDefDesc: "방어·회피·히트·카운터 효과는 발동하지 않고, 사용 시·판정 전·판정 후·사용 후 효과만 처리합니다.",
            resBothEvade: "무승부 · 서로 회피",
            resBothEvadeDesc: "양쪽 공격이 서로를 회피했습니다. 회피 시 효과만 처리하고 데미지는 없습니다.",
            resCounterEvade: (w) => `${w} 카운터 (특수 회피)`,
            resCounterSpeed: (w) => `${w} 카운터 (속도 승)`,
            resClash: (loser, diff) => diff > 0 ? `무승부 · 상쇄 (${loser} 체력 -${diff})` : "무승부 · 상쇄 (데미지 차이 0)",
            resClashDesc: "양쪽 공격의 히트 시 효과 → 상쇄 시 효과 → 판정 결과 FP 동시 적용 → 데미지 차이만큼 낮은 쪽이 체력을 잃습니다 (수비 데미지 0).",
            resTrade: "무승부 · 동시히트",
            resTradeDesc: "FP 적용 후 판정 속도가 같습니다. 양쪽 히트 효과 → FP 동시 적용 → 데미지 동시 적용.",
            resEvade: (w) => `${w} 회피 성공`,
            resGuard: (w) => `${w} 방어 성공`,
            resHit: (w) => `${w} 히트`,
            damageTo: (p, d) => `${p} 데미지 -${d}`,
            noDamage: "데미지 0",
            priorityWin: (w, reason) => `우선권: ${w} (${reason})`,
            prReasons: { fp: "FP가 더 높음", hp: "FP 동률 → 체력이 더 높음", hand: "FP·체력 동률 → 패가 더 많음", prev: "모두 동률 → 이전 우선권 보유자 유지" },
            fpClamp: "계산 결과가 0 이하이므로 실제 속도는 1입니다.",
            fpFixedMsg: "속도 고정 상태: FP 변화는 속도에 반영되지 않지만 보유 FP는 전부 0으로 소모됩니다.",
            fpSummary: (p, r, j) => `인쇄 ${p} → 참조 ${r} → 판정 ${j}`,
            fpOrderHint: "낮을수록 빠름",
            comboCard: "콤보",
            comboSpeed: "속도",
            comboDmg: "기본 데미지",
            comboDel: "삭제",
            comboOk: "연결 OK",
            comboBadSpeed: (exp) => `속도 ${exp} 필요`,
            comboZeroDmg: "보정 후 0 이하 → 사용 불가",
            comboTotal: (n, total) => `${n}콤보 · 합계 데미지 ${total.toLocaleString()}`,
            comboPairWarn: "2·3콤보는 함께 제시해야 진행할 수 있습니다. 2장만으로는 기본 콤보를 이어갈 수 없습니다.",
            comboEndNote: "종료 시 1콤보를 포함한 모든 콤보 카드는 리스트로 가고 양쪽 FP는 0이 됩니다 (캐치 불가).",
            comboDefault: [
                { name: "세츠 슬래시", speed: 6, dmg: 500 },
                { name: "커팅", speed: 5, dmg: 400 },
                { name: "스로킥", speed: 6, dmg: 300 },
                { name: "카운터 랫", speed: 7, dmg: 500 },
                { name: "세츠메이 킥", speed: 8, dmg: 500 },
            ],
            catchNone: "현재 FP 조건으로는 FP 캐치를 할 수 없습니다.",
            catchPos: (p, max) => `${p} 양수 FP 캐치 가능 (속도 ${max} 이하 공격)`,
            catchNeg: (p, max) => `${p} 음수 FP 캐치 가능 (상대 FP ${-max}의 절댓값 → 속도 ${max} 이하 공격)`,
            catchEff: "카드 효과 캐치 조건을 먼저 처리한 뒤, 가능하면 FP 캐치를 추가로 선언할 수 있습니다.",
            catchBoth: (p) => `양쪽 다 가능 → 우선권 보유자(${p})가 먼저 시작합니다. 한쪽이 시작하면 캐치 타임 동안 상대 캐치 권리는 사라집니다.`,
            catchOrder: "처리 순서: 사용 시 → 캐치 시 → 히트 시 → 데미지 → 사용 후 (판정 전 없음 · 그랩 무효 외 방어/회피/상쇄 불가)",
            doPass: "정체 조건 충족",
            doReset: "초기화",
            doTriggered: (n) => `연속 ${n}/3 — 디펜스 오버 발생! 양쪽 배틀 존 카드를 브레이크하고 일반 보충 규칙을 적용합니다.`,
            doCount: (n) => `현재 연속 정체: ${n} / 3 (3회 연속 시 양쪽 배틀 존 브레이크)`,
            stEvadeHit: "회피 확인",
            stGuardHit: "방어 확인",
            stSpeed: "속도 비교",
            stClash: "상쇄 확인",
            stDone: "결과 적용",
        },
        en: {
            atk: "Attack", def: "Defense", high: "High", mid: "Mid", low: "Low",
            refSpeed: "Ref speed (pre-FP)", judgeSpeed: "Judge speed (post-FP)",
            fpNote: "Both players spend all FP to 0 in battle (even on Defense or fixed speed).",
            grabNote: "Grab cancel: breaking 1 Grab from hand stops unresolved judgment effects & damage, then repeats this turn's Ready Phase (on-use effects and FP stay).",
            comboNote: "When a Combo attack hits or counters, Combo Time starts and no Catch can happen this battle.",
            step: "Resolution trace",
            resBothDef: "Draw · Both Defense",
            resBothDefDesc: "Guard/evade/hit/counter effects do not fire; only on-use, pre-judgment, post-judgment, and after-use effects resolve.",
            resBothEvade: "Draw · Both Evade",
            resBothEvadeDesc: "Both attacks evade each other. Evade effects resolve and no damage is dealt.",
            resCounterEvade: (w) => `${w} Counter (Evade)`,
            resCounterSpeed: (w) => `${w} Counter (Faster)`,
            resClash: (loser, diff) => diff > 0 ? `Draw · Clash (${loser} HP -${diff})` : "Draw · Clash (0 diff)",
            resClashDesc: "Resolve both Hit effects → Clash effects → Result FP simultaneously → lower damage side takes the difference (Defense damage = 0).",
            resTrade: "Draw · Simultaneous Hit",
            resTradeDesc: "Post-FP speeds tie. Resolve Hit effects → simultaneous FP → simultaneous damage.",
            resEvade: (w) => `${w} Evade`,
            resGuard: (w) => `${w} Guard`,
            resHit: (w) => `${w} Hit`,
            damageTo: (p, d) => `${p} takes ${d}`,
            noDamage: "0 damage",
            priorityWin: (w, reason) => `Priority: ${w} (${reason})`,
            prReasons: { fp: "higher FP", hp: "FP tied → higher HP", hand: "FP & HP tied → more cards in hand", prev: "all tied → previous holder keeps it" },
            fpClamp: "Result ≤ 0 clamps to actual speed 1.",
            fpFixedMsg: "Fixed speed: FP does not change speed, but all FP is still reset to 0.",
            fpSummary: (p, r, j) => `Printed ${p} → Ref ${r} → Judge ${j}`,
            fpOrderHint: "Lower = Faster",
            comboCard: "Combo", comboSpeed: "Speed", comboDmg: "Base dmg", comboDel: "Remove",
            comboOk: "Valid link",
            comboBadSpeed: (exp) => `Needs speed ${exp}`,
            comboZeroDmg: "≤ 0 after penalty · illegal",
            comboTotal: (n, total) => `${n}-hit combo · Total ${total.toLocaleString()}`,
            comboPairWarn: "Combo 2 and Combo 3 must be presented together; 2 cards alone cannot continue a basic combo.",
            comboEndNote: "All combo cards (including #1) go to List and both FPs reset to 0 (no Catch).",
            comboDefault: [
                { name: "Setsu Slash", speed: 6, dmg: 500 },
                { name: "Cutting", speed: 5, dmg: 400 },
                { name: "Throw Kick", speed: 6, dmg: 300 },
                { name: "Counter Rat", speed: 7, dmg: 500 },
                { name: "Setsumei Kick", speed: 8, dmg: 500 },
            ],
            catchNone: "No FP Catch is available with these FP values.",
            catchPos: (p, max) => `${p} Positive-FP Catch (speed ≤ ${max})`,
            catchNeg: (p, max) => `${p} Negative-FP Catch (opp FP ${-max} → speed ≤ ${max})`,
            catchEff: "Effect-granted Catch resolves first; FP Catch may follow if still eligible.",
            catchBoth: (p) => `Both eligible → Priority holder (${p}) goes first and locks the Catch window.`,
            catchOrder: "Order: On-use → On-catch → On-hit → Damage → After-use (no pre-judgment; only Grab cancel stops it).",
            doPass: "Counts toward stall",
            doReset: "Resets streak",
            doTriggered: (n) => `Streak ${n}/3 — Defense Over! Break both Battle Zone cards (normal refill applies).`,
            doCount: (n) => `Current streak: ${n} / 3 (triggers at 3 consecutive battles)`,
            stEvadeHit: "Evade check", stGuardHit: "Guard check", stSpeed: "Speed check", stClash: "Clash check", stDone: "Outcome",
        },
        ja: {
            atk: "攻撃", def: "防御", high: "上段", mid: "中段", low: "下段",
            refSpeed: "参照速度（FP前）", judgeSpeed: "判定速度（FP後）",
            fpNote: "バトルでは両者のFPはすべて0になります（防御・速度固定含む）。",
            grabNote: "グラップ無効：手札のグラップ1枚をブレイクすると未処理の判定効果とダメージを止め、同じターンのレディフェイズをやり直します（使用時効果・FPは維持）。",
            comboNote: "コンボ判定がヒット／カウンターするとコンボタイムが始まり、このバトルではキャッチできません。",
            step: "判定の流れ",
            resBothDef: "引き分け・相互防御",
            resBothDefDesc: "防御・回避・ヒット・カウンター効果は発動せず、使用時・判定前・判定後・使用後のみ処理します。",
            resBothEvade: "引き分け・相互回避",
            resBothEvadeDesc: "両者の攻撃が互いに回避されました。回避時効果のみ処理しダメージはありません。",
            resCounterEvade: (w) => `${w} カウンター（特殊回避）`,
            resCounterSpeed: (w) => `${w} カウンター（速度勝）`,
            resClash: (loser, diff) => diff > 0 ? `引き分け・相殺（${loser} 体力 -${diff}）` : "引き分け・相殺（差0）",
            resClashDesc: "両者のヒット時効果 → 相殺時効果 → 結果FP同時適用 → 低い側がダメージ差を受けます（防御ダメージ0）。",
            resTrade: "引き分け・相打ち",
            resTradeDesc: "FP後の判定速度が同じです。ヒット効果 → FP同時適用 → ダメージ同時適用。",
            resEvade: (w) => `${w} 回避成功`,
            resGuard: (w) => `${w} ガード成功`,
            resHit: (w) => `${w} ヒット`,
            damageTo: (p, d) => `${p} ダメージ -${d}`,
            noDamage: "ダメージ 0",
            priorityWin: (w, reason) => `優先権：${w}（${reason}）`,
            prReasons: { fp: "FPが高い", hp: "FP同値 → 体力が高い", hand: "FP・体力同値 → 手札が多い", prev: "すべて同値 → 前の保持者を維持" },
            fpClamp: "0以下は実際の速度1になります。",
            fpFixedMsg: "速度固定中：FPは速度に反映されませんが、FP自体は0に消費されます。",
            fpSummary: (p, r, j) => `印刷 ${p} → 参照 ${r} → 判定 ${j}`,
            fpOrderHint: "小さいほど速い",
            comboCard: "コンボ", comboSpeed: "速度", comboDmg: "元ダメージ", comboDel: "削除",
            comboOk: "接続OK",
            comboBadSpeed: (exp) => `速度 ${exp} が必要`,
            comboZeroDmg: "補正後0以下 → 使用不可",
            comboTotal: (n, total) => `${n}コンボ・合計 ${total.toLocaleString()}`,
            comboPairWarn: "2・3コンボは同時に提示する必要があります。2枚だけでは基本コンボを続けられません。",
            comboEndNote: "終了時に1コンボを含む全コンボカードがリストへ行き両者FPは0になります（キャッチ不可）。",
            comboDefault: [
                { name: "セツスラッシュ", speed: 6, dmg: 500 },
                { name: "カッティング", speed: 5, dmg: 400 },
                { name: "スローキック", speed: 6, dmg: 300 },
                { name: "カウンターラット", speed: 7, dmg: 500 },
                { name: "セツメイキック", speed: 8, dmg: 500 },
            ],
            catchNone: "このFP条件ではFPキャッチできません。",
            catchPos: (p, max) => `${p} 正FPキャッチ可能（速度 ${max} 以下）`,
            catchNeg: (p, max) => `${p} 負FPキャッチ可能（相手FP ${-max} → 速度 ${max} 以下）`,
            catchEff: "効果キャッチを先に処理し、可能ならFPキャッチを追加で宣言できます。",
            catchBoth: (p) => `両者可能 → 優先権保持者（${p}）が先に開始し、その間相手の権利は消えます。`,
            catchOrder: "順序：使用時 → キャッチ時 → ヒット時 → ダメージ → 使用後（判定前なし・グラップ無効以外の防御不可）",
            doPass: "停滞条件を満たす",
            doReset: "リセット",
            doTriggered: (n) => `連続 ${n}/3 — ディフェンスオーバー発生！両者のバトルゾーンをブレイクし通常補充を行います。`,
            doCount: (n) => `現在の連続回数：${n} / 3（3連続で両者ブレイク）`,
            stEvadeHit: "回避確認", stGuardHit: "防御確認", stSpeed: "速度比較", stClash: "相殺確認", stDone: "結果適用",
        },
    }[lang];

    const tabs = Array.from(root.querySelectorAll("[data-lab-tab]"));
    const panels = Array.from(root.querySelectorAll("[data-lab-panel]"));

    function activateTab(key) {
        if (!tabs.some((tab) => tab.dataset.labTab === key)) return;
        tabs.forEach((tab) => {
            const active = tab.dataset.labTab === key;
            tab.classList.toggle("is-active", active);
            tab.setAttribute("aria-selected", active ? "true" : "false");
        });
        panels.forEach((panel) => {
            panel.hidden = panel.dataset.labPanel !== key;
        });
    }

    tabs.forEach((tab) => {
        tab.addEventListener("click", () => activateTab(tab.dataset.labTab));
    });
    document.querySelectorAll("[data-open-lab-tab]").forEach((btn) => {
        btn.addEventListener("click", () => {
            activateTab(btn.dataset.openLabTab);
            root.scrollIntoView({ behavior: "smooth", block: "start" });
        });
    });

    function clampSpeed(value) {
        return value <= 0 ? 1 : value;
    }

    // --- Battle Resolver ---
    const bVal = (name) => root.querySelector(`[data-b="${name}"]`);
    const battleOutput = root.querySelector("[data-battle-output]");

    function readFighter(prefix) {
        const type = bVal(`${prefix}-type`).value;
        const speed = Number(bVal(`${prefix}-speed`).value) || 0;
        const mod = Number(bVal(`${prefix}-mod`).value) || 0;
        const fp = Number(bVal(`${prefix}-fp`).value) || 0;
        const fixed = bVal(`${prefix}-fixed`).checked;
        const refSpeed = clampSpeed(speed + mod);
        const judgeSpeed = fixed ? refSpeed : clampSpeed(refSpeed - fp);
        return {
            label: prefix === "a" ? "A" : "B",
            type,
            pos: bVal(`${prefix}-pos`).value,
            speed,
            mod,
            fp,
            fixed,
            refSpeed,
            judgeSpeed,
            dmg: type === "attack" ? Math.max(0, Number(bVal(`${prefix}-dmg`).value) || 0) : 0,
            evade: type === "attack" && bVal(`${prefix}-evade`).checked,
            clash: type === "attack" && bVal(`${prefix}-clash`).checked,
            grab: type === "attack" && bVal(`${prefix}-grab`).checked,
            combo: type === "attack" && bVal(`${prefix}-combo`).checked,
            guardPos: {
                high: bVal(`${prefix}-guard-high`).checked,
                mid: bVal(`${prefix}-guard-mid`).checked,
                low: bVal(`${prefix}-guard-low`).checked,
            },
            evadePos: {
                high: bVal(`${prefix}-evade-high`).checked,
                mid: bVal(`${prefix}-evade-mid`).checked,
                low: bVal(`${prefix}-evade-low`).checked,
            },
            defClash: type === "defense" && bVal(`${prefix}-def-clash`).checked,
        };
    }

    function syncBattleVisibility() {
        ["a", "b"].forEach((p) => {
            const isAtk = bVal(`${p}-type`).value === "attack";
            root.querySelectorAll(`[data-b-show="${p}-atk"]`).forEach((el) => { el.hidden = !isAtk; });
            root.querySelectorAll(`[data-b-show="${p}-def"]`).forEach((el) => { el.hidden = isAtk; });
        });
    }

    function renderBattle() {
        syncBattleVisibility();
        const a = readFighter("a");
        const b = readFighter("b");
        const traces = [];
        let headline = "";
        let tone = "neutral";
        let detail = "";
        let damageText = T.noDamage;
        let showGrab = false;
        let showCombo = false;

        if (a.type === "defense" && b.type === "defense") {
            headline = T.resBothDef;
            detail = T.resBothDefDesc;
            traces.push([T.stDone, headline]);
        } else if (a.type === "attack" && b.type === "attack") {
            const aEvaded = b.evade;
            const bEvaded = a.evade;
            traces.push([T.stEvadeHit, `A ${T.refSpeed} ${a.refSpeed} / ${T.judgeSpeed} ${a.judgeSpeed} · B ${T.refSpeed} ${b.refSpeed} / ${T.judgeSpeed} ${b.judgeSpeed}`]);
            if (aEvaded && bEvaded) {
                headline = T.resBothEvade;
                detail = T.resBothEvadeDesc;
                tone = "neutral";
            } else if (bEvaded) {
                headline = T.resCounterEvade("A");
                damageText = T.damageTo("B", a.dmg);
                tone = "win";
                showGrab = a.grab;
                showCombo = a.combo;
            } else if (aEvaded) {
                headline = T.resCounterEvade("B");
                damageText = T.damageTo("A", b.dmg);
                tone = "loss";
                showGrab = b.grab;
                showCombo = b.combo;
            } else if (a.judgeSpeed === b.judgeSpeed) {
                headline = T.resTrade;
                detail = T.resTradeDesc;
                damageText = `${T.damageTo("A", b.dmg)} · ${T.damageTo("B", a.dmg)}`;
                tone = "neutral";
                showGrab = a.grab || b.grab;
                showCombo = a.combo || b.combo;
                traces.push([T.stSpeed, `${a.judgeSpeed} = ${b.judgeSpeed}`]);
            } else {
                const aFaster = a.judgeSpeed < b.judgeSpeed;
                const faster = aFaster ? a : b;
                const slower = aFaster ? b : a;
                traces.push([T.stSpeed, `${faster.label}(${faster.judgeSpeed}) < ${slower.label}(${slower.judgeSpeed})`]);
                if (slower.clash) {
                    const diff = Math.abs(a.dmg - b.dmg);
                    const loser = a.dmg < b.dmg ? "A" : b.dmg < a.dmg ? "B" : "";
                    headline = T.resClash(loser, diff);
                    detail = T.resClashDesc;
                    damageText = diff > 0 ? T.damageTo(loser, diff) : T.noDamage;
                    tone = "accent";
                    traces.push([T.stClash, `${slower.label} (${slower.dmg}) vs ${faster.label} (${faster.dmg})`]);
                } else {
                    headline = T.resCounterSpeed(faster.label);
                    damageText = T.damageTo(slower.label, faster.dmg);
                    tone = aFaster ? "win" : "loss";
                    showGrab = faster.grab;
                    showCombo = faster.combo;
                }
            }
        } else {
            const atk = a.type === "attack" ? a : b;
            const df = a.type === "defense" ? a : b;
            const evaded = Boolean(df.evadePos[atk.pos]);
            const guarded = Boolean(df.guardPos[atk.pos]);
            traces.push([T.stEvadeHit, `${atk.label}: ${T[atk.pos]} (${T.refSpeed} ${atk.refSpeed})`]);
            if (evaded) {
                headline = T.resEvade(df.label);
                tone = df.label === "A" ? "win" : "loss";
            } else if (df.defClash) {
                headline = T.resClash(df.label, atk.dmg);
                detail = T.resClashDesc;
                damageText = T.damageTo(df.label, atk.dmg);
                tone = "accent";
                traces.push([T.stClash, `${atk.dmg} - 0 = ${atk.dmg}`]);
            } else if (guarded) {
                headline = T.resGuard(df.label);
                tone = df.label === "A" ? "win" : "loss";
                traces.push([T.stGuardHit, `${df.label} ✓ ${T[atk.pos]}`]);
            } else {
                headline = T.resHit(atk.label);
                damageText = T.damageTo(df.label, atk.dmg);
                tone = atk.label === "A" ? "win" : "loss";
                showGrab = atk.grab;
                showCombo = atk.combo;
            }
        }

        const extraNotes = [T.fpNote];
        if (showGrab) extraNotes.push(T.grabNote);
        if (showCombo) extraNotes.push(T.comboNote);

        battleOutput.replaceChildren();
        const badge = document.createElement("div");
        badge.className = `v2-lab-result-head is-${tone}`;
        const hStrong = document.createElement("strong");
        hStrong.textContent = headline;
        const dmgSpan = document.createElement("span");
        dmgSpan.textContent = damageText;
        badge.append(hStrong, dmgSpan);
        battleOutput.appendChild(badge);

        if (detail) {
            const p = document.createElement("p");
            p.className = "v2-lab-result-desc";
            p.textContent = detail;
            battleOutput.appendChild(p);
        }

        if (traces.length) {
            const ul = document.createElement("ul");
            ul.className = "v2-lab-trace";
            traces.forEach(([label, val]) => {
                const li = document.createElement("li");
                const b = document.createElement("b");
                b.textContent = label;
                const s = document.createElement("span");
                s.textContent = val;
                li.append(b, s);
                ul.appendChild(li);
            });
            battleOutput.appendChild(ul);
        }

        const note = document.createElement("p");
        note.className = "v2-lab-footnote";
        note.textContent = extraNotes.join(" ");
        battleOutput.appendChild(note);
    }

    root.querySelectorAll("[data-b]").forEach((el) => {
        el.addEventListener("input", renderBattle);
        el.addEventListener("change", renderBattle);
    });

    const presets = {
        speed: { "a-type": "attack", "b-type": "attack", "a-speed": 8, "a-mod": 0, "a-fp": 2, "a-dmg": 500, "a-fixed": false, "a-evade": false, "a-clash": false, "a-grab": false, "a-combo": false, "b-speed": 7, "b-mod": 0, "b-fp": 0, "b-dmg": 400, "b-fixed": false, "b-evade": false, "b-clash": false, "b-grab": false, "b-combo": false },
        clash: { "a-type": "attack", "b-type": "attack", "a-speed": 9, "a-mod": 0, "a-fp": 0, "a-dmg": 700, "a-fixed": false, "a-evade": false, "a-clash": true, "a-grab": false, "a-combo": false, "b-speed": 6, "b-mod": 0, "b-fp": 0, "b-dmg": 400, "b-fixed": false, "b-evade": false, "b-clash": false, "b-grab": false, "b-combo": false },
        guard: { "a-type": "attack", "a-pos": "mid", "a-speed": 7, "a-fp": 0, "a-dmg": 500, "a-fixed": false, "a-evade": false, "a-clash": false, "b-type": "defense", "b-guard-high": true, "b-guard-mid": true, "b-guard-low": false, "b-evade-high": false, "b-evade-mid": false, "b-evade-low": false, "b-def-clash": false },
        "evade-counter": { "a-type": "attack", "b-type": "attack", "a-speed": 9, "a-mod": 0, "a-fp": 0, "a-dmg": 500, "a-fixed": false, "a-evade": true, "a-clash": false, "a-combo": true, "b-speed": 6, "b-mod": 0, "b-fp": 2, "b-dmg": 400, "b-fixed": false, "b-evade": false, "b-clash": false },
        trade: { "a-type": "attack", "b-type": "attack", "a-speed": 8, "a-mod": 0, "a-fp": 2, "a-dmg": 500, "a-fixed": false, "a-evade": false, "a-clash": false, "b-speed": 6, "b-mod": 0, "b-fp": 0, "b-dmg": 400, "b-fixed": false, "b-evade": false, "b-clash": false },
    };
    root.querySelectorAll("[data-preset]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const data = presets[btn.dataset.preset];
            if (!data) return;
            Object.entries(data).forEach(([k, v]) => {
                const el = bVal(k);
                if (!el) return;
                if (el.type === "checkbox") el.checked = Boolean(v);
                else el.value = String(v);
            });
            renderBattle();
        });
    });

    // --- FP & Speed Calculator ---
    const fpResult = root.querySelector("[data-fp-result]");
    function renderFp() {
        const printed = Number(root.querySelector('[data-fp="printed"]').value) || 0;
        const mod = Number(root.querySelector('[data-fp="mod"]').value) || 0;
        const fp = Number(root.querySelector('[data-fp="fp"]').value) || 0;
        const fixed = root.querySelector('[data-fp="fixed"]').checked;
        root.querySelector('[data-fp-out="printed"]').textContent = String(printed);
        root.querySelector('[data-fp-out="mod"]').textContent = mod > 0 ? `+${mod}` : String(mod);
        root.querySelector('[data-fp-out="fp"]').textContent = fp > 0 ? `+${fp}` : String(fp);

        const rawRef = printed + mod;
        const ref = clampSpeed(rawRef);
        const rawJudge = fixed ? ref : ref - fp;
        const judge = clampSpeed(rawJudge);
        const pct = Math.min(100, Math.max(0, ((judge - 1) / 14) * 100));

        fpResult.replaceChildren();
        const metrics = document.createElement("div");
        metrics.className = "v2-lab-speed-metrics";
        [[T.refSpeed, ref], [T.judgeSpeed, judge]].forEach(([lbl, val], idx) => {
            const box = document.createElement("div");
            box.className = idx === 1 ? "is-highlight" : "";
            const s = document.createElement("span");
            s.textContent = lbl;
            const st = document.createElement("strong");
            st.textContent = String(val);
            box.append(s, st);
            metrics.appendChild(box);
        });
        const ruler = document.createElement("div");
        ruler.className = "v2-lab-ruler";
        const bar = document.createElement("div");
        bar.className = "v2-lab-ruler-pin";
        bar.style.left = `${pct}%`;
        ruler.appendChild(bar);
        const labels = document.createElement("div");
        labels.className = "v2-lab-ruler-labels";
        const l1 = document.createElement("span"); l1.textContent = `1 (${T.fpOrderHint})`;
        const l2 = document.createElement("span"); l2.textContent = "8";
        const l3 = document.createElement("span"); l3.textContent = "15";
        labels.append(l1, l2, l3);
        const note = document.createElement("p");
        note.className = "v2-lab-footnote";
        const extra = [];
        if (fixed) extra.push(T.fpFixedMsg);
        if (rawRef <= 0 || (!fixed && rawJudge <= 0)) extra.push(T.fpClamp);
        note.textContent = `${T.fpSummary(printed, ref, judge)}${extra.length ? " · " + extra.join(" ") : ""}`;
        fpResult.append(metrics, ruler, labels, note);
    }
    root.querySelectorAll("[data-fp]").forEach((el) => {
        el.addEventListener("input", renderFp);
        el.addEventListener("change", renderFp);
    });

    // --- Priority Comparator ---
    const prResult = root.querySelector("[data-pr-result]");
    function renderPriority() {
        const g = (k) => Number(root.querySelector(`[data-pr="${k}"]`).value) || 0;
        const aFp = g("a-fp"), bFp = g("b-fp");
        const aHp = g("a-hp"), bHp = g("b-hp");
        const aHand = g("a-hand"), bHand = g("b-hand");
        const prev = root.querySelector('[data-pr="prev"]').value.toUpperCase();
        let winner = prev;
        let reason = T.prReasons.prev;
        if (aFp !== bFp) { winner = aFp > bFp ? "A" : "B"; reason = T.prReasons.fp; }
        else if (aHp !== bHp) { winner = aHp > bHp ? "A" : "B"; reason = T.prReasons.hp; }
        else if (aHand !== bHand) { winner = aHand > bHand ? "A" : "B"; reason = T.prReasons.hand; }
        prResult.replaceChildren();
        const badge = document.createElement("div");
        badge.className = `v2-lab-result-head ${winner === "A" ? "is-win" : "is-accent"}`;
        const st = document.createElement("strong");
        st.textContent = T.priorityWin(winner, reason);
        badge.appendChild(st);
        prResult.appendChild(badge);
    }
    root.querySelectorAll("[data-pr]").forEach((el) => {
        el.addEventListener("input", renderPriority);
        el.addEventListener("change", renderPriority);
    });

    // --- Combo Calculator ---
    let comboCards = T.comboDefault.map((item) => ({ ...item }));
    const comboList = root.querySelector("[data-combo-list]");
    const comboResult = root.querySelector("[data-combo-result]");

    function renderCombo() {
        comboList.replaceChildren();
        let totalDmg = 0;
        let validCount = 0;
        let hasError = false;

        comboCards.forEach((card, idx) => {
            const step = idx + 1;
            const penalty = (step - 1) * 100;
            const finalDmg = card.dmg - penalty;
            const speedOk = step <= 2 || card.speed === comboCards[idx - 1].speed + 1;
            const dmgOk = finalDmg > 0;
            if (!speedOk || !dmgOk) hasError = true;
            else { totalDmg += finalDmg; validCount += 1; }

            const row = document.createElement("div");
            row.className = `v2-lab-combo-row ${speedOk && dmgOk ? "is-ok" : "is-bad"}`;

            const badge = document.createElement("span");
            badge.className = "v2-lab-combo-step";
            badge.textContent = `${step}`;

            const nameInput = document.createElement("input");
            nameInput.type = "text";
            nameInput.value = card.name;
            nameInput.setAttribute("aria-label", `${step} ${T.comboCard}`);
            nameInput.addEventListener("input", () => { comboCards[idx].name = nameInput.value; });

            const spdWrap = document.createElement("label");
            spdWrap.className = "v2-lab-mini-field";
            const spdLbl = document.createElement("small"); spdLbl.textContent = T.comboSpeed;
            const spdIn = document.createElement("input");
            spdIn.type = "number"; spdIn.min = "1"; spdIn.max = "15"; spdIn.value = String(card.speed);
            spdIn.addEventListener("input", () => { comboCards[idx].speed = Number(spdIn.value) || 1; renderCombo(); });
            spdWrap.append(spdLbl, spdIn);

            const dmgWrap = document.createElement("label");
            dmgWrap.className = "v2-lab-mini-field";
            const dmgLbl = document.createElement("small"); dmgLbl.textContent = T.comboDmg;
            const dmgIn = document.createElement("input");
            dmgIn.type = "number"; dmgIn.min = "0"; dmgIn.max = "3000"; dmgIn.step = "100"; dmgIn.value = String(card.dmg);
            dmgIn.addEventListener("input", () => { comboCards[idx].dmg = Number(dmgIn.value) || 0; renderCombo(); });
            dmgWrap.append(dmgLbl, dmgIn);

            const calc = document.createElement("div");
            calc.className = "v2-lab-combo-calc";
            const strong = document.createElement("strong");
            strong.textContent = `${card.dmg} - ${penalty} = ${finalDmg}`;
            const status = document.createElement("small");
            status.textContent = !speedOk ? T.comboBadSpeed(comboCards[idx - 1].speed + 1) : !dmgOk ? T.comboZeroDmg : T.comboOk;
            calc.append(strong, status);

            const delBtn = document.createElement("button");
            delBtn.type = "button";
            delBtn.className = "v2-lab-combo-del";
            delBtn.textContent = "×";
            delBtn.title = T.comboDel;
            delBtn.disabled = comboCards.length <= 1;
            delBtn.addEventListener("click", () => { comboCards.splice(idx, 1); renderCombo(); });

            row.append(badge, nameInput, spdWrap, dmgWrap, calc, delBtn);
            comboList.appendChild(row);
        });

        comboResult.replaceChildren();
        const head = document.createElement("div");
        head.className = `v2-lab-result-head ${hasError ? "is-loss" : "is-win"}`;
        const st = document.createElement("strong");
        st.textContent = T.comboTotal(validCount, totalDmg);
        head.appendChild(st);
        comboResult.appendChild(head);
        if (comboCards.length === 2) {
            const warn = document.createElement("p");
            warn.className = "v2-lab-result-desc";
            warn.textContent = T.comboPairWarn;
            comboResult.appendChild(warn);
        }
        const foot = document.createElement("p");
        foot.className = "v2-lab-footnote";
        foot.textContent = T.comboEndNote;
        comboResult.appendChild(foot);
    }

    root.querySelector("[data-combo-preset]").addEventListener("click", () => {
        comboCards = T.comboDefault.map((item) => ({ ...item }));
        renderCombo();
    });
    root.querySelector("[data-combo-add]").addEventListener("click", () => {
        const last = comboCards[comboCards.length - 1];
        comboCards.push({
            name: `${T.comboCard} ${comboCards.length + 1}`,
            speed: last ? last.speed + 1 : 6,
            dmg: 400,
        });
        renderCombo();
    });

    // --- Catch Checker ---
    const catchResult = root.querySelector("[data-catch-result]");
    function renderCatch() {
        const aFp = Number(root.querySelector('[data-catch="a-fp"]').value) || 0;
        const bFp = Number(root.querySelector('[data-catch="b-fp"]').value) || 0;
        const priority = root.querySelector('[data-catch="priority"]').value.toUpperCase();
        const hasEff = root.querySelector('[data-catch="effect"]').checked;
        const lines = [];
        let aCan = false, bCan = false;
        if (aFp > 0 && bFp === 0) { lines.push(T.catchPos("A", aFp)); aCan = true; }
        if (bFp > 0 && aFp === 0) { lines.push(T.catchPos("B", bFp)); bCan = true; }
        if (aFp === 0 && bFp < 0) { lines.push(T.catchNeg("A", Math.abs(bFp))); aCan = true; }
        if (bFp === 0 && aFp < 0) { lines.push(T.catchNeg("B", Math.abs(aFp))); bCan = true; }

        catchResult.replaceChildren();
        const head = document.createElement("div");
        head.className = `v2-lab-result-head ${aCan || bCan || hasEff ? "is-accent" : "is-neutral"}`;
        const st = document.createElement("strong");
        st.textContent = lines.length ? lines.join(" / ") : (hasEff ? T.catchEff : T.catchNone);
        head.appendChild(st);
        catchResult.appendChild(head);
        if (hasEff && lines.length) {
            const p = document.createElement("p"); p.className = "v2-lab-result-desc"; p.textContent = T.catchEff;
            catchResult.appendChild(p);
        }
        if (aCan && bCan) {
            const p = document.createElement("p"); p.className = "v2-lab-result-desc"; p.textContent = T.catchBoth(priority);
            catchResult.appendChild(p);
        }
        const foot = document.createElement("p"); foot.className = "v2-lab-footnote"; foot.textContent = T.catchOrder;
        catchResult.appendChild(foot);
    }
    root.querySelectorAll("[data-catch]").forEach((el) => {
        el.addEventListener("input", renderCatch);
        el.addEventListener("change", renderCatch);
    });

    // --- Defense Over Counter ---
    const doResult = root.querySelector("[data-do-result]");
    function renderDefenseOver() {
        let streak = 0;
        root.querySelectorAll("[data-do-round]").forEach((card) => {
            const bothDef = card.querySelector('[data-do="both-def"]').checked;
            const defEff = card.querySelector('[data-do="def-effect"]').checked;
            const otherChg = card.querySelector('[data-do="other-change"]').checked;
            const qualifies = bothDef && !defEff && !otherChg;
            const badge = card.querySelector("[data-do-badge]");
            badge.textContent = qualifies ? T.doPass : T.doReset;
            badge.className = `v2-lab-do-badge ${qualifies ? "is-on" : "is-off"}`;
            streak = qualifies ? streak + 1 : 0;
        });
        doResult.replaceChildren();
        const head = document.createElement("div");
        head.className = `v2-lab-result-head ${streak >= 3 ? "is-loss" : "is-neutral"}`;
        const st = document.createElement("strong");
        st.textContent = streak >= 3 ? T.doTriggered(streak) : T.doCount(streak);
        head.appendChild(st);
        doResult.appendChild(head);
    }
    root.querySelectorAll("[data-do]").forEach((el) => {
        el.addEventListener("change", renderDefenseOver);
    });

    const urlLab = new URLSearchParams(window.location.search).get("lab");
    activateTab(urlLab || root.dataset.initialTab || "battle");
    renderBattle();
    renderFp();
    renderPriority();
    renderCombo();
    renderCatch();
    renderDefenseOver();
})();
