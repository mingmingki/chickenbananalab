"""더 넣는 곡(m51부터) → songs2.json.  번호는 바꾸지 않는다(편집 내용에 적히는 이름).
   (분위기, 이름, 빠르기, 조, 만들 때 쓰는 글, 목록에 보이는 악기[, 한 마디 박자])"""
import json, sys
END = ', clean professional mix, instrumental, no vocals'
L = [
 # 밝은 일상
 ('bright', '빨래 끝', 110, 'E major', 'fresh light acoustic pop, bright strummed guitar, soft tambourine, warm bass, glockenspiel melody, clean sunny day, daily life vlog background music', '통기타, 탬버린, 종소리'),
 ('bright', '자전거 타고', 122, 'D major', 'breezy indie pop, jangly guitar, bouncy bass, light drums, whistle-like synth melody, riding a bicycle in spring, vlog background music', '전기 기타, 통통 튀는 베이스'),
 ('bright', '도시락 소풍', 100, 'G major', 'happy ukulele and acoustic guitar, soft shaker, melodica melody, picnic in the park, warm friendly background music', '우쿨렐레, 멜로디카, 셰이커'),
 ('bright', '새 옷 입고', 116, 'A major', 'stylish light funk pop, clean rhythm guitar, finger snaps, round bass, electric piano, fashion lookbook background music', '리듬 기타, 손가락 튕기기, 전자 피아노'),
 ('bright', '장 보러 가요', 108, 'F major', 'cheerful retro pop, organ, pizzicato bass, brushed drums, light brass, shopping and grocery vlog background music', '오르간, 가벼운 금관'),
 ('bright', '화분에 물 주기', 92, 'C major', 'soft happy acoustic, nylon guitar, marimba, light percussion, plants and home garden background music', '나일론 기타, 마림바'),
 ('bright', '좋은 소식', 114, 'B-flat major', 'optimistic piano pop, bouncy piano chords, claps, warm strings, light drums, good news background music', '피아노, 손뼉, 현악기'),
 ('bright', '동네 한 바퀴', 102, 'E-flat major', 'friendly acoustic swing, guitar, upright bass, brushed drums, harmonica melody, neighborhood walk background music', '하모니카, 콘트라베이스'),
 # 잔잔한
 ('calm', '편지', 70, 'D major', 'tender felt piano with soft cello, slow and intimate, warm room, writing a letter, calm background music', '부드러운 피아노, 첼로'),
 ('calm', '아침 안개', 68, 'G major', 'quiet acoustic guitar and airy pads, slow fingerpicking, soft morning mist, peaceful background music', '통기타, 옅은 신시사이저'),
 ('calm', '책 읽는 시간', 76, 'F major', 'calm solo piano with gentle melody, simple and warm, reading and thinking, quiet background music', '피아노 독주'),
 ('calm', '물결', 72, 'A major', 'flowing piano arpeggios, soft strings, calm river, serene and clear, slow background music', '흐르는 피아노, 현악기'),
 ('calm', '늦가을', 74, 'D minor', 'melancholic acoustic guitar and soft violin, slow, falling leaves, autumn background music', '통기타, 바이올린'),
 ('calm', '작은 위로', 66, 'E major', 'comforting ambient piano, warm pads, very soft and slow, gentle hope, healing background music', '피아노, 따뜻한 신시사이저'),
 # 로파이
 ('lofi', '창문에 빗방울', 76, 'G minor', 'rainy lo-fi hip hop, soft electric piano, dusty drums, warm bass, mellow and sleepy, study background music', '전자 피아노, 먼지 낀 드럼'),
 ('lofi', '고양이 낮잠', 72, 'C major', 'cozy lo-fi, soft guitar chords, gentle music box, lazy drums, warm bass, sleepy cat afternoon background music', '기타, 오르골, 느긋한 드럼'),
 ('lofi', '야간 편의점', 86, 'A minor', 'night city lo-fi hip hop, smooth rhodes, saxophone phrases, laid back drums, deep bass, background music', '색소폰, 전자 피아노'),
 ('lofi', '코딩하는 밤', 82, 'E minor', 'focused lo-fi electronic beat, soft synth plucks, steady drums, warm sub bass, coding at night background music', '신시사이저, 고른 드럼'),
 ('lofi', '오래된 테이프', 78, 'D major', 'nostalgic lo-fi, warbly tape piano, soft vinyl texture, slow boom bap drums, bittersweet background music', '테이프 피아노, 느린 비트'),
 ('lofi', '한강 바람', 90, 'F major', 'chill lo-fi r&b, clean guitar licks, warm electric piano, crisp soft drums, evening riverside background music', '기타, 전자 피아노, 비트'),
 # 신나는
 ('up', '운동 시작', 130, 'F minor', 'powerful gym workout electronic, heavy kick, gritty synth bass, rising builds, aggressive drop, training background music', '강한 킥, 신시사이저 베이스'),
 ('up', '드리프트', 145, 'C-sharp minor', 'drift phonk instrumental, distorted 808 bass, cowbell melody, fast hi hats, dark car edit background music', '카우벨, 일그러진 베이스'),
 ('up', '롤러코스터', 126, 'D major', 'bright future bass, colorful synth chords, punchy drums, playful melodic drop, happy energetic background music', '밝은 신시사이저, 펀치 드럼'),
 ('up', '디스코 볼', 118, 'E minor', 'classic disco, string stabs, funky guitar, octave bass, four on the floor, dance floor background music', '현악기, 펑키 기타, 옥타브 베이스'),
 ('up', '시티팝 드라이브', 108, 'A major', 'japanese style city pop, bright electric piano, slap bass, chorus guitar, smooth drums, night highway background music', '슬랩 베이스, 전자 피아노'),
 ('up', '라틴의 밤', 100, 'A minor', 'latin reggaeton beat, spanish guitar, brass, warm bass, dance rhythm, summer night background music', '스페인 기타, 금관, 라틴 리듬'),
 ('up', '스케이트보드', 160, 'G major', 'fast skate punk rock, bright distorted guitars, energetic drums, driving bass, extreme sports background music', '전기 기타, 빠른 드럼'),
 ('up', '빛의 속도', 174, 'A minor', 'liquid drum and bass, fast breakbeats, deep bass, airy pads, emotional synth melody, speed background music', '빠른 브레이크비트, 깊은 베이스'),
 ('up', '무대 위로', 128, 'G minor', 'festival big room house, massive synth lead, snare build ups, huge kick, crowd energy background music', '큰 신시사이저, 스네어 빌드업'),
 ('up', '언박싱', 112, 'E-flat major', 'modern bouncy hip hop pop, plucky synth, 808 bass, snaps, confident and fun, unboxing short video background music', '플럭 신시사이저, 808 베이스'),
 # 회사·제품
 ('work', '깔끔한 화면', 112, 'G major', 'clean modern app demo music, soft plucks, light kick, airy pads, simple bright piano, product tour background music', '플럭, 옅은 신시사이저'),
 ('work', '함께 만드는 일', 104, 'D major', 'warm inspiring acoustic corporate, acoustic guitar, piano, soft claps, strings, teamwork and people background music', '통기타, 피아노, 현악기'),
 ('work', '숫자로 보기', 116, 'A minor', 'steady data report music, pulsing marimba, minimal electronic drums, soft bass, neutral and smart, infographic background music', '마림바, 간결한 비트'),
 ('work', '건축가의 책상', 96, 'E major', 'elegant architecture showcase, modern piano, deep soft bass, slow electronic beat, wide pads, real estate and interior background music', '피아노, 깊은 베이스'),
 ('work', '공장 불빛', 122, 'C minor', 'industrial documentary, metallic percussion, driving synth pulse, low strings, manufacturing and engineering background music', '금속 타악기, 신시사이저'),
 ('work', '약속', 90, 'B-flat major', 'trustworthy calm corporate, warm piano, soft strings, gentle pulse, medical finance and public service background music', '피아노, 현악기, 고른 맥박'),
 # 웅장한
 ('grand', '바람의 언덕', 88, 'D major', 'sweeping cinematic adventure, soaring strings, french horns, flutes, wide landscape, epic journey background music', '현악기, 호른, 플루트'),
 ('grand', '용의 산', 110, 'C minor', 'dark epic fantasy battle, heavy war drums, low brass, fast strings, fierce, game boss background music', '전쟁북, 낮은 금관'),
 ('grand', '첫 우승', 96, 'B-flat major', 'victorious orchestral anthem, brass fanfare, timpani, bright strings, champions celebration background music', '금관 팡파르, 팀파니'),
 ('grand', '깊은 바다', 70, 'E minor', 'majestic ocean documentary score, deep strings, slow horns, harp, shimmering textures, nature film background music', '낮은 현악기, 호른, 하프'),
 ('grand', '예고편', 100, 'F minor', 'modern movie teaser, deep hits, rising strings, ticking pulse, huge final climax, trailer background music', '큰 타격음, 점점 커지는 현악기'),
 # 감동
 ('touch', '엄마의 부엌', 72, 'G major', 'warm nostalgic piano, soft acoustic guitar, gentle strings, family love, tender emotional background music', '피아노, 통기타, 현악기'),
 ('touch', '첫걸음마', 78, 'C major', 'sweet emotional piano with music box, soft strings, baby growing up, family video background music', '피아노, 오르골'),
 ('touch', '기다림', 68, 'B minor', 'sad cinematic piano and cello, lonely slow melody, soft reverb, longing, emotional drama background music', '피아노, 첼로'),
 ('touch', '우리의 계절', 84, 'E-flat major', 'romantic piano ballad, warm strings, soft drums, love story, couple video background music', '피아노, 현악기, 부드러운 드럼'),
 ('touch', '끝까지', 88, 'D minor', 'inspiring emotional build, piano ostinato, strings, big drums entering, struggle to victory, documentary background music', '반복되는 피아노, 큰북'),
 ('touch', '안녕, 다시', 76, 'A major', 'bittersweet farewell, acoustic guitar and piano, soft pads, hopeful ending, goodbye background music', '통기타, 피아노'),
 # 재미있는
 ('fun', '몰래 카메라', 116, 'A minor', 'funny sneaky prank, plucked double bass, clarinet, finger snaps, wood blocks, comic suspense background music', '콘트라베이스, 클라리넷'),
 ('fun', '바보 행진', 120, 'B-flat major', 'silly marching band, tuba, piccolo, snare drum, off beat comedy, goofy parade background music', '튜바, 피콜로, 작은북'),
 ('fun', '뿅뿅 대작전', 150, 'A major', 'fast chiptune action, 8-bit lead, bouncy bass, noise snare, video game level background music', '8비트 게임 소리'),
 ('fun', '젤리 점프', 126, 'F major', 'bubbly cartoon pop, bouncy synth bass, marimba, pops and boings percussion, cute and fun background music', '마림바, 통통 튀는 베이스'),
 ('fun', '허당 탐정', 108, 'E minor', 'comic detective jazz, walking bass, muted trumpet, vibraphone, brushed drums, playful mystery background music', '비브라폰, 약음 트럼펫'),
 # 긴장
 ('dark', '골목 끝', 90, 'E minor', 'tense urban thriller, dark synth pulse, deep drums, metallic hits, chase in the night background music', '어두운 신시사이저, 깊은 북'),
 ('dark', '오래된 집', 62, 'B minor', 'haunted house horror, creaking textures, detuned music box, low drones, ghost story background music', '어긋난 오르골, 낮은 울림'),
 ('dark', '마지막 문제', 110, 'D minor', 'quiz show tension, pulsing low strings, ticking percussion, suspense synth, final question background music', '똑딱 소리, 낮은 현악기'),
 ('dark', '미제 사건', 84, 'F minor', 'cold case documentary, dark piano motif, sub bass, slow electronic pulse, uneasy strings, mystery background music', '어두운 피아노, 불안한 현악기'),
 ('dark', '폭풍 전', 100, 'G minor', 'ominous cinematic tension, slow building drums, low brass swells, dissonant strings, disaster documentary background music', '낮은 금관, 커지는 북'),
 ('dark', '잠입', 118, 'C minor', 'stealth spy action, muted guitar, bongos, low bass, sharp brass accents, secret agent background music', '봉고, 뮤트 기타, 금관'),
 # 여행·계절
 ('trip', '봄 벚꽃', 98, 'D major', 'light spring pop, soft piano, acoustic guitar, airy flute, gentle drums, cherry blossoms background music', '피아노, 플루트, 통기타'),
 ('trip', '제주 바람', 94, 'G major', 'relaxed island acoustic, ukulele, soft hand percussion, warm guitar, sea breeze, travel vlog background music', '우쿨렐레, 손북'),
 ('trip', '유럽 골목', 112, 'A minor', 'charming french musette, accordion, acoustic guitar, upright bass, european street travel background music', '아코디언, 콘트라베이스'),
 ('trip', '밤 비행기', 86, 'F-sharp minor', 'dreamy night flight, soft synth arpeggio, slow beat, warm bass, city lights below, travel background music', '신시사이저 아르페지오'),
 ('trip', '사막 별', 92, 'D minor', 'middle eastern inspired travel, oud, frame drums, airy flute, warm drone, desert night background music', '우드, 프레임 드럼, 플루트'),
 ('trip', '단풍 기차', 104, 'C major', 'gentle folk travel, acoustic guitar, banjo, soft violin, brushed drums, autumn train ride background music', '통기타, 밴조, 바이올린'),
 # 카페·재즈
 ('cafe', '라떼 아트', 92, 'E-flat major', 'smooth cafe jazz trio, soft piano, upright bass, brushed drums, relaxed warm coffee shop background music', '피아노 트리오'),
 ('cafe', '비 오는 재즈', 80, 'C minor', 'slow late evening jazz ballad, tenor saxophone, piano, brushes, upright bass, rainy cafe background music', '테너 색소폰, 피아노'),
 ('cafe', '브런치', 124, 'F major', 'light bossa jazz, nylon guitar, flute, soft percussion, brunch restaurant background music', '나일론 기타, 플루트'),
 ('cafe', '빵 굽는 아침', 132, 'G major', 'happy swing jazz, clarinet, acoustic guitar, upright bass, light drums, bakery morning background music', '클라리넷, 스윙 기타'),
 ('cafe', '와인 한 잔', 88, 'B-flat major', 'elegant lounge jazz, electric guitar, warm organ, soft drums, wine bar background music', '재즈 기타, 오르간'),
 ('cafe', '피아노 바', 104, 'D-flat major', 'classy solo jazz piano, light swing, tasteful chords, hotel lounge background music', '재즈 피아노 독주'),
 ('cafe', '느린 토요일', 84, 'A major', 'neo soul groove, warm electric piano, smooth bass, soft drums, mellow guitar, lazy weekend background music', '전자 피아노, 소울 비트'),
 # 축하·명절
 ('event', '생일 축하해', 120, 'C major', 'joyful birthday party pop, bright piano, claps, bells, bouncy drums, celebration background music', '피아노, 손뼉, 종소리'),
 ('event', '결혼식', 76, 'D major', 'romantic wedding music, elegant strings, harp, soft piano, graceful and warm, ceremony background music', '현악기, 하프, 피아노'),
 ('event', '설날 아침', 106, 'G major', 'cheerful Korean traditional fusion, gayageum, janggu, small gong, haegeum melody, festive new year background music', '가야금과 장구 느낌, 명절 인사'),
 ('event', '크리스마스 불빛', 112, 'B-flat major', 'happy Christmas pop, sleigh bells, brass, piano, warm strings, festive holiday shopping background music', '썰매 방울, 금관, 피아노'),
 ('event', '카운트 텐', 128, 'E major', 'new year countdown party, rising synths, big drums, bright chords, fireworks moment, celebration background music', '커지는 신시사이저, 큰 드럼'),
 ('event', '시상식', 104, 'E-flat major', 'glamorous award show, big band brass, sweeping strings, timpani, elegant grand entrance background music', '빅밴드 금관, 현악기'),
 ('event', '운동회', 136, 'F major', 'cheerful school sports day, marching drums, trumpets, claps, fast and bright, team cheering background music', '트럼펫, 행진 북'),
 ('event', '개업 축하', 118, 'A major', 'bright grand opening music, funky brass, claps, piano, groovy bass, store opening promotion background music', '펑키 금관, 피아노'),
 # 뉴스·정보
 ('news', '오늘의 뉴스', 120, 'C minor', 'serious news broadcast theme, driving strings, brass hits, electronic pulse, headline background music', '현악기, 금관, 전자 맥박'),
 ('news', '한눈에 정리', 108, 'D major', 'light explainer music, muted guitar, soft kick, plucky synth, friendly and clear, tips and information background music', '뮤트 기타, 플럭'),
 ('news', '경제 이야기', 114, 'G minor', 'modern business news, pulsing synth, light percussion, low piano, stock market and economy background music', '신시사이저, 낮은 피아노'),
 ('news', '부동산 소식', 100, 'F major', 'neutral informative background, soft electric piano, steady light beat, warm bass, property and housing information background music', '전자 피아노, 가벼운 비트'),
 ('news', '과학 상식', 116, 'B minor', 'curious science explainer, bubbling synth arpeggios, pizzicato strings, soft beat, discovery background music', '아르페지오, 피치카토'),
 ('news', '속보', 132, 'E minor', 'urgent breaking news, fast staccato strings, strong pulse, deep drums, tense and important background music', '빠른 현악기, 깊은 북'),
 ('news', '안전 제일', 106, 'A major', 'steady instructional video music, clean guitar, simple drums, warm synth, safety training and guide background music', '맑은 기타, 단순한 드럼'),
 # 국악·옛이야기
 ('old', '달밤 가야금', 68, 'D minor', 'solo gayageum, slow Korean traditional melody, soft wind ambience pad, moonlit night, calm background music', '가야금 느낌의 독주'),
 ('old', '장터', 118, 'G major', 'lively Korean folk market, janggu, kkwaenggwari, taepyeongso-like reed, clapping rhythm, festive background music', '장구와 태평소 느낌, 흥겨운 장터'),
 ('old', '대금 소리', 60, 'A minor', 'meditative daegeum bamboo flute, deep drone, soft gong, mountain temple, slow Korean traditional background music', '대금 느낌, 고요한 울림'),
 ('old', '옛날 옛적에', 88, 'E minor', 'storytelling Korean folklore, haegeum melody, gayageum plucks, light percussion, mysterious and warm background music', '해금과 가야금 느낌'),
 ('old', '장군의 길', 104, 'D minor', 'epic Korean historical drama, big buk drums, taepyeongso, low strings, battle march background music', '큰북, 태평소 느낌, 현악기'),
 ('old', '조선 힙합', 92, 'A minor', 'Korean traditional hip hop fusion, gayageum riff, boom bap drums, deep 808 bass, janggu accents, stylish background music', '가야금 느낌에 힙합 비트'),
 # 아이·동화
 ('kids', '아기 곰', 104, 'C major', 'cute nursery tune, xylophone, soft tuba, light claps, playful simple melody, baby and toddler background music', '실로폰, 튜바'),
 ('kids', '동화책', 84, 'F major', 'magical storybook, celesta, harp, soft strings, flute, fairy tale for children background music', '첼레스타, 하프, 플루트'),
 ('kids', '숫자 놀이', 120, 'G major', 'happy educational kids music, toy piano, ukulele, hand claps, bouncy bass, learning video background music', '장난감 피아노, 우쿨렐레'),
 ('kids', '공룡 친구', 112, 'D major', 'adventurous children music, bassoon, marching drums, playful brass, friendly dinosaurs background music', '바순, 행진 북'),
 ('kids', '자장자장', 60, 'E-flat major', 'soft baby lullaby, music box, warm pad, very slow and quiet, sleeping baby background music', '오르골'),
 ('kids', '강아지 달리기', 144, 'A major', 'fast cute cartoon chase, pizzicato strings, flute, light drums, puppy running background music', '피치카토, 플루트'),
 # 쉼·명상
 ('rest', '깊은 숨', 60, 'C major', 'deep meditation ambient, long warm drones, soft singing bowls, no drums, very slow breathing, relaxation background music', '싱잉볼, 긴 울림'),
 ('rest', '요가 아침', 70, 'D major', 'gentle yoga music, bamboo flute, soft harp, warm pads, light hand percussion, calm morning background music', '대나무 피리, 하프'),
 ('rest', '잠드는 바다', 60, 'F major', 'sleep music, slow ocean-like pads, very soft piano notes, dark and warm, deep sleep background music', '느린 피아노, 물결 같은 소리'),
 ('rest', '숲속 온천', 66, 'G major', 'spa music, koto-like plucks, water-like bells, airy pads, slow and warm, relaxation background music', '맑은 현 소리, 종'),
 ('rest', '하얀 방', 64, 'A major', 'minimal ambient piano, long reverb, spacious silence, pure and calm, mindfulness background music', '여백이 많은 피아노'),
]
S = [{'id': f'm{i + 51}', 'name': n[1], 'group': n[0], 'bpm': n[2], 'key': n[3], 'say': n[4] + END, 'ko': n[5], 'len': 120, 'seeds': [201, 202]} for i, n in enumerate(L)]
old = {s['name'] for s in json.load(open(sys.argv[1])) if int(s['id'][1:]) <= 50}
assert len({s['name'] for s in S} | old) == len(S) + len(old), [s['name'] for s in S if s['name'] in old]
open(sys.argv[2], 'w').write(json.dumps(S, ensure_ascii=False, indent=1)); print(len(S), S[-1]['id'])
