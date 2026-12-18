/* AB치킨D컷 편집기 — AI 쇼츠 화면 (abchickend.com · abchickendblog.com 같은 파일)
 *
 * 자동으로 만든 쇼츠의 대본을 장면 카드로 띄운다. 장면 말(=목소리·자막), 이름표, 강조어, 사진, 순서,
 * 위 제목 2줄, 유튜브 제목·설명·해시태그를 고치고 → '영상 다시 만들기'(서버가 1~3분) → '공개하기'.
 * 말 속 " / " 는 자막이 바뀌는 자리다(목소리에는 들어가지 않는다).
 */
(function () {
    "use strict";

    const root = document.getElementById("shortsEditor");
    const dataEl = document.getElementById("shorts-editor-data");
    if (!root || !dataEl) return;

    const data = JSON.parse(dataEl.textContent || "{}");
    const urls = data.urls || {};
    const limits = Object.assign({ scenes: 12, narration: 120, label: 10, emphasis: 12, headline: 14 }, data.limits || {});
    const plan = data.plan || {};
    const BARE = /[\s.,!?·…'"“”‘’~:;\-]/;

    const $ = (id) => document.getElementById(id);
    const el = (tag, cls, text) => {
        const node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text !== undefined && text !== null) node.textContent = text;
        return node;
    };

    function norm(text) {
        return String(text || "").replace(/\s*\/\s*/g, " ").replace(/\s+/g, " ").trim();
    }

    function bareLength(text) {
        return Array.from(String(text || "")).filter((c) => !BARE.test(c)).length;
    }

    // 자막 조각을 말 안의 " / " 로 보여 준다(문장부호·띄어쓰기는 말 그대로 둔다).
    function withBreaks(narration, captions) {
        const pieces = (captions || []).filter(Boolean);
        if (pieces.length < 2) return narration || "";
        const counts = pieces.map(bareLength);
        const chars = Array.from(narration || "");
        let out = "";
        let piece = 0;
        let seen = 0;
        for (let i = 0; i < chars.length; i++) {
            out += chars[i];
            if (!BARE.test(chars[i])) seen++;
            if (piece < counts.length - 1 && seen >= counts[piece] && counts[piece] > 0) {
                while (i + 1 < chars.length && /[.,!?·…'"”’~:;]/.test(chars[i + 1])) out += chars[++i];
                while (i + 1 < chars.length && /\s/.test(chars[i + 1])) i++;
                out += " / ";
                piece++;
                seen = 0;
            }
        }
        return out.replace(/\s*\/\s*$/, "");
    }

    function captionsOf(text) {
        if (!/\//.test(text)) return [];
        return String(text).split("/").map((part) => part.replace(/\s+/g, " ").trim()).filter(Boolean);
    }

    const voiced = new Set((plan.voiced || []).map(norm));
    const state = {
        headline: [(plan.headline || [])[0] || "", (plan.headline || [])[1] || ""],
        highlight: plan.highlight || "",
        pictures: (plan.pictures || []).map((p) => Object.assign({}, p)),
        scenes: (plan.scenes || []).map((s) => ({
            text: withBreaks(s.narration || "", s.captions),
            label: s.label || "",
            emphasis: s.emphasis || "",
            picture: Number.isInteger(s.picture) ? s.picture : -1,
            duration: Number(s.duration) || 0,
            original: norm(s.narration),
        })),
        youtube: {
            title: (plan.youtube || {}).title || "",
            description: (plan.youtube || {}).description || "",
            hashtags: ((plan.youtube || {}).hashtags || []).join(" "),
        },
    };

    let dirty = false;
    let busy = false;
    let pickerFor = null;
    let pollTimer = null;
    let status = data.status || "none";

    // ------------------------------------------------------------ 공용

    function csrf() {
        const input = root.querySelector("input[name=csrfmiddlewaretoken]");
        if (input && input.value) return input.value;
        const match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
        return match ? decodeURIComponent(match[1]) : "";
    }

    async function send(url, body, isForm) {
        const options = { method: "POST", headers: { "X-CSRFToken": csrf() }, credentials: "same-origin" };
        if (isForm) {
            options.body = body;
        } else {
            options.headers["Content-Type"] = "application/json";
            options.body = JSON.stringify(body || {});
        }
        let res;
        try {
            res = await fetch(url, options);
        } catch (error) {
            return { ok: false, error: "서버에 닿지 못했어요. 인터넷 연결을 확인해 주세요." };
        }
        try {
            return await res.json();
        } catch (error) {
            return { ok: false, error: `서버 오류(${res.status})예요. 잠시 뒤 다시 눌러 주세요.` };
        }
    }

    function setStatus(kind, text, extra) {
        const box = $("seStatus");
        if (!box) return;
        box.dataset.kind = kind || "";
        box.textContent = "";
        if (!text) return;
        if (kind === "busy") box.appendChild(el("span", "se-spin"));
        box.appendChild(el("span", "", text));
        if (extra) box.appendChild(extra);
    }

    function markDirty() {
        dirty = true;
        const save = $("seSaveBtn");
        if (save) save.textContent = "임시 저장 •";
        renderTotals();
    }

    function picture(index) {
        return index >= 0 && index < state.pictures.length ? state.pictures[index] : null;
    }

    function estimate(scene) {
        const text = norm(scene.text);
        if (scene.duration && text === scene.original && voiced.has(text)) return scene.duration;
        return Math.max(1.6, bareLength(text) / 7.4 + 0.45);
    }

    // ------------------------------------------------------------ 위 제목

    function bindHeadline() {
        ["seHeadline1", "seHeadline2", "seHighlight"].forEach((id, index) => {
            const input = $(id);
            if (!input) return;
            input.value = index < 2 ? state.headline[index] : state.highlight;
            input.addEventListener("input", () => {
                if (index < 2) state.headline[index] = input.value;
                else state.highlight = input.value;
                markDirty();
                checkHeadline();
            });
        });
        checkHeadline();
    }

    function checkHeadline() {
        const note = $("seHeadlineNote");
        if (!note) return;
        const lines = state.headline.filter((line) => line.trim());
        const long = state.headline.some((line) => line.trim().length > limits.headline);
        const mark = state.highlight.trim();
        let text = "";
        if (!lines.length) text = "비워 두면 글 제목으로 채워요.";
        else if (long) text = `한 줄이 ${limits.headline}자를 넘으면 뒤가 잘려요.`;
        else if (mark && !lines.some((line) => line.includes(mark))) text = "노란 강조어는 제목 안에 있는 말이어야 색이 바뀌어요.";
        note.textContent = text;
    }

    // ------------------------------------------------------------ 장면

    function renderScenes() {
        const list = $("seScenes");
        if (!list) return;
        list.textContent = "";
        if (!state.scenes.length) {
            const empty = el("div", "se-empty");
            empty.appendChild(el("strong", "", "아직 대본이 없어요."));
            empty.appendChild(el("p", "", "위의 'AI로 쇼츠 만들기'를 누르면 글을 읽고 대본·AI 목소리·자막·영상을 만들어 여기에 띄워요."));
            list.appendChild(empty);
        }
        state.scenes.forEach((scene, index) => list.appendChild(sceneCard(scene, index)));
        const add = $("seAddScene");
        if (add) add.disabled = state.scenes.length >= limits.scenes;
        renderTotals();
    }

    function sceneCard(scene, index) {
        const card = el("article", "se-scene");
        card.dataset.index = String(index);

        const head = el("div", "se-scene-head");
        head.appendChild(el("span", "se-scene-no", String(index + 1).padStart(2, "0")));

        const label = el("input", "se-input se-label");
        label.type = "text";
        label.maxLength = limits.label;
        label.placeholder = "이름표(예: 체크포인트)";
        label.value = scene.label;
        label.setAttribute("aria-label", `${index + 1}번 장면 이름표`);
        label.addEventListener("input", () => { scene.label = label.value; markDirty(); });
        head.appendChild(label);

        const tools = el("div", "se-scene-tools");
        [["↑", "위로", -1], ["↓", "아래로", 1]].forEach(([mark, name, step]) => {
            const btn = el("button", "se-icon", mark);
            btn.type = "button";
            btn.title = name;
            btn.setAttribute("aria-label", `${index + 1}번 장면 ${name}`);
            btn.disabled = index + step < 0 || index + step >= state.scenes.length;
            btn.addEventListener("click", () => moveScene(index, step));
            tools.appendChild(btn);
        });
        const del = el("button", "se-icon se-del", "✕");
        del.type = "button";
        del.title = "장면 빼기";
        del.setAttribute("aria-label", `${index + 1}번 장면 빼기`);
        del.addEventListener("click", () => removeScene(index));
        tools.appendChild(del);
        head.appendChild(tools);
        card.appendChild(head);

        const body = el("div", "se-scene-body");
        const thumb = el("button", "se-thumb");
        thumb.type = "button";
        thumb.title = "사진 바꾸기";
        const pic = picture(scene.picture);
        if (pic && pic.url) {
            const img = el("img");
            img.src = pic.url;
            img.alt = pic.caption || "장면 사진";
            img.loading = "lazy";
            thumb.appendChild(img);
        } else {
            thumb.classList.add("se-thumb-card");
            thumb.appendChild(el("span", "", "글자 카드"));
        }
        thumb.appendChild(el("em", "", "바꾸기"));
        thumb.addEventListener("click", () => openPicker(index));
        body.appendChild(thumb);

        const right = el("div", "se-scene-text");
        const area = el("textarea", "se-textarea");
        area.rows = 3;
        area.value = scene.text;
        area.placeholder = "이 장면에서 AI 목소리가 읽고 자막으로 나올 말";
        area.setAttribute("aria-label", `${index + 1}번 장면 말`);
        right.appendChild(area);

        const emph = el("input", "se-input se-emph");
        emph.type = "text";
        emph.maxLength = limits.emphasis;
        emph.placeholder = "노란 강조어(말 안에 있는 낱말)";
        emph.value = scene.emphasis;
        emph.setAttribute("aria-label", `${index + 1}번 장면 강조어`);
        right.appendChild(emph);

        const meta = el("div", "se-scene-meta");
        right.appendChild(meta);
        body.appendChild(right);
        card.appendChild(body);

        const refresh = () => {
            meta.textContent = "";
            const text = norm(scene.text);
            const count = text.length;
            meta.appendChild(el("span", count > limits.narration ? "se-bad" : "", `${count}/${limits.narration}자`));
            meta.appendChild(el("span", "", `약 ${estimate(scene).toFixed(1)}초`));
            if (text && voiced.has(text)) meta.appendChild(el("span", "se-ok", "목소리 그대로"));
            else if (text) meta.appendChild(el("span", "se-new", "새 목소리"));
            const pieces = captionsOf(scene.text);
            if (pieces.some((part) => part.length > 24)) meta.appendChild(el("span", "se-warn", "자막 한 조각이 길어 자동으로 나눠요"));
            if (scene.emphasis.trim() && !text.includes(scene.emphasis.trim())) meta.appendChild(el("span", "se-warn", "강조어가 말에 없어요"));
        };
        area.addEventListener("input", () => { scene.text = area.value; markDirty(); refresh(); });
        emph.addEventListener("input", () => { scene.emphasis = emph.value; markDirty(); refresh(); });
        refresh();
        return card;
    }

    function moveScene(index, step) {
        const target = index + step;
        if (target < 0 || target >= state.scenes.length) return;
        const [scene] = state.scenes.splice(index, 1);
        state.scenes.splice(target, 0, scene);
        markDirty();
        renderScenes();
    }

    function removeScene(index) {
        if (state.scenes.length <= 2) {
            alert("장면은 2개 이상 있어야 해요.");
            return;
        }
        const text = norm(state.scenes[index].text);
        if (text && !confirm(`${index + 1}번 장면을 뺄까요?\n"${text.slice(0, 40)}${text.length > 40 ? "…" : ""}"`)) return;
        state.scenes.splice(index, 1);
        markDirty();
        renderScenes();
    }

    function addScene() {
        if (state.scenes.length >= limits.scenes) return;
        const used = new Set(state.scenes.map((s) => s.picture));
        let pick = state.pictures.findIndex((p, i) => p.url && !used.has(i));
        if (pick < 0) pick = state.pictures.findIndex((p) => p.url);
        state.scenes.push({ text: "", label: "", emphasis: "", picture: pick, duration: 0, original: "" });
        markDirty();
        renderScenes();
        const areas = root.querySelectorAll(".se-scene textarea");
        if (areas.length) areas[areas.length - 1].focus();
    }

    function renderTotals() {
        const box = $("seTotals");
        if (!box) return;
        const total = state.scenes.reduce((sum, scene) => sum + estimate(scene), 0) + 1.0;
        const fresh = state.scenes.filter((s) => norm(s.text) && !voiced.has(norm(s.text))).length;
        box.textContent = "";
        box.appendChild(el("span", "", `장면 ${state.scenes.length}개`));
        box.appendChild(el("span", total > 59 ? "se-warn" : "", `예상 약 ${Math.round(total)}초${total > 59 ? " (1분이 넘어요)" : ""}`));
        if (state.scenes.length) box.appendChild(el("span", fresh ? "se-new" : "se-ok", fresh ? `새 목소리 ${fresh}장면` : "목소리 모두 그대로"));
    }

    // ------------------------------------------------------------ 사진 고르기

    function openPicker(index) {
        pickerFor = index;
        const modal = $("sePicker");
        const grid = $("sePickerGrid");
        if (!modal || !grid) return;
        grid.textContent = "";
        const current = state.scenes[index] ? state.scenes[index].picture : -1;

        const card = el("button", "se-pick se-pick-card" + (current < 0 ? " is-on" : ""));
        card.type = "button";
        card.appendChild(el("span", "", "글자 카드"));
        card.appendChild(el("em", "", "사진 없이 이름표를 크게"));
        card.addEventListener("click", () => choose(-1));
        grid.appendChild(card);

        state.pictures.forEach((pic, i) => {
            if (!pic.url) return;
            const btn = el("button", "se-pick" + (i === current ? " is-on" : ""));
            btn.type = "button";
            const img = el("img");
            img.src = pic.url;
            img.alt = pic.caption || "사진";
            img.loading = "lazy";
            btn.appendChild(img);
            const users = state.scenes.map((s, n) => (s.picture === i ? n + 1 : 0)).filter(Boolean);
            if (users.length) btn.appendChild(el("b", "", users.join("·") + "번"));
            if (pic.caption) btn.title = pic.caption;
            btn.addEventListener("click", () => choose(i));
            grid.appendChild(btn);
        });
        modal.hidden = false;
        document.body.classList.add("se-lock");
    }

    function closePicker() {
        const modal = $("sePicker");
        if (modal) modal.hidden = true;
        document.body.classList.remove("se-lock");
        pickerFor = null;
    }

    function choose(index) {
        if (pickerFor === null || !state.scenes[pickerFor]) return closePicker();
        state.scenes[pickerFor].picture = index;
        markDirty();
        closePicker();
        renderScenes();
    }

    async function uploadPicture(file) {
        if (!file || !urls.upload) return;
        if (file.size > 15 * 1024 * 1024) {
            alert("사진은 15MB까지 올릴 수 있어요.");
            return;
        }
        const form = new FormData();
        form.append("file", file);
        const note = $("sePickerNote");
        if (note) note.textContent = "올리는 중…";
        const res = await send(urls.upload, form, true);
        if (note) note.textContent = "";
        if (!res.ok) {
            alert(res.error || "사진을 올리지 못했어요.");
            return;
        }
        state.pictures.push({ path: res.path, url: res.url, caption: "", credit: "" });
        choose(state.pictures.length - 1);
    }

    // ------------------------------------------------------------ 저장·다시 만들기

    function payload() {
        return {
            headline: state.headline.map((line) => line.trim()).filter(Boolean),
            highlight: state.highlight.trim(),
            pictures: state.pictures.map((p) => ({ path: p.path || "", caption: p.caption || "", credit: p.credit || "" })),
            scenes: state.scenes.map((s) => ({
                narration: norm(s.text),
                captions: captionsOf(s.text),
                label: s.label.trim(),
                emphasis: s.emphasis.trim(),
                picture: s.picture,
            })),
            youtube: {
                title: state.youtube.title.trim(),
                description: state.youtube.description,
                hashtags: state.youtube.hashtags.split(/[\s,]+/).filter(Boolean),
            },
        };
    }

    function problems() {
        const filled = state.scenes.filter((s) => norm(s.text));
        if (filled.length < 2) return "말이 들어간 장면이 2개 이상 있어야 해요.";
        const long = state.scenes.findIndex((s) => norm(s.text).length > limits.narration);
        if (long >= 0) return `${long + 1}번 장면 말이 ${limits.narration}자를 넘어요.`;
        return "";
    }

    async function save(render) {
        if (busy) return;
        if (!state.scenes.length) return makeFresh(false);
        const problem = problems();
        if (problem) {
            alert(problem);
            return;
        }
        if (render && (status === "queued" || status === "processing")) {
            alert("지금 영상을 만드는 중이에요. 다 되면 다시 눌러 주세요.");
            return;
        }
        busy = true;
        setButtons();
        const res = await send(urls.save, { plan: payload(), render: Boolean(render) });
        busy = false;
        if (!res.ok) {
            setButtons();
            setStatus("bad", res.error || "저장하지 못했어요.");
            return;
        }
        dirty = false;
        const saveBtn = $("seSaveBtn");
        if (saveBtn) saveBtn.textContent = "임시 저장";
        if (render) {
            status = res.status || "queued";
            startPolling();
        } else {
            setStatus("ok", res.message || "고친 내용을 저장했어요. 영상에 넣으려면 '영상 다시 만들기'를 누르세요.");
        }
        setButtons();
    }

    async function makeFresh(ask) {
        if (busy) return;
        if (status === "queued" || status === "processing") {
            alert("지금 영상을 만드는 중이에요.");
            return;
        }
        if (ask && !confirm("AI가 글을 다시 읽고 대본부터 새로 만들어요. 여기서 고친 내용은 사라져요. 계속할까요?")) return;
        busy = true;
        setButtons();
        const res = await send(urls.save, { fresh: true });
        busy = false;
        if (!res.ok) {
            setButtons();
            setStatus("bad", res.error || "시작하지 못했어요.");
            return;
        }
        dirty = false;
        status = res.status || "queued";
        startPolling();
        setButtons();
    }

    function setButtons() {
        const making = status === "queued" || status === "processing";
        const render = $("seRenderBtn");
        if (render) {
            render.disabled = busy || making;
            render.textContent = making ? "만드는 중…" : (state.scenes.length ? "영상 다시 만들기" : "AI로 쇼츠 만들기");
        }
        const saveBtn = $("seSaveBtn");
        if (saveBtn) saveBtn.disabled = busy || !state.scenes.length;
        const fresh = $("seFreshBtn");
        if (fresh) fresh.disabled = busy || making;
    }

    function startPolling() {
        setStatus("busy", "영상을 만드는 중이에요(보통 1~3분). 이 화면을 열어 두면 다 되면 새 영상으로 바뀌어요.");
        setButtons();
        clearTimeout(pollTimer);
        const tick = async () => {
            let res;
            try {
                const r = await fetch(urls.status, { credentials: "same-origin", headers: { Accept: "application/json" } });
                res = await r.json();
            } catch (error) {
                pollTimer = setTimeout(tick, 8000);
                return;
            }
            status = res.status || status;
            if (status === "queued" || status === "processing") {
                pollTimer = setTimeout(tick, 4000);
                return;
            }
            setButtons();
            if (status === "failed") {
                setStatus("bad", "영상을 만들지 못했어요: " + (res.error || "알 수 없는 오류"));
                return;
            }
            if (dirty) {
                const reload = el("button", "se-btn se-ghost se-inline", "새 영상 보기");
                reload.type = "button";
                reload.addEventListener("click", () => { dirty = false; location.reload(); });
                setStatus("ok", "새 영상이 나왔어요. 지금 고치던 내용은 아직 저장 전이에요.", reload);
            } else {
                location.reload();
            }
        };
        pollTimer = setTimeout(tick, 3000);
    }

    // ------------------------------------------------------------ 유튜브 글·공개

    function bindYoutube() {
        [["seYtTitle", "title"], ["seYtDesc", "description"], ["seYtTags", "hashtags"]].forEach(([id, key]) => {
            const input = $(id);
            if (!input) return;
            input.value = state.youtube[key];
            input.addEventListener("input", () => { state.youtube[key] = input.value; markDirty(); });
        });
        const copy = $("seYtCopy");
        if (copy) copy.addEventListener("click", copyYoutube);
    }

    function youtubeText() {
        const tags = state.youtube.hashtags.split(/[\s,]+/).filter(Boolean).map((t) => (t.startsWith("#") ? t : "#" + t));
        if (!tags.includes("#Shorts")) tags.push("#Shorts");
        const used = new Set(state.scenes.map((s) => s.picture));
        const credits = Array.from(new Set(state.pictures.filter((p, i) => used.has(i) && p.credit).map((p) => p.credit)));
        const parts = [state.youtube.title.trim(), state.youtube.description.trim()];
        if (data.post && data.post.public_url) parts.push("전체 글: " + data.post.public_url);
        if (credits.length) parts.push("사진: " + credits.join(", "));
        parts.push(tags.join(" "));
        return parts.filter(Boolean).join("\n\n");
    }

    async function copyYoutube() {
        const text = youtubeText();
        const btn = $("seYtCopy");
        let ok = false;
        try {
            await navigator.clipboard.writeText(text);
            ok = true;
        } catch (error) {
            const temp = el("textarea");
            temp.value = text;
            temp.style.position = "fixed";
            temp.style.opacity = "0";
            document.body.appendChild(temp);
            temp.select();
            try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
            temp.remove();
        }
        if (btn) {
            const old = btn.textContent;
            btn.textContent = ok ? "복사했어요" : "복사 실패";
            setTimeout(() => { btn.textContent = old; }, 1600);
        }
    }

    async function publish() {
        if (busy) return;
        const pub = data.publish || {};
        if (!data.video || !data.video.url) {
            alert("먼저 영상을 만들어 주세요.");
            return;
        }
        if (status === "queued" || status === "processing") {
            alert("영상을 만드는 중이에요. 다 되면 공개해 주세요.");
            return;
        }
        const visibility = (root.querySelector("input[name=se-visibility]:checked") || {}).value || "public";
        const titleInput = $("sePubTitle");
        const title = titleInput ? titleInput.value.trim() : "";
        if (pub.title_editable && !title) {
            alert("영상 제목을 넣어 주세요.");
            return;
        }
        const pending = dirty || plan.pending_changes;
        if (pending && !confirm("고친 대본이 아직 영상에 들어가지 않았어요. 지금 영상 그대로 올릴까요?\n(먼저 '영상 다시 만들기'를 누르면 고친 내용으로 올릴 수 있어요.)")) return;
        if (visibility === "public" && !confirm(pub.confirm || "사이트에 공개할까요?")) return;
        busy = true;
        const btn = $("sePublishBtn");
        if (btn) btn.disabled = true;
        const res = await send(urls.publish, { title: title, visibility: visibility, youtube: payload().youtube });
        busy = false;
        if (btn) btn.disabled = false;
        const box = $("sePubResult");
        if (box) {
            box.textContent = "";
            box.dataset.kind = res.ok ? "ok" : "bad";
            box.appendChild(el("span", "", res.ok ? (res.message || "올렸어요.") : (res.error || "올리지 못했어요.")));
            if (res.ok && res.url) {
                const link = el("a", "", "올린 영상 보기 →");
                link.href = res.url;
                link.target = "_blank";
                link.rel = "noopener";
                box.appendChild(link);
            }
            if (res.ok && res.studio_url) {
                const studio = el("a", "", "영상 관리 →");
                studio.href = res.studio_url;
                box.appendChild(document.createTextNode(" "));
                box.appendChild(studio);
            }
        }
    }

    // ------------------------------------------------------------ 시작

    function start() {
        bindHeadline();
        bindYoutube();
        renderScenes();

        $("seAddScene") && $("seAddScene").addEventListener("click", addScene);
        $("seSaveBtn") && $("seSaveBtn").addEventListener("click", () => save(false));
        $("seRenderBtn") && $("seRenderBtn").addEventListener("click", () => save(true));
        $("seFreshBtn") && $("seFreshBtn").addEventListener("click", () => makeFresh(true));
        $("sePublishBtn") && $("sePublishBtn").addEventListener("click", publish);
        $("sePublishJump") && $("sePublishJump").addEventListener("click", () => {
            const side = $("sePublishBox");
            if (side) side.scrollIntoView({ behavior: "smooth", block: "start" });
        });
        root.querySelectorAll("[data-se-close]").forEach((node) => node.addEventListener("click", closePicker));
        const upload = $("sePickerUpload");
        if (upload) upload.addEventListener("change", () => { uploadPicture(upload.files[0]); upload.value = ""; });
        document.addEventListener("keydown", (e) => { if (e.key === "Escape" && pickerFor !== null) closePicker(); });
        window.addEventListener("beforeunload", (e) => {
            if (!dirty) return;
            e.preventDefault();
            e.returnValue = "";
        });

        setButtons();
        if (status === "queued" || status === "processing") {
            startPolling();
        } else if (status === "failed") {
            setStatus("bad", "지난번 영상 만들기가 실패했어요: " + (data.error || "알 수 없는 오류"));
        } else if (plan.pending_changes) {
            setStatus("warn", `저장해 둔 수정본이 있어요(${plan.draft_saved_at || ""}). 영상에 넣으려면 '영상 다시 만들기'를 누르세요.`);
        } else if (data.video && data.video.url) {
            setStatus("", "");
        }
    }

    start();
})();
