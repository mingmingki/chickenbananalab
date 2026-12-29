// 소개 화면: 보이는 예시 영상만 돌리고, 앱 안의 브라우저에서는 다른 브라우저로 안내한다.
(function () {
  var films = [].slice.call(document.querySelectorAll('.ci-six video,.ci-tall video,.ci-films video'));
  var calm = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (calm || !window.IntersectionObserver) {
    films.forEach(function (v) { if (!v.closest('[data-film]')) v.controls = true; });
  } else {
    var eye = new IntersectionObserver(function (list) {
      list.forEach(function (e) {
        if (e.isIntersecting) { var p = e.target.play(); if (p && p.catch) p.catch(function () {}); } else e.target.pause();
      });
    }, { threshold: 0.35 });
    films.forEach(function (v) { eye.observe(v); });
  }

  // 목소리 들어 보기: 한 번에 하나만 난다.
  var sound = null, on = null;
  var hush = function () { if (sound) sound.pause(); if (on) on.setAttribute('aria-pressed', 'false'); on = null; };
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-voice]');
    if (!b) return;
    var same = b === on; quiet(); hush(); if (same) return;
    if (!sound) { sound = new Audio(); sound.addEventListener('ended', hush); sound.addEventListener('error', hush); }
    on = b; b.setAttribute('aria-pressed', 'true'); sound.src = b.getAttribute('data-voice');
    var p = sound.play(); if (p && p.catch) p.catch(function (x) { if (x.name !== 'AbortError') hush(); });
  });

  // 글로 만든 쇼츠: 누르면 처음부터 소리와 함께 돈다. 한 편만 소리가 난다.
  var loud = null;
  var quiet = function () { if (!loud) return; loud.firstElementChild.muted = true; loud.setAttribute('aria-pressed', 'false'); if (calm) loud.firstElementChild.pause(); loud = null; };
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-film]');
    if (!b) return;
    var same = b === loud; quiet(); hush(); if (same) return;
    var v = b.firstElementChild; loud = b; b.setAttribute('aria-pressed', 'true'); v.muted = false; v.currentTime = 0;
    var p = v.play(); if (p && p.catch) p.catch(function (x) { if (x.name !== 'AbortError') quiet(); });
  });

  // 로그인 단추를 누르면 로그인 칸으로 가서 잠깐 표시한다.
  var card = document.getElementById('login');
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a[href="#login"]');
    if (!a || !card) return;
    e.preventDefault();
    card.scrollIntoView({ behavior: calm ? 'auto' : 'smooth', block: 'center' });
    card.classList.remove('is-here'); void card.offsetWidth; card.classList.add('is-here');
    var first = card.querySelector('a,button,summary'); if (first) first.focus({ preventScroll: true });
  });

  // 카카오톡·네이버·인스타그램 같은 앱 안의 브라우저.
  var ua = navigator.userAgent, inside = /KAKAOTALK|NAVER\(inapp|Instagram|FBAN|FBAV|Line\/|DaumApps/i.test(ua);
  var box = document.getElementById('ciApp'), open = document.getElementById('ciAppOpen');
  if (inside && box && open) {
    box.hidden = false;
    var here = location.href.split('#')[0];
    if (/KAKAOTALK/i.test(ua)) open.href = 'kakaotalk://web/openExternal?url=' + encodeURIComponent(here);
    else if (/Android/i.test(ua)) open.href = 'intent://' + here.replace(/^https?:\/\//, '') + '#Intent;scheme=https;action=android.intent.action.VIEW;category=android.intent.category.BROWSABLE;end';
    else {
      open.href = here;
      open.textContent = '주소 복사';
      open.addEventListener('click', function (e) {
        e.preventDefault();
        var done = function () { open.textContent = '복사했습니다. 사파리에 붙여 넣으세요'; };
        if (navigator.clipboard) navigator.clipboard.writeText(here).then(done, function () { prompt('이 주소를 복사하세요', here); }); else prompt('이 주소를 복사하세요', here);
      });
    }
  }
})();
