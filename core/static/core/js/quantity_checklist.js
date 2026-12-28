/* 담당자 확인: what the reading could not do on these drawings (core/quantity_feedback.py), shown the
 * same way on the result card and on the 2D·3D review page. Each item: 빠짐 / 기본값 / 확인, what
 * was not done, how much rides on it, why, what to do, examples; a person can mark it 확인했어요
 * (saved with the floor job through options.save). Plain DOM, no framework.
 *
 *   window.cblQuantityChecklist.render(items, { checked: [ids], save: function (ids) -> Promise,
 *                                              open: 5, onReview: function () {} }) -> element
 *   window.cblQuantityChecklist.merge(listA, listB, ...) -> one list (first of each id wins)
 */
(function () {
  "use strict";
  var LEVELS = ["missing", "default", "check"];

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function merge() {
    var seen = {}, out = [];
    Array.prototype.forEach.call(arguments, function (list) {
      (list || []).forEach(function (item) {
        if (!item || !item.id || seen[item.id]) return;
        seen[item.id] = true;
        out.push(item);
      });
    });
    return out;
  }

  function order(items, checked) {
    return items.slice().sort(function (a, b) {
      var da = checked[a.id] ? 1 : 0, db = checked[b.id] ? 1 : 0;
      if (da !== db) return da - db;
      var la = LEVELS.indexOf(a.level), lb = LEVELS.indexOf(b.level);
      if (la !== lb) return la - lb;
      var ra = a.topic === "도면 읽기" ? 0 : 1, rb = b.topic === "도면 읽기" ? 0 : 1;  // what was not read makes the rest less sure
      if (ra !== rb) return ra - rb;
      return ((b.share || 0) - (a.share || 0)) || ((b.amount || 0) - (a.amount || 0));
    });
  }

  function itemHtml(item, done, canSave) {
    var body = [];
    if (item.impact) body.push('<span>' + esc(item.impact) + '</span>');
    if (item.why) body.push('<span>왜: ' + esc(item.why) + '</span>');
    if (item.action) body.push('<span class="qd-ck-do">할 일: ' + esc(item.action) + '</span>');
    if (item.examples && item.examples.length) body.push('<small>예: ' + item.examples.map(esc).join(", ") + '</small>');
    var act = [];
    if (canSave) act.push('<button type="button" data-ck-toggle="' + esc(item.id) + '">' + (done ? "다시 열기" : "확인했어요") + '</button>');
    if (item.review) act.push('<button type="button" data-ck-review>2D·3D 검토에서 보기</button>');
    return '<li class="qd-ck-item' + (done ? " is-done" : "") + '">' +
      '<span class="qd-ck-level ' + esc(item.level) + '">' + esc(item.level_label || item.level) + '</span>' +
      '<b class="qd-ck-title">' + esc(item.title) + '</b>' +
      '<div class="qd-ck-body">' + body.join("") + '</div>' +
      (act.length ? '<div class="qd-ck-act">' + act.join("") + '</div>' : '') + '</li>';
  }

  function render(items, options) {
    options = options || {};
    items = items || [];
    var checked = {};
    (options.checked || []).forEach(function (id) { checked[id] = true; });
    items.forEach(function (item) { if (item.checked && !(options.checked)) checked[item.id] = true; });
    var showAll = false;
    var box = document.createElement("section");
    box.className = "qd-ck";
    box.setAttribute("data-qd-keep", "");

    function draw() {
      var list = order(items, checked);
      var open = list.filter(function (i) { return !checked[i.id]; });
      var missing = open.filter(function (i) { return i.level === "missing"; }).length;
      var limit = options.open || 5;
      var shown = showAll ? list : list.slice(0, limit);
      box.classList.toggle("is-clear", !open.length);
      if (!list.length) {
        box.innerHTML = '<div class="qd-ck-head"><b>담당자 확인</b><span>도면에서 못 읽은 것이 없어요.</span></div>';
        return;
      }
      box.innerHTML =
        '<div class="qd-ck-head"><b>담당자 확인 — 도면에서 못 한 것 ' + open.length + '가지</b>' +
          '<span>' + (missing ? '수량이 빠진 것 ' + missing + '가지부터 봐 주세요. ' : '') +
          '확인한 것은 아래로 내려가요.</span></div>' +
        '<ul class="qd-ck-list">' + shown.map(function (i) { return itemHtml(i, !!checked[i.id], !!options.save); }).join("") + '</ul>' +
        (list.length > limit ? '<button type="button" class="qd-ck-more" data-ck-more>' +
          (showAll ? "줄여 보기" : "나머지 " + (list.length - limit) + "가지 더 보기") + '</button>' : '') +
        '<p class="qd-ck-status" role="status"></p>';
    }

    box.addEventListener("click", function (e) {
      var t = e.target.closest ? e.target.closest("button") : null;
      if (!t || !box.contains(t)) return;
      if (t.hasAttribute("data-ck-more")) { showAll = !showAll; draw(); return; }
      if (t.hasAttribute("data-ck-review")) { if (options.onReview) options.onReview(); return; }
      var id = t.getAttribute("data-ck-toggle");
      if (!id || !options.save) return;
      if (checked[id]) delete checked[id]; else checked[id] = true;
      var ids = Object.keys(checked);
      draw();
      Promise.resolve(options.save(ids)).catch(function (err) {
        if (checked[id]) delete checked[id]; else checked[id] = true;
        draw();
        var status = box.querySelector(".qd-ck-status");
        if (status) status.textContent = "저장하지 못했어요: " + (err && err.message ? err.message : err);
      });
    });
    draw();
    return box;
  }

  window.cblQuantityChecklist = { render: render, merge: merge };
})();
