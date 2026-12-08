(() => {
    const cardImage = document.getElementById("v2CardImage");
    const openButton = document.querySelector("[data-card-edition-open]");
    const modal = document.getElementById("cardEditionModal");
    const backdrop = document.querySelector(".v2-card-edition-backdrop");
    const editionOptions = Array.from(document.querySelectorAll("[data-card-edition-option]"));
    const releaseOptions = Array.from(document.querySelectorAll("[data-card-release-option]"));
    if (!cardImage) return;

    let lastFocused = null;

    function imageKey(value) {
        try {
            return new URL(value || "", document.baseURI).href;
        } catch (error) {
            return value || "";
        }
    }

    function updateSelection(option) {
        const selectedImage = imageKey(option?.dataset.image);
        const selectedCode = option?.dataset.code || "";
        const selectedEdition = option?.matches("[data-card-edition-option]")
            ? option
            : editionOptions.find((candidate) => (
                candidate.dataset.code === selectedCode
                && imageKey(candidate.dataset.image) === selectedImage
            )) || editionOptions.find((candidate) => (
                // 같은 이미지의 판본은 하나로 합쳐져 다른 코드로 표시될 수 있다.
                imageKey(candidate.dataset.image) === selectedImage
            ));

        editionOptions.forEach((option) => {
            const selected = option === selectedEdition;
            option.classList.toggle("is-selected", selected);
            option.setAttribute("aria-pressed", selected ? "true" : "false");
        });
        releaseOptions.forEach((option) => {
            const selected = option.dataset.code === selectedCode;
            option.classList.toggle("is-selected", selected);
            option.setAttribute("aria-pressed", selected ? "true" : "false");
        });

        const labelNode = openButton?.querySelector("[data-card-edition-label]");
        if (labelNode && option?.dataset.label) {
            labelNode.textContent = option.dataset.label;
        }
    }

    function selectEdition(option) {
        const image = option.dataset.image || "";
        if (!image) return;
        cardImage.classList.add("is-switching");
        const settleImage = () => {
            cardImage.classList.remove("is-switching");
        };
        cardImage.addEventListener("load", settleImage, { once: true });
        cardImage.addEventListener("error", settleImage, { once: true });
        cardImage.src = image;
        updateSelection(option);
    }

    function openModal() {
        if (!modal || !backdrop) return;
        lastFocused = document.activeElement;
        modal.hidden = false;
        backdrop.hidden = false;
        document.body.classList.add("v2-card-edition-open");
        const selected = modal.querySelector(".v2-card-edition-option.is-selected");
        (selected || modal.querySelector("[data-card-edition-option]") || modal).focus();
    }

    function closeModal() {
        if (!modal || !backdrop) return;
        modal.hidden = true;
        backdrop.hidden = true;
        document.body.classList.remove("v2-card-edition-open");
        if (lastFocused instanceof HTMLElement) lastFocused.focus();
    }

    openButton?.addEventListener("click", openModal);
    document.querySelectorAll("[data-card-edition-close]").forEach((button) => {
        button.addEventListener("click", closeModal);
    });
    editionOptions.forEach((option) => {
        option.addEventListener("click", () => {
            selectEdition(option);
            closeModal();
        });
    });
    releaseOptions.forEach((option) => {
        option.addEventListener("click", () => selectEdition(option));
    });
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && modal && !modal.hidden) closeModal();
    });

    const initialEdition = editionOptions.find((option) => option.classList.contains("is-selected"));
    if (initialEdition) updateSelection(initialEdition);
})();

// 카드 상세의 영역 접기와 목차
(() => {
    const STORAGE_PREFIX = "lumen.cardDetail.fold.";
    const folds = Array.from(document.querySelectorAll("details.v2-fold[data-fold-key]"));
    const toc = document.querySelector("[data-detail-toc]");
    const tocPanel = toc?.querySelector("[data-detail-toc-panel]");
    const tocToggle = toc?.querySelector("[data-detail-toc-toggle]");

    function readStored(key) {
        try {
            return window.localStorage.getItem(STORAGE_PREFIX + key);
        } catch (error) {
            return null;
        }
    }

    function writeStored(key, isOpen) {
        try {
            // 기본은 펼침이므로 접힌 영역만 기억한다.
            if (isOpen) window.localStorage.removeItem(STORAGE_PREFIX + key);
            else window.localStorage.setItem(STORAGE_PREFIX + key, "closed");
        } catch (error) {
            // 저장소를 쓸 수 없으면 이번 화면에서만 상태를 유지한다.
        }
    }

    folds.forEach((fold) => {
        const key = fold.dataset.foldKey;
        if (readStored(key) === "closed") fold.open = false;
        fold.addEventListener("toggle", () => writeStored(key, fold.open));
    });

    function setAllFolds(isOpen) {
        folds.forEach((fold) => {
            fold.open = isOpen;
        });
    }

    function revealTarget(target) {
        // 목차로 이동할 때 대상과 그 상위 영역이 접혀 있으면 펼친다.
        let node = target;
        while (node) {
            if (node instanceof HTMLDetailsElement) node.open = true;
            node = node.parentElement;
        }
    }

    if (!toc || !tocPanel || !tocToggle) return;

    function setTocOpen(isOpen) {
        tocPanel.hidden = !isOpen;
        tocToggle.setAttribute("aria-expanded", isOpen ? "true" : "false");
        toc.classList.toggle("is-open", isOpen);
    }

    tocToggle.addEventListener("click", () => setTocOpen(tocPanel.hidden));

    toc.querySelectorAll("[data-detail-toc-link]").forEach((link) => {
        link.addEventListener("click", (event) => {
            const target = document.getElementById((link.getAttribute("href") || "").slice(1));
            if (!target) return;
            event.preventDefault();
            revealTarget(target);
            setTocOpen(false);
            target.scrollIntoView({ behavior: "smooth", block: "start" });
            history.replaceState(null, "", `#${target.id}`);
        });
    });

    toc.querySelectorAll("[data-detail-fold-all]").forEach((button) => {
        button.addEventListener("click", () => setAllFolds(button.dataset.detailFoldAll === "open"));
    });

    toc.querySelector("[data-detail-toc-top]")?.addEventListener("click", () => {
        setTocOpen(false);
        window.scrollTo({ top: 0, behavior: "smooth" });
    });

    document.addEventListener("click", (event) => {
        if (!tocPanel.hidden && !toc.contains(event.target)) setTocOpen(false);
    });
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && !tocPanel.hidden) {
            setTocOpen(false);
            tocToggle.focus();
        }
    });

    // 주소에 영역 해시가 있으면 그 영역을 펼쳐 보여준다.
    if (window.location.hash) {
        const target = document.getElementById(decodeURIComponent(window.location.hash.slice(1)));
        if (target && toc.querySelector(`[href="#${target.id}"]`)) {
            revealTarget(target);
            target.scrollIntoView({ block: "start" });
        }
    }
})();
