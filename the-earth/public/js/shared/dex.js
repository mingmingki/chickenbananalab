// 도감 목록 — 서버(server/sim/joy.js)와 화면(ui/joy.js)이 같이 쓴다.
//  · 짐승·새·벌레·나무·물은 지구에서 눌러 보면 적힌다 (이름은 fauna.js SPECIES, flora.js 나무 종류와 같다).
//  · 물고기는 낚시로, 보물은 '오늘의 보물찾기'로 모은다.
//  · h: 아직 못 찾은 칸에 보여 줄 '어디서 만날까'
export const DEX = [
  { k: 'beast', name: '짐승', icon: '🐾', how: '마을 가까이 내려가 짐승을 눌러 보세요', items: {
    dog: { n: '개', h: '집 앞마당' }, cat: { n: '고양이', h: '집 둘레 (고대 문명부터)' }, cow: { n: '소', h: '목장' }, pig: { n: '돼지', h: '목장' }, sheep: { n: '양', h: '목장' },
    goat: { n: '염소', h: '목장' }, horse: { n: '말', h: '목장 (고대 문명부터)' }, buffalo: { n: '물소', h: '더운 아시아의 목장' }, llama: { n: '라마', h: '안데스 높은 산의 목장' },
    deer: { n: '사슴', h: '마을 밖 숲' }, boar: { n: '멧돼지', h: '마을 밖 숲' }, rabbit: { n: '토끼', h: '마을 밖 풀숲' }, squirrel: { n: '다람쥐', h: '숲속 (아주 작다)' }, fox: { n: '여우', h: '마을 밖 들' },
    bear: { n: '곰', h: '온대의 깊은 숲' }, wolf: { n: '늑대', h: '눈 덮인 땅의 들' }, reindeer: { n: '순록', h: '눈 덮인 땅' }, arcticfox: { n: '북극여우', h: '눈 덮인 땅' }, polarbear: { n: '북극곰', h: '눈 덮인 바닷가' },
    camel: { n: '낙타', h: '사막' }, elephant: { n: '코끼리', h: '더운 아프리카·인도' }, zebra: { n: '얼룩말', h: '아프리카 들판' }, antelope: { n: '영양', h: '아프리카 들판' }, monkey: { n: '원숭이', h: '더운 숲' } } },
  { k: 'bird', name: '새와 벌레', icon: '🐦', how: '마을 위를 나는 새나 꽃밭의 벌레를 눌러 보세요', items: {
    chicken: { n: '닭', h: '집 앞마당 (산업 혁명까지)' }, duck: { n: '오리', h: '논' }, egret: { n: '백로', h: '논' }, sparrow: { n: '참새', h: '마을 하늘' }, crow: { n: '까마귀', h: '마을 하늘' }, hawk: { n: '매', h: '높은 하늘에 혼자' },
    magpie: { n: '까치', h: '동아시아 마을' }, gull: { n: '갈매기', h: '바닷가 마을' }, swallow: { n: '제비', h: '여름 하늘' }, goose: { n: '기러기', h: '가을·겨울 하늘 높이' }, parrot: { n: '앵무새', h: '더운 나라' }, pigeon: { n: '비둘기', h: '산업 혁명 뒤 도시 광장' },
    butterfly: { n: '나비', h: '봄·여름 꽃밭' }, bee: { n: '벌', h: '봄·여름 꽃밭' }, dragonfly: { n: '잠자리', h: '여름·가을 물가' } } },
  { k: 'plant', name: '나무와 물', icon: '🌳', how: '마을 둘레의 나무와 물을 눌러 보세요', items: {
    pine: { n: '소나무', h: '서늘한 숲' }, broad: { n: '참나무', h: '온대 숲' }, birch: { n: '자작나무', h: '추운 숲' }, poplar: { n: '버드나무', h: '물가' }, palm: { n: '야자나무', h: '더운 나라' }, bush: { n: '덤불', h: '들판' },
    river: { n: '강', h: '강가 마을' }, sea: { n: '바다', h: '바닷가 마을' }, lake: { n: '호수', h: '호숫가 마을' } } },
  { k: 'fish', name: '물고기', icon: '🐟', how: '오늘의 놀이에서 낚시를 해 보세요', items: {
    minnow: { n: '송사리', h: '강·호수' }, crucian: { n: '붕어', h: '강·호수' }, loach: { n: '미꾸라지', h: '강·호수' }, crayfish: { n: '가재', h: '맑은 강' }, carp: { n: '잉어', h: '강·호수' }, catfish: { n: '메기', h: '강·호수 (드물다)' }, trout: { n: '송어', h: '차가운 강' }, eel: { n: '장어', h: '강 (드물다)' }, turtle: { n: '자라', h: '강·호수 (아주 드물다)' },
    mackerel: { n: '고등어', h: '바다' }, bream: { n: '도미', h: '바다' }, flounder: { n: '광어', h: '바다' }, crab: { n: '꽃게', h: '바다' }, squid: { n: '오징어', h: '바다' }, octopus: { n: '문어', h: '바다 (드물다)' }, tuna: { n: '참치', h: '바다 (아주 드물다)' },
    boot: { n: '헌 신발', h: '어디서나… 뜻밖에' }, gold: { n: '황금 잉어', h: '전설. 소원을 들어준다고 한다' } } },
  { k: 'relic', name: '보물', icon: '💎', how: '오늘의 보물찾기에서 하루에 하나씩 나와요', items: {
    axe: { n: '첫 돌도끼', d: '누군가 처음으로 손에 쥔 도구.' }, shell: { n: '조개 목걸이', d: '바다에서 아주 먼 곳에서 나왔다. 누가 여기까지 가져왔을까.' }, amber: { n: '호박 속 벌레', d: '나뭇진에 갇혀 수천만 년을 잤다.' }, star: { n: '별똥별 조각', d: '하늘에서 떨어진 쇠. 손에 쥐면 차갑다.' },
    flute: { n: '뼈 피리', d: '지금도 소리가 난다. 아주 오래된 노래.' }, mirror: { n: '청동 거울', d: '마지막으로 비친 얼굴은 누구였을까.' }, map: { n: '낡은 지도', d: '지금은 없는 마을이 그려져 있다.' }, footprint: { n: '공룡 발자국', d: '사람보다 훨씬 먼저 여기를 걸었다.' },
    pearl: { n: '검은 진주', d: '깊은 바다가 천천히 만든 것.' }, doll: { n: '토기 인형', d: '웃고 있다. 아이의 장난감이었을지도.' }, ruby: { n: '붉은 보석', d: '불빛에 비추면 안에 작은 불이 산다.' }, seed: { n: '씨앗 항아리', d: '심으면 아직도 싹이 튼다.' },
    ring: { n: '금반지', d: '안쪽에 두 사람의 표시가 새겨져 있다.' }, flower: { n: '얼음 속 꽃', d: '피어 있던 그대로 얼었다.' }, coin: { n: '이름 모를 동전', d: '어느 나라 것인지 아무도 모른다.' }, letter: { n: '병 속의 편지', d: '“이걸 읽는 사람에게, 안녕.”' } } },
];
export const DEX_TOTAL = DEX.reduce((t, c) => t + Object.keys(c.items).length, 0);
/** 종류 이름(sp) → 도감 분류 */
export const DEX_CAT = Object.fromEntries(DEX.flatMap(c => Object.keys(c.items).map(k => [k, c.k])));
export const dexItem = k => DEX.find(c => c.k === DEX_CAT[k])?.items[k] || null;
/** 모은 수에 따른 선물: [몇 가지, 별, 속삭임] */
export const DEX_STEPS = [[5, 1, 1], [10, 2, 1], [18, 3, 1], [28, 4, 2], [40, 6, 2], [55, 8, 3], [70, 12, 3]];
