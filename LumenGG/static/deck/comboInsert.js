// 덱 설명에 콤보 루트를 넣는다. 글은 서버(battlelog/combo_export.py)가 만들고, 여기서는 골라서 넣기만 한다.
(function () {
    const button = document.querySelector("[data-combo-insert]");
    const dialog = document.getElementById("comboInsertDialog");
    const field = document.getElementById("id_description");
    if (!button || !dialog || !field) return;

    const list = dialog.querySelector("[data-combo-list]");
    const status = dialog.querySelector("[data-combo-status]");
    const search = dialog.querySelector("[data-combo-search]");
    const mine = dialog.querySelector("[data-combo-mine]");
    const submit = dialog.querySelector("[data-combo-submit]");
    const text = dialog.dataset;
    const picked = new Set();
    let anchor = null;
    let request = 0;

    const editor = () => (window.jQuery && jQuery.fn.summernote && jQuery(field).data("summernote")
        ? field.parentElement.querySelector(".note-editable") : null);

    async function getJson(url) {
        const response = await fetch(url, { credentials: "same-origin" });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || text.failed);
        return data;
    }

    function row(route) {
        const label = document.createElement("label");
        label.className = "combo-insert-row";
        const box = document.createElement("input");
        box.type = "checkbox";
        box.checked = picked.has(route.id);
        box.addEventListener("change", () => {
            if (box.checked) picked.add(route.id);
            else picked.delete(route.id);
            submit.disabled = !picked.size;
        });
        const body = document.createElement("span");
        const name = document.createElement("strong");
        name.textContent = route.name;
        const meta = document.createElement("small");
        meta.textContent = [route.character.name, `${text.damage} ${route.damage_estimated ? text.about : ""}${route.damage}`, route.author,
            route.visibility === "private" ? text.private : ""].filter(Boolean).join(" · ");
        const line = document.createElement("small");
        line.textContent = route.route.filter((step) => step.kind !== "effect").map((step) => step.name).join(" → ");
        body.append(name, meta, line);
        label.append(box, body);
        return label;
    }

    async function load() {
        const current = ++request;
        const params = new URLSearchParams();
        const character = document.querySelector('#submitForm input[name="char"]:checked');
        if (character) params.set("character", character.value);
        if (search.value.trim()) params.set("q", search.value.trim());
        if (mine.checked) params.set("mine", "1");
        status.textContent = text.loading;
        try {
            const data = await getJson(`${text.routesUrl}?${params}`);
            if (current !== request) return;
            list.replaceChildren(...data.routes.map(row));
            status.textContent = data.routes.length ? "" : text.empty;
        } catch (error) {
            if (current !== request) return;
            list.replaceChildren();
            status.textContent = error.message;
        }
    }

    // 버튼을 눌러도 편집기의 커서가 풀리지 않게 하고, 커서가 있던 문단을 기억한다.
    button.addEventListener("mousedown", (event) => event.preventDefault());
    button.addEventListener("click", () => {
        const area = editor();
        let node = area && window.getSelection().anchorNode;
        if (!area || !node || node === area || !area.contains(node)) node = null;
        while (node && node.parentNode !== area) node = node.parentNode;
        anchor = node;
        picked.clear();
        submit.disabled = true;
        dialog.showModal();
        load();
    });

    let timer = 0;
    search.addEventListener("input", () => {
        clearTimeout(timer);
        timer = setTimeout(load, 250);
    });
    // 덱 저장 양식 밖이지만, 검색칸의 Enter가 대화상자를 닫지 않게 한다.
    search.addEventListener("keydown", (event) => {
        if (event.key === "Enter") event.preventDefault();
    });
    mine.addEventListener("change", load);
    dialog.querySelectorAll("[data-combo-close]").forEach((item) => item.addEventListener("click", () => dialog.close()));
    dialog.addEventListener("click", (event) => {
        if (event.target === dialog) dialog.close();
    });

    function insert(html) {
        const area = editor();
        if (!area) {
            // 모바일 편집기는 HTML을 그대로 적는 칸이다.
            field.value = [field.value.trimEnd(), html].filter(Boolean).join("\n") + "\n";
            field.dispatchEvent(new Event("input", { bubbles: true }));
            return;
        }
        const holder = document.createElement("template");
        // 뒤에 이어 쓸 빈 문단을 하나 둔다.
        holder.innerHTML = html + "<p><br></p>";
        if (jQuery(field).summernote("isEmpty")) area.replaceChildren(holder.content);
        else if (anchor && anchor.parentNode === area) anchor.after(holder.content);
        else area.append(holder.content);
        jQuery(field).summernote("code", area.innerHTML);
        const panel = document.getElementById("DescriptionInput");
        if (panel && panel.classList.contains("is-hidden") && window.ToggleDesc) window.ToggleDesc();
    }

    submit.addEventListener("click", async () => {
        const params = new URLSearchParams({ ids: [...picked].join(",") });
        dialog.querySelectorAll("[data-combo-option]").forEach((box) => {
            if (!box.checked) params.set(box.dataset.comboOption, "0");
        });
        submit.disabled = true;
        status.textContent = text.loading;
        try {
            const data = await getJson(`${text.exportUrl}?${params}`);
            insert(data.html);
            dialog.close();
        } catch (error) {
            status.textContent = error.message;
        } finally {
            submit.disabled = !picked.size;
        }
    });
})();
