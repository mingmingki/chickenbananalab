// Writes numbers, units and short English names the way a Korean says them, so the voice does not stumble over them.
const ONES = ["", "일", "이", "삼", "사", "오", "육", "칠", "팔", "구"], BIG = ["", "만", "억", "조", "경"], OWN = ["", "하나", "둘", "셋", "넷", "다섯", "여섯", "일곱", "여덟", "아홉"], OWN_SHORT = ["", "한", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉"], TENS = ["", "열", "스물", "서른", "마흔", "쉰", "예순", "일흔", "여든", "아흔"], SINGLE = ["공", ...ONES.slice(1)];
/** 1,234 → 천이백삼십사 */
export function sino(s) {
  s = String(s).replace(/\D/g, "").replace(/^0+(?=\d)/, ""); if (s === "0") return "영"; if (s.length > 20) return digits(s); const out = [];
  for (let g = 0; s.length; g++) { const part = s.slice(-4).padStart(4, "0"); s = s.slice(0, -4); if (part === "0000") continue; let t = ""; [...part].forEach((c, i) => { const n = +c, unit = ["천", "백", "십", ""][i]; if (n) t += (n === 1 && unit ? "" : ONES[n]) + unit; }); if (g === 1 && t === "일") t = ""; out.unshift(t + BIG[g]); }
  return out.join(" ");
}
/** Digit by digit: 010 → 공일공 */
export const digits = s => [...String(s)].map(c => SINGLE[+c]).join("");
/** 3 (개) → 세, 21 (살) → 스물한. Above 99 only the last part is said this way. */
export function own(n, short = true) { if (n >= 200) return sino(n); const head = n >= 100 ? "백" : "", r = n % 100, t = Math.floor(r / 10), o = r % 10; if (!r) return head; return head + (r === 20 && short ? "스무" : TENS[t] + (short ? OWN_SHORT : OWN)[o]); }
const point = (a, b) => `${sino(a)} 점 ${digits(b).replace(/공/g, "영")}`, number = s => { const [a, b] = s.replace(/,/g, "").split("."); return b ? point(a, b) : sino(a); };

// Units that are said as words. Longer ones first.
const UNITS = { "km/h": "킬로미터", "m/s": "미터 퍼 세컨드", "㎢": "제곱킬로미터", "㎡": "제곱미터", "m²": "제곱미터", m2: "제곱미터", "㎥": "세제곱미터", "m³": "세제곱미터", m3: "세제곱미터", km: "킬로미터", "㎞": "킬로미터", cm: "센티미터", "㎝": "센티미터", mm: "밀리미터", "㎜": "밀리미터", kg: "킬로그램", "㎏": "킬로그램", mg: "밀리그램", ml: "밀리리터", mL: "밀리리터", "㎖": "밀리리터", kcal: "킬로칼로리", GB: "기가바이트", MB: "메가바이트", KB: "킬로바이트", TB: "테라바이트", kW: "킬로와트", MPa: "메가파스칼", kN: "킬로뉴턴", Hz: "헤르츠", kHz: "킬로헤르츠", fps: "프레임", px: "픽셀", "℃": "도", "°C": "도", "°": "도", "%p": "퍼센트포인트", "%": "퍼센트", "％": "퍼센트", "‰": "퍼밀", m: "미터", g: "그램", L: "리터", "ℓ": "리터", W: "와트", V: "볼트", "₩": "원", "$": "달러", "€": "유로" };
const UNIT = Object.keys(UNITS).sort((a, b) => b.length - a.length).map(u => u.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&")).join("|");
// Things that are counted with 하나, 둘, 셋. `top`: up to which number people do so.
const COUNT = { "시간": 20, "가지": 99, "개": 99, "명": 99, "분이서": 99, "사람": 99, "살": 99, "마리": 99, "장": 99, "권": 99, "병": 99, "잔": 99, "벌": 99, "켤레": 99, "그루": 99, "송이": 99, "군데": 99, "곳": 99, "달": 99, "채": 99, "척": 99, "배": 10, "줄": 99, "판": 20, "조각": 99, "그릇": 99, "스푼": 20, "숟가락": 20, "숟갈": 20, "큰술": 20, "작은술": 20, "컵": 20, "봉지": 99, "봉": 20, "통": 20, "포기": 99, "쌍": 99, "팀": 20, "끼": 20, "바퀴": 20, "걸음": 99, "방울": 99, "모금": 20, "자루": 99, "상자": 99, "박스": 99, "묶음": 99, "세트": 20, "마디": 20, "단어": 99, "문장": 99, "클립": 20, "컷": 20, "번째": 99, "시": 12, "대": 99, "번": 20, "차례": 20, "해": 20 };
const COUNTS = Object.keys(COUNT).sort((a, b) => b.length - a.length).join("|");
// What follows these numbers is a name, not a count: 3번 출구, 2번 문제.
const NAMED = /^(\s*(출구|버스|문제|타자|국도|홈|승강장|선수|게이트|트랙|카메라|마이크|방|칸|선|척추|교향곡)|(은|는|이|을|를|으로|입니다|이에요|예요)(?=[\s,.!?]|$)|\s*([,.:)!?]|$))/, OFTEN = /(하루|매일|매주|일주일|한 ?달|일 ?년|주|총|최소|최대|딱|벌써|모두|각각|다시|연속)(에|에만|으로)?\s*$/;
const LETTER = { A: "에이", B: "비", C: "씨", D: "디", E: "이", F: "에프", G: "지", H: "에이치", I: "아이", J: "제이", K: "케이", L: "엘", M: "엠", N: "엔", O: "오", P: "피", Q: "큐", R: "알", S: "에스", T: "티", U: "유", V: "브이", W: "더블유", X: "엑스", Y: "와이", Z: "제트" };
const WORDS = { "3D": "쓰리디", "2D": "투디", "4D": "포디", "2K": "투케이", "4K": "포케이", "8K": "에이트케이", "5G": "파이브지", "4G": "포지", "6G": "식스지", OK: "오케이", VS: "대", "K-POP": "케이팝", KPOP: "케이팝", "K-푸드": "케이푸드", "WI-FI": "와이파이", WIFI: "와이파이", NASA: "나사", IKEA: "이케아", UFO: "유에프오", ASAP: "에이에스에이피", "1:1": "일대일", "24/7": "이십사 시간 내내", APP: "앱", ZOOM: "줌", VLOG: "브이로그", KAKAO: "카카오", NAVER: "네이버", GOOGLE: "구글", YOUTUBE: "유튜브", INSTAGRAM: "인스타그램", TIKTOK: "틱톡", IPHONE: "아이폰", IPAD: "아이패드", ANDROID: "안드로이드", WINDOWS: "윈도우", SAMSUNG: "삼성", CHATGPT: "챗지피티", AUTOCAD: "오토캐드", CAD: "캐드", BIM: "빔", CUT: "컷", EMAIL: "이메일", "E-MAIL": "이메일" };
// Capital letters that are words. The voice knows how to say them.
const PLAIN = new Set("NEW SALE BEST OPEN LOVE GOOD STOP START HOT TOP ART BIG FREE EVENT HOME CAFE MENU SHOP LIVE NOW ON OFF IN OUT UP GO NO YES THE AND FOR YOU ME WE ALL ONE TWO DAY BOY GIRL KING QUEEN TIP TIPS SHOW GAME TEAM CLUB MUSIC STAR PLAY WOW HI BYE HELLO BABY FUN RUN ICE TEA MILK RED BLUE PINK GOLD BLACK WHITE SPECIAL STORY REAL MAX MINI PRO PLUS AIR".split(" "));
const RATIOS = new Set(["9:16", "16:9", "4:3", "3:4", "1:1", "4:5", "5:4", "21:9", "3:2", "2:3"]);
// Said with another end than the number has: 6월 유월, 10월 시월.
const month = n => (n === 6 ? "유월" : n === 10 ? "시월" : sino(n) + "월");

/** A Korean text with everything written out. Words in small English letters stay as they are. */
export function spell(text) {
  let t = ` ${text.normalize("NFC")} `;
  t = t.replace(/https?:\/\/(www\.)?/gi, "").replace(/&/g, " 앤 ").replace(/[‘’]/g, "'").replace(/[“”]/g, '"').replace(/[•·∙]/g, ", ").replace(/…|\.{3,}/g, "...").replace(/[~∼〜～]+(?=[\s.!?,]|$)/g, "");
  t = t.replace(/(?<![A-Za-z0-9])(24\/7|1:1|[2-8][DKG]|K-(?:POP|pop|Pop|푸드)|Wi-?Fi|WI-?FI|E-?mail|e-mail)(?![A-Za-z0-9])/g, w => WORDS[w.toUpperCase()] || w);
  // Telephone numbers, and other rows of digits with a line between them.
  t = t.replace(/(?<![\d.,-])(\+?\d{2,4})[-–](\d{3,4})[-–](\d{4})(?![\d-])/g, (_, a, b, c) => `${digits(a.replace("+", ""))}, ${digits(b)}, ${digits(c)}`).replace(/(?<![\d.,-])(1[5-9]\d\d)-(\d{4})(?![\d-])/g, (_, a, b) => `${digits(a)}, ${digits(b)}`).replace(/(?<![\d.,-])0(\d{1,2})[-) ]\s?(\d{3,4})-(\d{4})(?![\d-])/g, (_, a, b, c) => `공${digits(a)}, ${digits(b)}, ${digits(c)}`);
  t = t.replace(/(?<![\d.])((?:19|20)\d\d)[.\-/]\s?(0?[1-9]|1[0-2])[.\-/]\s?(0?[1-9]|[12]\d|3[01])(?!\d)\.?/g, (_, y, m, d) => `${sino(y)}년 ${month(+m)} ${sino(d)}일`);
  t = t.replace(/(?<![\d:])(\d{1,2}):(\d{1,2})(?![\d:])/g, (w, a, b) => (RATIOS.has(w) || b.length < 2 || +b > 59 || +a > 24 ? `${sino(a)} 대 ${sino(b)}` : `${hour(+a)} 시${+b ? " " + sino(b) + "분" : ""}`));
  t = t.replace(/(?<![\d/.])(\d{1,2})\/(\d{1,2})(?![\d/])/g, (w, a, b) => (+a && +a < +b && +b <= 10 ? `${sino(b)}분의 ${sino(a)}` : +a >= 1 && +a <= 12 && +b >= 1 && +b <= 31 ? `${month(+a)} ${sino(b)}일` : `${sino(a)} ${sino(b)}`));
  t = t.replace(/(\d)\s*[~∼〜～–]\s*(?=\d)/g, "$1에서 ").replace(/([₩$€])\s?(\d[\d,]*(?:\.\d+)?)(\s?[만억조])?/g, (_, c, n, u) => `${n}${(u || "").trim()}${UNITS[c]}`);
  t = t.replace(/(?<=[\s(])[-−](\d+(?:\.\d+)?)\s?(도|℃|°C)/g, "영하 $1$2").replace(/(?<=[\s(])[-−](?=\d)/g, "마이너스 ").replace(/(\d)\s?[x×*]\s?(?=\d)/g, "$1 곱하기 ").replace(/(\d)\s?\+\s?(?=\d)/g, "$1 더하기 ").replace(/(\d)\s?=\s?(?=\d)/g, "$1 는 ").replace(/\+(?=\s)/g, " 플러스").replace(/No\.\s?(?=\d)/gi, "넘버 ");
  t = t.replace(/(시속\s?)?(\d[\d,]*(?:\.\d+)?)\s?km\/h/g, (_, a, n) => `시속 ${n} 킬로미터`);
  t = t.replace(new RegExp(`(\\d)\\s?(${UNIT})(?![A-Za-z0-9])`, "g"), (_, n, u) => `${n} ${UNITS[u]}`);
  // Numbers with what is counted.
  t = t.replace(/(?<![\d.,A-Za-z])(\d{1,2})월(?=\s*\d|\s|[에은는이을의부까,.!?])/g, (w, n) => (+n >= 1 && +n <= 12 ? month(+n) : w));
  t = t.replace(new RegExp(`(?<![\\d.,A-Za-z])(\\d{1,3}(?:,\\d{3})*|\\d+)(\\s?)(개월|개국|개년|시리즈|대로|장조|번지|달러|채널|${COUNTS})(?=([^]{0,9}))`, "g"), (w, n, gap, u, rest, at, all) => {
    const v = +n.replace(/,/g, ""), top = COUNT[u], next = rest[0] || "", end = gap + u; if (!top || !v || v > 199 || n[0] === "0") return say(n) + end; const small = v <= top || (top === 99 && v > 100 && v < 200);
    if (!small) return say(n) + end; if (u === "대" && v >= 10 && v % 10 === 0) return say(n) + end; if (u === "번" && ((NAMED.test(rest) && !(/^\s*([,.!?]|$)|^(을|이에요|입니다|예요)/.test(rest) && OFTEN.test(all.slice(0, at)))) || (/[가-힣]/.test(next) && !/[만이의에도씩째을]/.test(next)))) return say(n) + end; if (u === "해" && /^[가-힣]/.test(next) && !/^[동전가]/.test(next)) return say(n) + end; if (u === "시" && /^[가-힣]/.test(next) && !/^[에간쯤경부까정반이면가는은전라]/.test(next)) return say(n) + end;
    if (u === "번째" && v === 1) return "첫" + (gap || " ") + u; return own(v) + (gap || " ") + u;
  });
  t = t.replace(/(\d[\d,]*(?:\.\d+)?)/g, (w, n, i) => { const m = n.match(/^(.*?)([,.]*)$/); return say(m[1]) + m[2]; });
  // Capital letters are said one by one.
  t = t.replace(/(?<![A-Za-z])([A-Za-z][A-Za-z-]*[A-Za-z]|[A-Z])(?![A-Za-z])/g, w => { const u = w.toUpperCase(); if (WORDS[u] && (w === u || w.length > 3)) return WORDS[u]; if (w !== u || w.includes("-") || PLAIN.has(w)) return PLAIN.has(w) ? w.toLowerCase() : w; return w.length <= 5 ? [...w].map(c => LETTER[c]).join("") : w.toLowerCase(); });
  return t.replace(/\s+([,.!?])/g, "$1").replace(/[ \t]+/g, " ").trim();
}
const hour = n => (n >= 1 && n <= 12 ? own(n) : sino(n)), say = n => (/^0\d/.test(n) && !n.includes(".") ? digits(n.replace(/,/g, "")) : number(n));

export const LONGEST = 110;
/** What is said in one breath: sentences, at most `longest` letters. `gap` is the rest after each, in seconds. */
export function sentences(text, longest = LONGEST) {
  const out = [], lines = text.replace(/\r\n?/g, "\n").split("\n");
  lines.forEach((l, i) => {
    l = l.trim(); if (!l) { if (out.length) out[out.length - 1].gap = 0.9; return; } const parts = l.match(/[^.!?。！？…]+(?:[.!?。！？…]+["'”’)\]]*(?=\s|$|[가-힣ぁ-んァ-ヶ一-龥])|[.!?](?=\S)|$)[.!?。！？…"'”’)\]]*/g) || [l], whole = []; for (const p of parts) { const z = whole[whole.length - 1]; if (z && !/[.!?。！？…]["'”’)\]]*\s*$/.test(z)) whole[whole.length - 1] += p; else if (z && (/\d\.$/.test(z) && /^\d/.test(p) || /[A-Za-z]\.$/.test(z) && /^[a-z0-9]/i.test(p))) whole[whole.length - 1] += p; else whole.push(p); }
    for (const w of whole) { const s = w.trim(); if (!/[\p{L}\p{N}]/u.test(s)) continue; for (const q of cut(s, longest)) out.push({ text: q.text, gap: q.last ? 0.38 : 0.12 }); } if (out.length && i < lines.length - 1) out[out.length - 1].gap = Math.max(out[out.length - 1].gap, 0.6);
  }); return out;
}
/** A sentence that is too long is cut after a comma, or else between two words. */
function cut(s, longest) { const l = []; while (s.length > longest) { const a = s.slice(0, longest); let i = Math.max(a.lastIndexOf(", "), a.lastIndexOf("、"), a.lastIndexOf("，")); if (i < longest * 0.35) i = a.lastIndexOf(" "); if (i < longest * 0.35) i = longest - 1; l.push({ text: s.slice(0, i + 1).trim() }); s = s.slice(i + 1).trim(); } l.push({ text: s, last: true }); return l; }
/** Roughly how long a text takes to say, in seconds. */
export const guess = (text, speed = 1) => { const s = sentences(text); return s.reduce((n, x) => n + spell(x.text).replace(/[\s,.!?"']/g, "").length / 6.3 + 0.35 + x.gap, 0) / speed; };
