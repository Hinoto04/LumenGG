(() => {
    // Language tab switching
    document.querySelectorAll("[data-rule-language-tab]").forEach((button) => {
        button.addEventListener("click", () => {
            const root = button.closest("[data-rule-language-editor]");
            if (!root) return;
            root.querySelectorAll("[data-rule-language-tab]").forEach((item) => {
                item.classList.toggle("is-active", item === button);
            });
            root.querySelectorAll("[data-rule-language-panel]").forEach((panel) => {
                panel.hidden = panel.dataset.ruleLanguagePanel !== button.dataset.ruleLanguageTab;
            });
        });
    });

    // Searchable chip picker for reference_targets JSON field
    const targetsInput = document.querySelector("[data-ref-targets-input]");
    const picker = document.querySelector("[data-ref-picker]");
    const dataNode = document.getElementById("rule-picker-data");
    let catalog = [];
    if (dataNode) {
        try { catalog = JSON.parse(dataNode.textContent || "[]"); } catch (e) { catalog = []; }
    }
    const labelByRef = new Map(catalog.map((item) => [item.ref, item]));

    if (targetsInput && picker) {
        const chipsBox = picker.querySelector("[data-ref-chips]");
        const searchInput = picker.querySelector("[data-ref-search]");
        const suggestionsBox = picker.querySelector("[data-ref-suggestions]");

        function parseRefs() {
            try {
                const parsed = JSON.parse(targetsInput.value || "[]");
                return Array.isArray(parsed) ? parsed.filter((x) => typeof x === "string" && x.trim()) : [];
            } catch (error) {
                return [];
            }
        }

        function writeRefs(refs) {
            targetsInput.value = JSON.stringify(refs, null, 0);
            renderChips(refs);
        }

        function renderChips(refs) {
            chipsBox.replaceChildren();
            if (!refs.length) {
                const empty = document.createElement("small");
                empty.style.color = "var(--v2-faint)";
                empty.textContent = "연결된 참조 규칙이 없습니다. 아래에서 검색해 추가하세요.";
                chipsBox.appendChild(empty);
                return;
            }
            refs.forEach((ref) => {
                const chip = document.createElement("span");
                chip.className = "v2-rule-ref-chip";
                const info = labelByRef.get(ref);
                const label = document.createElement("span");
                label.textContent = info ? `${info.label} (${ref})` : ref;
                const btn = document.createElement("button");
                btn.type = "button";
                btn.textContent = "×";
                btn.setAttribute("aria-label", `${ref} 제거`);
                btn.addEventListener("click", () => {
                    writeRefs(parseRefs().filter((item) => item !== ref));
                });
                chip.append(label, btn);
                chipsBox.appendChild(chip);
            });
        }

        function renderSuggestions() {
            const q = searchInput.value.trim().toLocaleLowerCase();
            suggestionsBox.replaceChildren();
            if (!q) { suggestionsBox.hidden = true; return; }
            const current = new Set(parseRefs());
            const matched = catalog
                .filter((item) => !current.has(item.ref) && `${item.label} ${item.ref} ${item.book}`.toLocaleLowerCase().includes(q))
                .slice(0, 25);
            if (!matched.length) {
                suggestionsBox.hidden = true;
                return;
            }
            matched.forEach((item) => {
                const btn = document.createElement("button");
                btn.type = "button";
                const text = document.createElement("span");
                text.textContent = `[${item.book}] ${item.label}`;
                const code = document.createElement("code");
                code.textContent = item.ref;
                btn.append(text, code);
                btn.addEventListener("click", () => {
                    const next = parseRefs();
                    if (!next.includes(item.ref)) next.push(item.ref);
                    writeRefs(next);
                    searchInput.value = "";
                    suggestionsBox.hidden = true;
                });
                suggestionsBox.appendChild(btn);
            });
            suggestionsBox.hidden = false;
        }

        renderChips(parseRefs());
        targetsInput.addEventListener("input", () => renderChips(parseRefs()));
        searchInput.addEventListener("input", renderSuggestions);
    }

    // Callout snippet inserter & live preview (works with Summernote & plain textarea)
    function getEditorTextarea(lang) {
        return document.querySelector(`[data-rule-language-panel="${lang}"] textarea[name$="-content"]`);
    }

    document.querySelectorAll("[data-insert-callout]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const kind = btn.dataset.insertCallout;
            const lang = btn.dataset.lang;
            const snippet = `<blockquote><p>[!${kind}] 내용을 여기에 입력하세요.</p></blockquote>`;
            const textarea = getEditorTextarea(lang);
            if (!textarea) return;
            if (window.jQuery && window.jQuery(textarea).next(".note-editor").length) {
                window.jQuery(textarea).summernote("pasteHTML", snippet);
            } else {
                textarea.value = `${textarea.value}\n${snippet}`;
            }
        });
    });

    document.querySelectorAll("[data-toggle-preview]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const lang = btn.dataset.togglePreview;
            const panel = document.querySelector(`[data-rule-language-panel="${lang}"]`);
            const box = panel?.querySelector(`[data-preview-box="${lang}"]`);
            if (!panel || !box) return;
            const nextOpen = box.hidden;
            if (nextOpen) {
                const textarea = getEditorTextarea(lang);
                const summary = panel.querySelector('textarea[name$="-plain_summary"]')?.value.trim() || "";
                const rawHtml = (window.jQuery && textarea && window.jQuery(textarea).next(".note-editor").length)
                    ? window.jQuery(textarea).summernote("code")
                    : (textarea?.value || "");
                box.replaceChildren();
                if (summary) {
                    const sumBox = document.createElement("div");
                    sumBox.className = "v2-rule-plain-summary";
                    const st = document.createElement("strong");
                    st.textContent = "쉽게 말하면";
                    const p = document.createElement("p");
                    p.textContent = summary;
                    sumBox.append(st, p);
                    box.appendChild(sumBox);
                }
                const body = document.createElement("div");
                body.innerHTML = rawHtml;
                box.appendChild(body);
            }
            box.hidden = !nextOpen;
            btn.classList.toggle("is-active", nextOpen);
        });
    });
})();
