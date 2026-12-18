/* AB치킨D 쇼츠 플레이어 — 유튜브 쇼츠처럼 한 화면에 한 편, 위아래로 넘긴다.
 *
 * 쓰는 곳: data-cbl-shorts-open="<글 번호>" 가 붙은 카드·버튼을 누르면 열린다.
 *   data-cbl-shorts-src / -poster / -title, href(영상 글 주소)를 같이 달아 두면
 *   누른 순간 바로 재생한다. 아이폰은 손가락으로 누른 그 순간에 재생을 시작해야 소리가 나서,
 *   <video> 하나를 모든 장면이 같이 쓰고 목록(/api/videos/?kind=shorts)은 그 뒤에 불러 붙인다.
 * 글은 채널·제목·설명 한 줄만 영상 위에 두고, 나머지는 '더보기' 판에 접어 둔다.
 */
(function () {
  "use strict";
  if (window.openCblShorts) return;

  var API = "/api/videos/";
  var ICON = {
    back: "M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z",
    share: "M14 9V5l7 7-7 7v-4.1c-5 0-8.5 1.6-11 5.1 1-5 4-10 11-11z",
    article: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8l-6-6zm2 16H8v-2h8v2zm0-4H8v-2h8v2zm-3-5V3.5L18.5 9H13z",
    sound: "M3 9v6h4l5 5V4L7 9H3zm13.5 3a4.5 4.5 0 0 0-2.5-4.03v8.05A4.5 4.5 0 0 0 16.5 12zM14 3.23v2.06a7 7 0 0 1 0 13.42v2.06A9 9 0 0 0 14 3.23z",
    mute: "M16.5 12A4.5 4.5 0 0 0 14 7.97v2.21l2.45 2.45c.03-.2.05-.41.05-.63zM19 12c0 .94-.2 1.82-.54 2.64l1.51 1.51A8.8 8.8 0 0 0 21 12a9 9 0 0 0-7-8.77v2.06A7 7 0 0 1 19 12zM4.27 3 3 4.27 7.73 9H3v6h4l5 5v-6.73l4.25 4.25c-.67.52-1.42.93-2.25 1.18v2.06a9 9 0 0 0 3.69-1.81L19.73 21 21 19.73l-9-9L4.27 3zM12 4 9.91 6.09 12 8.18V4z",
    dots: "M12 8a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm0 2a2 2 0 1 0 0 4 2 2 0 0 0 0-4zm0 6a2 2 0 1 0 0 4 2 2 0 0 0 0-4z",
    play: "M8 5v14l11-7z",
    up: "M7.41 15.41 12 10.83l4.59 4.58L18 14l-6-6-6 6z",
    down: "M7.41 8.59 12 13.17l4.59-4.58L18 10l-6 6-6-6z"
  };

  var root, feed, sheet, backdrop, toast, navUp, navDown, video, center, observer;
  var items = [];
  var slides = [];
  var current = -1;
  var isOpen = false;
  var pushed = false;
  var toastTimer = 0;
  var config = document.getElementById("cbl-shorts-config");
  var LOGO = config ? config.getAttribute("data-logo") || "" : "";

  function svg(name) {
    var ns = "http://www.w3.org/2000/svg";
    var s = document.createElementNS(ns, "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("aria-hidden", "true");
    var p = document.createElementNS(ns, "path");
    p.setAttribute("d", ICON[name]);
    s.appendChild(p);
    return s;
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function absUrl(url) {
    try { return new URL(url, window.location.origin).href; } catch (e) { return url; }
  }

  function fetchJson(url) {
    return fetch(url, { headers: { "X-Requested-With": "XMLHttpRequest" }, credentials: "same-origin" })
      .then(function (r) {
        return r.json().then(function (data) {
          if (!r.ok || !data.ok) throw new Error(data.error || "쇼츠를 불러오지 못했어요.");
          return data;
        });
      });
  }

  function firstLine(text) {
    var lines = String(text || "").split(/\n+/).map(function (s) { return s.trim(); }).filter(Boolean);
    return lines[0] || "";
  }

  /* ------------------------------------------------------------ 틀 만들기 */
  function build() {
    if (root) return;
    root = el("div", "csp");
    root.setAttribute("role", "dialog");
    root.setAttribute("aria-modal", "true");
    root.setAttribute("aria-label", "쇼츠");
    feed = el("div", "csp-feed");
    backdrop = el("div", "csp-backdrop");
    sheet = el("div", "csp-sheet");
    toast = el("div", "csp-toast");
    toast.setAttribute("role", "status");
    var nav = el("div", "csp-nav");
    navUp = el("button");
    navUp.type = "button";
    navUp.setAttribute("aria-label", "이전 쇼츠");
    navUp.appendChild(svg("up"));
    navDown = el("button");
    navDown.type = "button";
    navDown.setAttribute("aria-label", "다음 쇼츠");
    navDown.appendChild(svg("down"));
    nav.appendChild(navUp);
    nav.appendChild(navDown);
    root.appendChild(feed);
    root.appendChild(nav);
    root.appendChild(backdrop);
    root.appendChild(sheet);
    root.appendChild(toast);
    document.body.appendChild(root);

    video = document.createElement("video");
    video.setAttribute("playsinline", "");
    video.playsInline = true;
    video.loop = true;
    video.preload = "auto";
    video.addEventListener("timeupdate", progress);
    video.addEventListener("play", centerState);
    video.addEventListener("pause", centerState);
    video.addEventListener("volumechange", soundState);
    video.addEventListener("error", function () {
      if (video.getAttribute("src") && slides[current]) note(slides[current], "영상을 재생할 수 없어요.");
    });
    center = el("div", "csp-center");
    center.appendChild(svg("play"));

    navUp.addEventListener("click", function () { go(current - 1); });
    navDown.addEventListener("click", function () { go(current + 1); });
    backdrop.addEventListener("click", closeSheet);
    observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting && entry.intersectionRatio >= 0.6) activate(Number(entry.target.dataset.index));
      });
    }, { root: feed, threshold: [0.6] });
    window.addEventListener("popstate", function () { if (isOpen) finishClose(); });
    document.addEventListener("keydown", onKey);
  }

  function action(icon, label, onClick, extra) {
    var b = el("button", "csp-act" + (extra ? " " + extra : ""));
    b.type = "button";
    var i = el("i");
    i.appendChild(svg(icon));
    b.appendChild(i);
    b.appendChild(el("span", "", label));
    b.addEventListener("click", function (e) { e.stopPropagation(); onClick(); });
    return b;
  }

  function actionLink(icon, label, href) {
    var a = el("a", "csp-act");
    a.href = href;
    var i = el("i");
    i.appendChild(svg(icon));
    a.appendChild(i);
    a.appendChild(el("span", "", label));
    return a;
  }

  function slideFor(item, index) {
    var slide = el("section", "csp-slide");
    slide.dataset.index = String(index);
    var frame = el("div", "csp-frame");
    var stage = el("div", "csp-stage");
    if (item.cover_url) {
      var img = el("img");
      img.alt = "";
      img.decoding = "async";
      img.loading = index < 2 ? "eager" : "lazy";
      img.src = item.cover_url;
      stage.appendChild(img);
    }
    var tap = el("button", "csp-tap");
    tap.type = "button";
    tap.setAttribute("aria-label", "재생 또는 일시정지");
    tap.addEventListener("click", toggle);
    stage.appendChild(tap);
    var bar = el("div", "csp-progress");
    bar.appendChild(el("i"));
    stage.appendChild(bar);

    var top = el("div", "csp-top");
    var back = el("button", "csp-icon-btn");
    back.type = "button";
    back.setAttribute("aria-label", "닫기");
    back.appendChild(svg("back"));
    back.addEventListener("click", close);
    top.appendChild(back);

    var side = el("div", "csp-side");
    side.appendChild(action("share", "공유", function () { share(item); }));
    if (item.article_url) side.appendChild(actionLink("article", "원래 글", item.article_url));
    else if (item.detail_url) side.appendChild(actionLink("article", "글 보기", item.detail_url));
    side.appendChild(action(video.muted ? "mute" : "sound", "소리", toggleSound, "csp-sound"));
    if (item.can_manage) side.appendChild(action("dots", "관리", function () { openManage(item); }));

    var info = el("div", "csp-info");
    var channel = el("div", "csp-channel");
    if (LOGO) {
      var logo = el("img");
      logo.src = LOGO;
      logo.alt = "";
      channel.appendChild(logo);
    }
    channel.appendChild(el("span", "", "@ABCHICKEND"));
    if (item.category_label) channel.appendChild(el("span", "csp-chip", item.category_label));
    info.appendChild(channel);
    info.appendChild(el("p", "csp-title", item.title || ""));
    var line = firstLine(item.description);
    if (line) {
      var desc = el("button", "csp-desc");
      desc.type = "button";
      desc.appendChild(el("span", "", line));
      desc.appendChild(el("b", "", "더보기"));
      desc.addEventListener("click", function () { openDetails(item); });
      info.appendChild(desc);
    }

    frame.appendChild(stage);
    frame.appendChild(top);
    frame.appendChild(side);
    frame.appendChild(info);
    slide.appendChild(frame);
    return slide;
  }

  function render(list) {
    observer.disconnect();
    feed.textContent = "";
    slides = list.map(function (item, i) {
      var slide = slideFor(item, i);
      feed.appendChild(slide);
      return slide;
    });
    navState();
    soundState();
  }

  function observeAll() {
    slides.forEach(function (slide) { observer.observe(slide); });
  }

  /* ------------------------------------------------------------ 재생 */
  function attachVideo(index) {
    var slide = slides[index];
    if (!slide) return;
    var stage = slide.querySelector(".csp-stage");
    stage.insertBefore(video, stage.querySelector(".csp-tap"));
    stage.appendChild(center);
  }

  function play(item) {
    video.poster = item.cover_url || "";
    if (video.getAttribute("src") !== item.source_url) video.src = item.source_url;
    try { video.currentTime = 0; } catch (e) { /* 아직 못 읽은 영상 */ }
    var started = video.play();
    if (started && started.catch) {
      started.catch(function () {
        // 소리 있는 자동 재생이 막히면(넘겨서 연 경우 등) 소리를 끄고 다시 튼다. 유튜브와 같은 방식.
        if (!video.muted) {
          video.muted = true;
          video.play().catch(centerState);
        } else {
          centerState();
        }
      });
    }
  }

  function activate(index) {
    if (index === current || !items[index] || !items[index].source_url) return;
    current = index;
    clearNotes();
    attachVideo(index);
    play(items[index]);
    navState();
  }

  function go(index) {
    if (index < 0 || index >= slides.length) return;
    slides[index].scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function navState() {
    if (!navUp) return;
    navUp.disabled = current <= 0;
    navDown.disabled = current >= slides.length - 1;
  }

  function toggle() {
    if (video.paused) video.play().catch(function () {});
    else video.pause();
  }

  function centerState() {
    if (center) center.classList.toggle("is-show", !!video && video.paused && !!video.getAttribute("src"));
  }

  function progress() {
    var slide = slides[current];
    if (!slide || !video.duration) return;
    slide.querySelector(".csp-progress i").style.width = (video.currentTime / video.duration * 100) + "%";
  }

  function toggleSound() {
    video.muted = !video.muted;
    if (!video.muted && video.paused) video.play().catch(function () {});
    showToast(video.muted ? "소리를 껐어요" : "소리를 켰어요");
  }

  function soundState() {
    if (!root) return;
    root.querySelectorAll(".csp-sound i").forEach(function (i) {
      i.textContent = "";
      i.appendChild(svg(video.muted ? "mute" : "sound"));
    });
  }

  /* ------------------------------------------------------------ 공유·더보기·관리 */
  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(text);
    return new Promise(function (resolve, reject) {
      var t = document.createElement("textarea");
      t.value = text;
      document.body.appendChild(t);
      t.select();
      try { if (document.execCommand("copy")) resolve(); else reject(); } catch (e) { reject(e); }
      t.remove();
    });
  }

  function share(item) {
    var url = absUrl(item.detail_url || window.location.href);
    if (navigator.share) {
      navigator.share({ title: item.title || "ABCHICKEND 쇼츠", url: url }).catch(function () {});
      return;
    }
    copyText(url).then(function () { showToast("주소를 복사했어요"); }, function () { window.prompt("주소를 복사해 주세요", url); });
  }

  function link(label, href, cls) {
    var a = el("a", cls || "", label);
    a.href = href;
    return a;
  }

  function button(label, onClick, cls) {
    var b = el("button", cls || "", label);
    b.type = "button";
    b.addEventListener("click", onClick);
    return b;
  }

  function openSheet(nodes) {
    sheet.textContent = "";
    sheet.appendChild(el("div", "csp-sheet-grip"));
    nodes.forEach(function (n) { sheet.appendChild(n); });
    sheet.scrollTop = 0;
    root.classList.add("has-sheet");
  }

  function closeSheet() {
    if (root) root.classList.remove("has-sheet");
  }

  function openDetails(item) {
    var meta = ["조회 " + Number(item.views || 0).toLocaleString() + "회", item.created_at, item.category_label]
      .filter(Boolean).join(" · ");
    var links = el("div", "csp-sheet-links");
    if (item.article_url) links.appendChild(link("원래 글 읽기", item.article_url, "is-main"));
    if (item.detail_url) links.appendChild(link("영상 글 화면 열기", item.detail_url, item.article_url ? "" : "is-main"));
    openSheet([el("h3", "", item.title || ""), el("p", "csp-sheet-meta", meta), el("p", "csp-sheet-text", item.description || ""), links]);
  }

  function openManage(item) {
    var links = el("div", "csp-sheet-links");
    if (item.editor_url) links.appendChild(link("AB치킨D컷에서 고치기", item.editor_url, "is-main"));
    if (item.edit_data_url && typeof window.openVideoPostEditModal === "function") {
      links.appendChild(button("제목·설명 수정", function () {
        close();
        window.openVideoPostEditModal(item.edit_data_url, item.update_url);
      }));
    }
    if (item.delete_url) links.appendChild(button("삭제", function () { removeItem(item); }, "is-danger"));
    openSheet([el("h3", "", "관리"), el("p", "csp-sheet-meta", item.title || ""), links]);
  }

  function removeItem(item) {
    if (!window.confirm("이 쇼츠 영상 글을 삭제할까요? 삭제하면 되돌릴 수 없어요.")) return;
    var token = (document.cookie.match(/(?:^|; )csrftoken=([^;]+)/) || [])[1] || "";
    fetch(item.delete_url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": decodeURIComponent(token), "X-Requested-With": "XMLHttpRequest" }
    })
      .then(function (r) {
        return r.json().then(function (d) { if (!r.ok || !d.ok) throw new Error(d.error || "삭제하지 못했어요."); });
      })
      .then(function () {
        var onThatPage = item.detail_url && new URL(item.detail_url, window.location.origin).pathname === window.location.pathname;
        finishClose();
        if (onThatPage) window.location.href = "/";
        else window.location.reload();
      })
      .catch(function (e) { window.alert(e.message); });
  }

  function note(slide, text) {
    clearNotes();
    slide.querySelector(".csp-stage").appendChild(el("div", "csp-note", text));
  }

  function clearNotes() {
    if (root) root.querySelectorAll(".csp-note").forEach(function (n) { n.remove(); });
  }

  function showToast(text) {
    toast.textContent = text;
    toast.classList.add("is-show");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(function () { toast.classList.remove("is-show"); }, 1600);
  }

  function onKey(e) {
    if (!isOpen) return;
    if (e.key === "Escape") {
      if (root.classList.contains("has-sheet")) closeSheet();
      else close();
      e.preventDefault();
      return;
    }
    if (root.classList.contains("has-sheet")) return;
    if (e.key === "ArrowDown" || e.key === "PageDown") { go(current + 1); e.preventDefault(); }
    else if (e.key === "ArrowUp" || e.key === "PageUp") { go(current - 1); e.preventDefault(); }
    else if (e.key === " ") { toggle(); e.preventDefault(); }
    else if (e.key === "m" || e.key === "M") { toggleSound(); }
  }

  /* ------------------------------------------------------------ 열기·닫기 */
  function close() {
    if (!isOpen) return;
    if (pushed) {
      pushed = false;
      window.history.back();  // popstate에서 닫힌다
      window.setTimeout(function () { if (isOpen) finishClose(); }, 400);
    } else {
      finishClose();
    }
  }

  function finishClose() {
    isOpen = false;
    pushed = false;
    closeSheet();
    if (video) {
      video.pause();
      video.removeAttribute("src");
      video.load();
    }
    if (observer) observer.disconnect();
    if (root) root.classList.remove("is-open");
    document.documentElement.classList.remove("csp-lock");
    current = -1;
  }

  window.openCblShorts = function (id, hint) {
    build();
    id = Number(id);
    hint = hint || {};
    isOpen = true;
    current = -1;
    root.classList.add("is-open");
    document.documentElement.classList.add("csp-lock");
    if (!pushed) {
      try { window.history.pushState({ cblShorts: id }, ""); pushed = true; } catch (e) { pushed = false; }
    }

    // 1) 누른 그 순간에 바로 재생한다(아이폰은 그래야 소리가 난다).
    var first = {
      id: id, source_url: hint.src || "", cover_url: hint.poster || "", title: hint.title || "",
      description: "", detail_url: hint.url || "", views: 0
    };
    items = [first];
    video.muted = false;
    render(items);
    feed.scrollTop = 0;
    if (first.source_url) activate(0);
    else feed.appendChild(el("div", "csp-loading", "쇼츠를 불러오는 중이에요."));

    // 2) 넘겨 볼 쇼츠 목록을 불러와 지금 영상 둘레에 붙인다.
    fetchJson(API + "?kind=shorts")
      .then(function (data) {
        var list = data.items || [];
        var at = -1;
        list.forEach(function (it, i) { if (at < 0 && Number(it.id) === id) at = i; });
        if (at >= 0) return { list: list, at: at };
        return fetchJson(API + "?id=" + id).then(function (one) {
          var it = (one.items || [])[0];
          if (!it) throw new Error("쇼츠를 찾지 못했어요.");
          return { list: [it].concat(list), at: 0 };
        });
      })
      .then(function (r) {
        if (!isOpen) return;
        var playing = video.getAttribute("src");
        items = r.list;
        current = -1;
        render(items);
        feed.scrollTop = r.at * feed.clientHeight;
        current = r.at;
        attachVideo(r.at);
        if (playing !== items[r.at].source_url) play(items[r.at]);
        else if (video.paused) video.play().catch(function () {});
        navState();
        centerState();
        observeAll();
      })
      .catch(function (e) {
        if (!isOpen) return;
        if (!first.source_url) {
          feed.textContent = "";
          feed.appendChild(el("div", "csp-loading", e.message));
        }
      });
  };

  // 카드·버튼: data-cbl-shorts-open. 새 탭(⌘/Ctrl·가운데 버튼)으로 열면 원래 영상 글로 간다.
  document.addEventListener("click", function (e) {
    var opener = e.target.closest && e.target.closest("[data-cbl-shorts-open]");
    if (!opener) return;
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button === 1) return;
    e.preventDefault();
    e.stopPropagation();
    window.openCblShorts(opener.getAttribute("data-cbl-shorts-open"), {
      src: opener.getAttribute("data-cbl-shorts-src") || "",
      poster: opener.getAttribute("data-cbl-shorts-poster") || "",
      title: opener.getAttribute("data-cbl-shorts-title") || "",
      url: opener.getAttribute("href") || opener.getAttribute("data-cbl-shorts-url") || ""
    });
  }, true);

  // 공유 버튼(영상 글 화면): data-cbl-shorts-share
  document.addEventListener("click", function (e) {
    var btn = e.target.closest && e.target.closest("[data-cbl-shorts-share]");
    if (!btn) return;
    e.preventDefault();
    var url = absUrl(btn.getAttribute("data-cbl-shorts-share") || window.location.href);
    var title = btn.getAttribute("data-cbl-shorts-title") || document.title;
    if (navigator.share) { navigator.share({ title: title, url: url }).catch(function () {}); return; }
    copyText(url).then(function () {
      var old = btn.textContent;
      btn.textContent = "주소를 복사했어요";
      window.setTimeout(function () { btn.textContent = old; }, 1600);
    }, function () { window.prompt("주소를 복사해 주세요", url); });
  });
})();
