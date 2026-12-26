(() => {
    const root = document.querySelector("[data-rulebook-search-root]");
    const input = document.querySelector("[data-rulebook-search]");
    const results = document.querySelector("[data-rulebook-search-results]");
    const dataNode = document.getElementById("rulebook-search-data");
    if (!root || !input || !results || !dataNode) return;

    let items = [];
    try {
        items = JSON.parse(dataNode.textContent || "[]");
    } catch (error) {
        items = [];
    }

    function clearResults() {
        root.classList.remove("has-results");
        results.replaceChildren();
    }

    function scoreItem(item, query, terms) {
        const title = `${item.number || ""} ${item.title || ""}`.toLocaleLowerCase();
        const ref = (item.reference_name || item.anchor || "").toLocaleLowerCase();
        const body = (item.text || "").toLocaleLowerCase();
        const hay = `${title} ${ref} ${body}`;
        if (!terms.every((term) => hay.includes(term))) return -1;
        let score = 0;
        if (title === query || (item.rule_number || "").toLocaleLowerCase() === query) score += 100;
        if (ref === query || ref.includes(query)) score += 60;
        if (title.includes(query)) score += 45;
        terms.forEach((term) => {
            if (title.includes(term)) score += 20;
            if (body.includes(term)) score += 5;
        });
        if (!item.is_clause) score += 4;
        return score;
    }

    function appendHighlighted(container, sourceText, terms) {
        const safeText = sourceText || "";
        if (!terms.length || !safeText) {
            container.textContent = safeText;
            return;
        }
        const escaped = terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
        const regex = new RegExp(`(${escaped.join("|")})`, "ig");
        let lastIndex = 0;
        let match;
        while ((match = regex.exec(safeText)) !== null) {
            if (match.index > lastIndex) {
                container.append(document.createTextNode(safeText.slice(lastIndex, match.index)));
            }
            const mark = document.createElement("mark");
            mark.textContent = match[0];
            container.append(mark);
            lastIndex = regex.lastIndex;
            if (!match[0].length) break;
        }
        if (lastIndex < safeText.length) {
            container.append(document.createTextNode(safeText.slice(lastIndex)));
        }
    }

    function buildResult(item, terms) {
        const link = document.createElement("a");
        link.className = "v2-rulebook-search-result";
        link.href = item.url || `#${item.anchor}`;

        const head = document.createElement("div");
        head.className = "v2-rule-search-result-head";
        if (item.book_title) {
            const bookBadge = document.createElement("span");
            bookBadge.className = `v2-rule-book-badge is-${item.book_slug || "default"}`;
            bookBadge.textContent = item.book_title;
            head.append(bookBadge);
        }
        const number = document.createElement("strong");
        appendHighlighted(number, item.number || item.title || item.anchor || "", terms);
        head.append(number);

        const text = document.createElement("span");
        const sourceText = item.text || "";
        const lower = sourceText.toLocaleLowerCase();
        const firstHit = terms.reduce((best, term) => {
            const idx = lower.indexOf(term);
            if (idx >= 0 && (best < 0 || idx < best)) return idx;
            return best;
        }, -1);
        const start = firstHit >= 0 ? Math.max(0, firstHit - 28) : 0;
        const rawSnippet = sourceText.slice(start, start + 148);
        const snippet = `${start > 0 ? "…" : ""}${rawSnippet}${start + 148 < sourceText.length ? "…" : ""}`;
        appendHighlighted(text, snippet, terms);

        link.append(head, text);
        link.addEventListener("click", () => {
            if (!root.hasAttribute("data-global-search")) {
                clearResults();
            }
        });
        return link;
    }

    function renderResults() {
        const query = input.value.trim().toLocaleLowerCase();
        if (query.length < 1) {
            clearResults();
            return;
        }
        const terms = query.split(/\s+/).filter(Boolean);
        const matched = items
            .map((item) => ({ item, score: scoreItem(item, query, terms) }))
            .filter((entry) => entry.score >= 0)
            .sort((a, b) => b.score - a.score)
            .slice(0, 24)
            .map((entry) => entry.item);

        results.replaceChildren();
        if (!matched.length) {
            const empty = document.createElement("p");
            empty.className = "v2-rulebook-search-empty";
            empty.textContent = root.dataset.emptyLabel || "검색 결과가 없습니다.";
            results.appendChild(empty);
            root.classList.add("has-results");
            return;
        }

        matched.forEach((item) => results.appendChild(buildResult(item, terms)));
        root.classList.add("has-results");
    }

    input.addEventListener("input", renderResults);
    input.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
            input.value = "";
            clearResults();
            input.blur();
        }
    });
    document.querySelectorAll("[data-search-chip]").forEach((chip) => {
        chip.addEventListener("click", () => {
            input.value = chip.dataset.searchChip || "";
            renderResults();
            input.focus();
        });
    });
    document.addEventListener("keydown", (event) => {
        if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
        const tag = (document.activeElement?.tagName || "").toLowerCase();
        if (tag === "input" || tag === "textarea" || tag === "select" || document.activeElement?.isContentEditable) return;
        event.preventDefault();
        input.focus();
        input.select();
    });
    document.addEventListener("click", (event) => {
        if (!root.contains(event.target)) {
            root.classList.remove("has-results");
        }
    });
    input.addEventListener("focus", () => {
        if (input.value.trim().length >= 1) renderResults();
    });
})();

(() => {
    document.querySelectorAll("[data-rule-inline-visual]").forEach((root) => {
        const tabs = Array.from(root.querySelectorAll("[data-rule-inline-visual-tab]"));
        const panels = Array.from(root.querySelectorAll("[data-rule-inline-visual-panel]"));
        if (!tabs.length || !panels.length) return;

        function activate(key) {
            tabs.forEach((tab) => {
                const active = tab.dataset.ruleInlineVisualTab === key;
                tab.classList.toggle("is-active", active);
                tab.setAttribute("aria-selected", active ? "true" : "false");
            });
            panels.forEach((panel) => {
                panel.hidden = panel.dataset.ruleInlineVisualPanel !== key;
            });
        }

        tabs.forEach((tab) => {
            tab.addEventListener("click", () => activate(tab.dataset.ruleInlineVisualTab));
        });
    });
})();

(() => {
    const page = document.querySelector("[data-rulebook-page]");
    if (!page) return;

    const toast = page.querySelector("[data-rule-toast]");
    let toastTimer = 0;
    function showToast(message) {
        if (!toast) return;
        toast.textContent = message;
        toast.hidden = false;
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => { toast.hidden = true; }, 1800);
    }

    // Reader vs Judge mode toggle
    const viewButtons = Array.from(page.querySelectorAll("[data-set-rule-view]"));
    const VIEW_KEY = "lumendb-rule-view";
    function applyView(mode) {
        const normalized = mode === "judge" ? "judge" : "reader";
        page.dataset.ruleView = normalized;
        viewButtons.forEach((btn) => {
            const active = btn.dataset.setRuleView === normalized;
            btn.classList.toggle("is-active", active);
            btn.setAttribute("aria-pressed", active ? "true" : "false");
        });
    }
    if (viewButtons.length) {
        try {
            applyView(localStorage.getItem(VIEW_KEY) || "reader");
        } catch (error) {
            applyView("reader");
        }
        viewButtons.forEach((btn) => {
            btn.addEventListener("click", () => {
                const mode = btn.dataset.setRuleView;
                applyView(mode);
                try { localStorage.setItem(VIEW_KEY, mode); } catch (error) {}
            });
        });
    }

    // Inline Rule Lab drawer
    const labWrap = page.querySelector("[data-inline-lab-wrap]");
    const labToggle = page.querySelector("[data-toggle-inline-lab]");
    if (labWrap && labToggle) {
        labToggle.addEventListener("click", () => {
            const open = labWrap.hidden;
            labWrap.hidden = !open;
            labToggle.classList.toggle("is-active", open);
            if (open) labWrap.scrollIntoView({ behavior: "smooth", block: "nearest" });
        });
    }

    // Deep-link copy buttons
    const copiedMessage = document.documentElement.lang === "en"
        ? "Link copied"
        : document.documentElement.lang === "ja"
            ? "リンクをコピーしました"
            : "링크를 복사했습니다";
    page.querySelectorAll("[data-copy-rule-link]").forEach((btn) => {
        btn.addEventListener("click", async () => {
            const hash = btn.dataset.copyRuleLink || "";
            const url = `${window.location.origin}${window.location.pathname}${hash}`;
            try {
                await navigator.clipboard.writeText(url);
                showToast(copiedMessage);
            } catch (error) {
                window.location.hash = hash;
                showToast(hash);
            }
            const original = btn.innerHTML;
            btn.classList.add("is-copied");
            btn.textContent = "✓";
            setTimeout(() => {
                btn.classList.remove("is-copied");
                btn.innerHTML = original;
            }, 1200);
        });
    });

    // Interactive checklist persistence
    const CHECK_STORAGE = "lumendb-rule-checks-v1";
    let savedChecks = {};
    try {
        savedChecks = JSON.parse(localStorage.getItem(CHECK_STORAGE) || "{}") || {};
    } catch (error) {
        savedChecks = {};
    }
    const checkboxes = Array.from(page.querySelectorAll("[data-rule-check]"));
    checkboxes.forEach((box) => {
        const key = box.dataset.ruleCheck;
        if (savedChecks[key] === true) box.checked = true;
        box.addEventListener("change", () => {
            if (box.checked) savedChecks[key] = true;
            else delete savedChecks[key];
            try { localStorage.setItem(CHECK_STORAGE, JSON.stringify(savedChecks)); } catch (error) {}
        });
    });
    const resetBtn = page.querySelector("[data-reset-checklists]");
    if (resetBtn) {
        resetBtn.addEventListener("click", () => {
            checkboxes.forEach((box) => {
                box.checked = false;
                delete savedChecks[box.dataset.ruleCheck];
            });
            try { localStorage.setItem(CHECK_STORAGE, JSON.stringify(savedChecks)); } catch (error) {}
        });
    }

    // Mobile TOC drawer & TOC filter
    const toc = page.querySelector("[data-rule-toc]");
    const tocOpenBtn = page.querySelector("[data-toggle-mobile-toc]");
    const tocCloseBtn = page.querySelector("[data-close-mobile-toc]");
    const tocFilter = page.querySelector("[data-toc-filter]");
    const tocLinks = toc ? Array.from(toc.querySelectorAll("[data-toc-link]")) : [];

    function setTocOpen(open) {
        if (!toc) return;
        toc.classList.toggle("is-open", open);
        if (tocOpenBtn) tocOpenBtn.setAttribute("aria-expanded", open ? "true" : "false");
    }
    if (tocOpenBtn) tocOpenBtn.addEventListener("click", () => setTocOpen(!toc.classList.contains("is-open")));
    if (tocCloseBtn) tocCloseBtn.addEventListener("click", () => setTocOpen(false));
    tocLinks.forEach((link) => {
        link.addEventListener("click", () => setTocOpen(false));
    });
    if (tocFilter) {
        tocFilter.addEventListener("input", () => {
            const q = tocFilter.value.trim().toLocaleLowerCase();
            tocLinks.forEach((link) => {
                link.hidden = Boolean(q) && !link.textContent.toLocaleLowerCase().includes(q);
            });
        });
    }

    // Reading progress bar & Back to top
    const progressBar = document.querySelector("[data-rule-progress]");
    const topBtn = page.querySelector("[data-rule-top]");
    const contentArticle = page.querySelector("[data-rule-content]");
    function updateScrollUI() {
        const scrollTop = window.scrollY || document.documentElement.scrollTop || 0;
        if (topBtn) topBtn.hidden = scrollTop < 520;
        if (progressBar && contentArticle) {
            const maxScroll = Math.max(1, contentArticle.offsetTop + contentArticle.offsetHeight - window.innerHeight * 0.75);
            const pct = Math.min(100, Math.max(0, (scrollTop / maxScroll) * 100));
            progressBar.style.width = `${pct}%`;
        }
    }
    window.addEventListener("scroll", updateScrollUI, { passive: true });
    updateScrollUI();
    if (topBtn) {
        topBtn.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
    }

    // TOC active scroll-spy
    if ("IntersectionObserver" in window && tocLinks.length) {
        const linkByAnchor = new Map(tocLinks.map((link) => [link.dataset.tocLink, link]));
        let activeAnchor = "";
        const sections = tocLinks
            .map((link) => document.getElementById(link.dataset.tocLink))
            .filter(Boolean);
        const observer = new IntersectionObserver((entries) => {
            const visible = entries.filter((entry) => entry.isIntersecting);
            if (!visible.length) return;
            visible.sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
            const id = visible[0].target.id;
            if (id && id !== activeAnchor) {
                activeAnchor = id;
                tocLinks.forEach((link) => link.classList.remove("is-active"));
                const activeLink = linkByAnchor.get(id);
                if (activeLink) activeLink.classList.add("is-active");
            }
        }, { rootMargin: "-90px 0px -65% 0px", threshold: 0 });
        sections.forEach((sec) => observer.observe(sec));
    }

    // Pulse highlight on targeted rule
    function pulseHashTarget() {
        const id = decodeURIComponent((window.location.hash || "").slice(1));
        if (!id) return;
        const target = document.getElementById(id);
        const section = target?.closest?.(".v2-rule-section") || target?.nextElementSibling?.closest?.(".v2-rule-section") || (target?.classList?.contains("v2-rule-anchor-alias") ? target.nextElementSibling : null);
        if (section && section.classList.contains("v2-rule-section")) {
            section.classList.remove("is-targeted");
            void section.offsetWidth;
            section.classList.add("is-targeted");
        }
    }
    window.addEventListener("hashchange", pulseHashTarget);
    pulseHashTarget();
})();
