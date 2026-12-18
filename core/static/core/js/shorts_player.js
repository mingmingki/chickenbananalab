/* AB치킨D 쇼츠 플레이어 — 유튜브 쇼츠처럼 한 화면에 한 편, 위아래로 넘긴다.
 *
 * 두 가지로 쓴다.
 * 1) 덮개: data-cbl-shorts-open="<영상 번호>" 가 붙은 카드·버튼을 누르면 열린다(홈 등).
 *    data-cbl-shorts-src / -poster / -title, href(/shorts/<번호>/)를 같이 달아 두면
 *    누른 순간 바로 재생한다. 아이폰은 손가락으로 누른 그 순간에 재생을 시작해야 소리가 나서,
 *    <video> 하나를 모든 장면이 같이 쓰고 목록(/api/videos/?kind=shorts)은 그 뒤에 불러 붙인다.
 * 2) 쇼츠 화면(/shorts/, /shorts/<번호>/): 페이지에 #cbl-shorts-items(목록 JSON)가 있으면 바로 연다.
 *    손으로 누르기 전에는 소리 없이 틀고 '소리 켜기'를 띄운다(유튜브와 같다).
 * 글은 채널·제목·설명 한 줄만 영상 위에 두고, 나머지는 '더보기' 판에 접어 둔다.
 * 직원은 '공유'에서 유튜브·틱톡·네이버 클립에 올릴 글과 영상 보내기를, '관리'에서 고치기·공개·삭제를 한다.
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

  var root, feed, sheet, backdrop, toast, navUp, navDown, video, center, observer, unmute;
  var items = [];
  var viewed = {};
  var pageMode = false;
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
    root = el("div", "csp" + (pageMode ? " is-page" : ""));
    if (!pageMode) {
      root.setAttribute("role", "dialog");
      root.setAttribute("aria-modal", "true");
    }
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
    unmute = el("button", "csp-unmute");
    unmute.type = "button";
    unmute.appendChild(svg("mute"));
    unmute.appendChild(el("span", "", "소리 켜기"));
    unmute.addEventListener("click", function (e) {
      e.stopPropagation();
      video.muted = false;
      if (video.paused) video.play().catch(function () {});
    });
    root.appendChild(unmute);
    document.body.appendChild(root);

    video = document.createElement("video");
    video.setAttribute("playsinline", "");
    video.playsInline = true;
    video.loop = true;
    video.preload = "auto";
    video.addEventListener("timeupdate", progress);
    video.addEventListener("timeupdate", countView);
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
    back.setAttribute("aria-label", pageMode ? "뒤로" : "닫기");
    back.appendChild(svg("back"));
    back.addEventListener("click", close);
    top.appendChild(back);

    var side = el("div", "csp-side");
    side.appendChild(action("share", "공유", function () { share(item); }));
    if (item.article_url) side.appendChild(actionLink("article", "원래 글", item.article_url));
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
    if (pageMode) pageUrl(items[index]);
  }

  // 쇼츠 화면에서는 넘길 때마다 주소·제목을 지금 쇼츠로 바꾼다(공유·새로고침이 그 쇼츠로 간다).
  function pageUrl(item) {
    if (!item.detail_url) return;
    try { window.history.replaceState({ cblShorts: item.id }, "", item.detail_url); } catch (e) { /* 무시 */ }
    if (item.title) document.title = item.title + " | ABCHICKEND 쇼츠";
  }

  // 한 편을 2초 넘게 보면 조회수를 센다(이 화면에서 한 편에 한 번).
  function countView() {
    var item = items[current];
    if (!item || !item.view_url || viewed[item.id] || video.currentTime < 2) return;
    viewed[item.id] = true;
    fetch(item.view_url, { method: "POST", credentials: "same-origin", keepalive: true }).catch(function () {});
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
    if (unmute) unmute.classList.toggle("is-show", isOpen && video.muted && !!video.getAttribute("src"));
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
    if (item.can_manage) { openShare(item); return; }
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
    var nodes = [el("h3", "", item.title || ""), el("p", "csp-sheet-meta", meta), el("p", "csp-sheet-text", item.description || "")];
    if (item.article_url) {
      var links = el("div", "csp-sheet-links");
      links.appendChild(link("원래 글 읽기", item.article_url, "is-main"));
      nodes.push(links);
    }
    openSheet(nodes);
  }

  function csrf() {
    return decodeURIComponent((document.cookie.match(/(?:^|; )csrftoken=([^;]+)/) || [])[1] || "");
  }

  function postJson(url, body) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest" },
      body: JSON.stringify(body || {})
    }).then(function (r) {
      return r.json().then(function (d) { if (!r.ok || !d.ok) throw new Error(d.error || "저장하지 못했어요."); return d; });
    });
  }

  function openManage(item) {
    var links = el("div", "csp-sheet-links");
    if (item.editor_url) links.appendChild(link("AB치킨D컷에서 고치기", item.editor_url, "is-main"));
    if (item.studio_url) links.appendChild(link("영상 관리에서 제목·설명 고치기", item.studio_url));
    if (item.save_url) {
      var toPublic = item.status !== "public";
      links.appendChild(button(toPublic ? "공개로 바꾸기" : "비공개로 바꾸기", function () {
        postJson(item.save_url, { status: toPublic ? "public" : "private" })
          .then(function (d) {
            Object.assign(item, d.item || {});
            closeSheet();
            showToast(toPublic ? "공개했어요" : "비공개로 바꿨어요");
          })
          .catch(function (e) { window.alert(e.message); });
      }));
    }
    links.appendChild(button("유튜브·틱톡·네이버 클립에 올리기", function () { openShare(item); }));
    if (item.delete_url) links.appendChild(button("삭제", function () { removeItem(item); }, "is-danger"));
    var state = item.status === "public" ? "공개 중" : "비공개";
    openSheet([el("h3", "", "관리"), el("p", "csp-sheet-meta", state + " · " + (item.title || "")), links]);
  }

  function openShare(item) {
    var url = absUrl(item.detail_url || window.location.href);
    var top = el("div", "csp-sheet-links");
    top.appendChild(button("주소 공유", function () {
      if (navigator.share) { navigator.share({ title: item.title || "ABCHICKEND 쇼츠", url: url }).catch(function () {}); return; }
      copyText(url).then(function () { showToast("주소를 복사했어요"); }, function () { window.prompt("주소를 복사해 주세요", url); });
    }));
    openSheet([el("h3", "", "공유"), el("p", "csp-sheet-meta", item.title || ""), top, window.cblVideoSharePanel(item)]);
  }

  function removeItem(item) {
    if (!window.confirm("이 쇼츠를 삭제할까요? 삭제하면 되돌릴 수 없어요.")) return;
    postJson(item.delete_url, {})
      .then(function () {
        finishClose();
        if (pageMode) window.location.href = items.length > 1 ? "/shorts/" : "/";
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
    if (pageMode) {
      // 쇼츠 화면: 이 사이트에서 왔으면 그 화면으로, 바로 들어왔으면 홈으로.
      var fromHere = document.referrer && document.referrer.indexOf(window.location.origin) === 0;
      if (fromHere && window.history.length > 1) window.history.back();
      else window.location.href = "/";
      return;
    }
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
    soundState();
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

  /* ------------------------------------------------------------ 쇼츠 화면(/shorts/) */
  function startPage(list) {
    pageMode = true;
    build();
    isOpen = true;
    items = list;
    root.classList.add("is-open");
    document.documentElement.classList.add("csp-lock");
    render(items);
    if (!items.length) {
      feed.appendChild(el("div", "csp-loading", "아직 올린 쇼츠가 없어요."));
      return;
    }
    current = -1;
    activate(0);
    observeAll();
  }

  /* ------------------------------------------------------------ 다른 곳에 올리기(직원) */
  // 유튜브·틱톡·네이버 클립: 휴대폰은 '영상 보내기'로 앱을 고르고, 붙여 넣을 글은 '글 복사'로.
  // 올린 뒤 그 주소를 붙여 두면 어디에 올렸는지 영상 관리에 남는다.
  window.cblVideoSharePanel = function (item) {
    var box = el("div", "cvs");
    var send = el("div", "cvs-send");
    var file = null;
    var sendBtn = button("영상 보내기", function () {
      if (file && navigator.canShare && navigator.canShare({ files: [file] })) {
        navigator.share({ files: [file], title: item.title || "" }).catch(function () {});
      } else if (item.download_url) {
        window.location.href = item.download_url;
      }
    }, "cvs-main");
    send.appendChild(sendBtn);
    if (item.download_url) send.appendChild(link("영상 파일 받기", item.download_url, "cvs-ghost"));
    box.appendChild(send);
    box.appendChild(el("p", "cvs-tip", "휴대폰에서 '영상 보내기'를 누르면 YouTube·TikTok·네이버 앱을 고를 수 있어요. 올릴 때 아래 글을 붙여 넣으세요."));

    // 아이폰은 누른 그 순간에 보내야 해서, 영상을 미리 받아 둔다.
    if (navigator.canShare && item.source_url && item.download_url) {
      sendBtn.disabled = true;
      sendBtn.textContent = "영상 준비 중…";
      fetch(item.source_url, { credentials: "same-origin" })
        .then(function (r) { if (!r.ok) throw new Error(); return r.blob(); })
        .then(function (blob) {
          var name = (item.title || "abchickend").replace(/[\\/:*?"<>|]+/g, " ").slice(0, 60) + ".mp4";
          file = new File([blob], name, { type: blob.type || "video/mp4" });
          if (!navigator.canShare({ files: [file] })) file = null;
        })
        .catch(function () { file = null; })
        .then(function () { sendBtn.disabled = false; sendBtn.textContent = file ? "영상 보내기" : "영상 파일 받기"; });
    } else if (item.download_url) {
      sendBtn.textContent = "영상 파일 받기";
    }

    var captions = item.captions || {};
    var shares = item.shares || {};
    ["youtube", "tiktok", "naver_clip"].forEach(function (key) {
      var cap = captions[key];
      if (!cap) return;
      var sec = el("section", "cvs-pf");
      sec.dataset.platform = key;
      var head = el("header");
      head.appendChild(el("b", "", cap.label));
      var done = el("span", "cvs-state");
      head.appendChild(done);
      sec.appendChild(head);
      if (cap.title) {
        var tRow = el("div", "cvs-row");
        var t = el("input", "cvs-input");
        t.readOnly = true;
        t.value = cap.title;
        tRow.appendChild(t);
        tRow.appendChild(button("제목 복사", function () {
          copyText(cap.title).then(function () { showToast(cap.label + " 제목을 복사했어요"); });
        }, "cvs-small"));
        sec.appendChild(tRow);
      }
      var area = el("textarea", "cvs-text");
      area.readOnly = true;
      area.rows = key === "youtube" ? 5 : 4;
      area.value = cap.text || "";
      sec.appendChild(area);
      var row = el("div", "cvs-row");
      row.appendChild(button("글 복사", function () {
        copyText(cap.text || "").then(function () { showToast(cap.label + " 글을 복사했어요"); });
      }, "cvs-small is-main"));
      if (cap.upload_url) {
        var up = link("올리기 화면 열기", cap.upload_url, "cvs-small");
        up.target = "_blank";
        up.rel = "noopener";
        row.appendChild(up);
      }
      sec.appendChild(row);
      var rec = el("div", "cvs-row");
      var input = el("input", "cvs-input");
      input.type = "url";
      input.placeholder = "올린 " + cap.label + " 주소 붙여 넣기";
      input.value = (shares[key] && shares[key].url) || "";
      rec.appendChild(input);
      rec.appendChild(button("저장", function () {
        postJson(item.share_url, { platform: key, url: input.value.trim() })
          .then(function (d) { item.shares = d.shares || {}; mark(); showToast("저장했어요"); })
          .catch(function (e) { window.alert(e.message); });
      }, "cvs-small"));
      sec.appendChild(rec);
      if (cap.hint) sec.appendChild(el("small", "cvs-hint", cap.hint));
      function mark() {
        var s = (item.shares || {})[key];
        done.textContent = s && s.url ? "✓ 올림" : "아직 안 올림";
        done.classList.toggle("is-done", !!(s && s.url));
      }
      mark();
      box.appendChild(sec);
    });
    return box;
  };

  // 카드·버튼: data-cbl-shorts-open. 새 탭(⌘/Ctrl·가운데 버튼)으로 열면 쇼츠 화면(/shorts/<번호>/)으로 간다.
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

  // 공유 버튼: data-cbl-shorts-share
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

  // 쇼츠 화면: 목록이 페이지에 실려 있으면 바로 연다.
  var pageData = document.getElementById("cbl-shorts-items");
  if (pageData) {
    var list = [];
    try { list = JSON.parse(pageData.textContent || "[]") || []; } catch (e) { list = []; }
    var begin = function () { startPage(list); };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", begin);
    else begin();
  }
})();
