"""50곡 목록 → songs.json.  번호는 바꾸지 않는다(편집 내용에 적히는 이름)."""
import json, sys
END = ', clean professional mix, instrumental, no vocals'
L = [
 # 밝은 일상
 ('bright', '햇살 산책', 112, 'C major', 'bright cheerful acoustic pop, strummed acoustic guitar, ukulele, hand claps, light drums, warm bass, happy morning walk, everyday vlog background music'),
 ('bright', '주말 아침', 104, 'G major', 'sunny indie folk pop, fingerpicked acoustic guitar, glockenspiel, brushed drums, whistling synth lead, relaxed weekend mood, cafe vlog background music'),
 ('bright', '카페 한 잔', 96, 'F major', 'cozy bossa nova, nylon guitar, soft rhodes piano, upright bass, light shaker and rim clicks, gentle coffee shop background music'),
 ('bright', '집 꾸미기', 108, 'D major', 'playful light pop, pizzicato strings, soft piano, finger snaps, round bass, crisp drums, home and lifestyle video background music'),
 ('bright', '요리하는 날', 118, 'B-flat major', 'cheerful gypsy swing jazz, acoustic rhythm guitar, clarinet melody, upright bass, brushed snare, cooking show background music'),
 ('bright', '우리 강아지', 120, 'A major', 'cute happy pop, ukulele, toy piano, marimba, light claps and kick drum, funny pet video background music'),
 # 잔잔한
 ('calm', '창가의 피아노', 72, 'C major', 'gentle solo piano, soft felt piano, intimate room sound, slow tender melody, calm and warm, reflective background music'),
 ('calm', '느린 오후', 80, 'G major', 'calm acoustic guitar duet, soft fingerpicking, warm pads, no drums, peaceful afternoon, relaxing background music'),
 ('calm', '밤 산책', 76, 'E minor', 'quiet ambient piano with soft synth pads and distant electric guitar swells, slow, night city walk, calm background music'),
 ('calm', '숲의 숨', 65, 'D major', 'peaceful ambient, warm evolving pads, soft bells, airy flute, gentle harp, meditation and nature background music'),
 ('calm', '비 오는 날', 70, 'A minor', 'melancholic calm piano and cello, soft room reverb, slow tempo, rainy day, gentle emotional background music'),
 ('calm', '별 헤는 밤', 68, 'E-flat major', 'dreamy lullaby, music box, soft piano, warm strings pad, slow and tender, starry night background music'),
 # 로파이
 ('lofi', '새벽 작업', 78, 'F major', 'lo-fi hip hop, mellow electric piano chords, soft dusty drums, round bass, vinyl warmth, relaxed study background music'),
 ('lofi', '라디오 켜고', 84, 'D minor', 'jazzy lo-fi hip hop, warm rhodes chords, muted trumpet melody, swinging boom bap drums, upright bass, relaxed background music'),
 ('lofi', '공부 두 시간', 74, 'B-flat major', 'chillhop, soft nylon guitar loop, lazy drums, sub bass, gentle bells, focused study background music'),
 ('lofi', '버스 창밖', 88, 'E minor', 'chill lo-fi beat, clean electric guitar with chorus, warm pads, laid back drums, deep bass, commuting vlog background music'),
 ('lofi', '막차', 72, 'C minor', 'late night lo-fi, dark mellow piano, slow dusty drums, warm sub bass, tape saturation, lonely city background music'),
 # 신나는
 ('up', '달려', 128, 'A minor', 'energetic electro house, punchy four on the floor kick, plucky synth lead, side chained pads, big drop, workout and sports background music'),
 ('up', '금요일 밤', 116, 'B minor', 'funky nu disco, slap bass, rhythm guitar, bright brass stabs, tight drums, feel good party background music'),
 ('up', '점프', 140, 'E minor', 'high energy pop punk rock, distorted electric guitars, driving bass, fast drums, action sports background music'),
 ('up', '네온 거리', 104, 'F-sharp minor', 'retro synthwave, analog arpeggio, gated drums, warm bass, soaring synth lead, night drive background music'),
 ('up', '여름 파티', 124, 'G major', 'uplifting tropical house, marimba pluck lead, bright piano chords, airy synths, bouncy bass, summer party background music'),
 ('up', '골목 비트', 94, 'D minor', 'confident boom bap hip hop, chopped piano loop, hard drums, deep bass, scratches, street style background music'),
 ('up', '쇼츠 한 방', 150, 'C minor', 'modern trap beat, heavy 808 bass, crisp hi hat rolls, dark bell melody, short video hype background music'),
 # 회사·제품
 ('work', '새 제품', 118, 'D major', 'modern corporate, muted electric guitar pulses, piano, soft synth pads, steady drums, optimistic and confident, product introduction background music'),
 ('work', '회사 소개', 110, 'C major', 'inspiring corporate, piano motif, warm strings, light percussion, gradual build, trustworthy and hopeful, company profile background music'),
 ('work', '기술 이야기', 120, 'E minor', 'minimal technology electronic, clean synth arpeggios, soft kick, subtle glitch percussion, deep bass, innovation explainer background music'),
 ('work', '차분한 설명', 100, 'F major', 'soft minimal tutorial background, mellow marimba and muted plucks, light shaker, warm pad, unobtrusive explainer music'),
 ('work', '현장의 하루', 108, 'G major', 'steady motivational pop rock, clean electric guitars, solid drums, warm bass, piano accents, hard working people documentary background music'),
 ('work', '발표 시작', 126, 'A major', 'upbeat event opener, bright synth chords, claps, energetic drums, rising build and drop, conference opening background music'),
 # 웅장한
 ('grand', '큰 문', 90, 'D minor', 'epic cinematic orchestra, powerful brass, driving string ostinato, huge taiko drums, heroic theme, movie trailer background music'),
 ('grand', '정상에서', 80, 'C major', 'uplifting orchestral, soaring strings, french horns, timpani, piano, triumphant slow build, aerial landscape background music'),
 ('grand', '새벽의 기사', 100, 'G minor', 'heroic fantasy adventure orchestra, bold horns melody, marching snare, fast strings, choir-like pads, game background music'),
 ('grand', '우주로', 85, 'B minor', 'cinematic space ambient, deep synth bass, slow orchestral swell, shimmering arpeggios, vast and mysterious, science documentary background music'),
 ('grand', '마지막 승부', 140, 'E minor', 'intense hybrid trailer, distorted synth bass, aggressive percussion, staccato strings, braams, sports final background music'),
 # 감동
 ('touch', '고마워요', 74, 'A-flat major', 'emotional piano and strings ballad, tender melody, gentle build, warm and grateful, wedding and family video background music'),
 ('touch', '졸업', 82, 'D major', 'nostalgic acoustic, piano and acoustic guitar, soft strings, light drums entering later, graduation and memories background music'),
 ('touch', '오래된 사진', 66, 'F major', 'sentimental slow waltz, solo violin and piano, warm vintage tone, old photographs, touching background music'),
 ('touch', '다시 한 걸음', 92, 'E major', 'hopeful cinematic pop, piano, swelling strings, soft electronic drums, building to an uplifting climax, overcoming and hope background music'),
 # 재미있는
 ('fun', '살금살금', 104, 'C minor', 'sneaky comedy, pizzicato strings, bassoon, tiptoe rhythm, finger snaps, muted trumpet, mischievous background music'),
 ('fun', '우당탕', 138, 'F major', 'fast slapstick comedy, tuba, xylophone, banjo, circus drums, silly chase, funny video background music'),
 ('fun', '엉뚱한 하루', 112, 'G major', 'quirky playful, kazoo-like synth, ukulele, wood blocks, tuba bass, goofy and light, variety show background music'),
 ('fun', '오락실', 132, 'C major', 'retro 8-bit chiptune, square wave melody, fast arpeggios, noise drums, cheerful arcade game background music'),
 # 긴장
 ('dark', '사건의 밤', 78, 'D minor', 'dark investigation, low pulsing bass, sparse piano notes, ticking percussion, tense strings, true crime documentary background music'),
 ('dark', '숨소리', 60, 'C minor', 'horror ambient, eerie drones, dissonant strings, distant metallic sounds, slow creeping tension, scary story background music'),
 ('dark', '카운트다운', 120, 'A minor', 'suspense thriller, ticking clock, staccato strings, pulsing synth bass, rising tension, quiz and countdown background music'),
 # 여행·계절
 ('trip', '바다 가는 길', 106, 'E major', 'breezy surf indie pop, jangly electric guitars, tambourine, warm bass, sunny road trip, travel vlog background music'),
 ('trip', '하늘 위에서', 100, 'A major', 'uplifting travel, airy electronic pop, bright plucks, wide pads, driving drums, drone footage background music'),
 ('trip', '한옥 마당', 72, 'G major', 'peaceful traditional Korean style, gayageum plucks, daegeum flute, soft janggu percussion, warm ambient pads, palace and hanok background music'),
 ('trip', '첫눈', 96, 'F major', 'warm Christmas winter, sleigh bells, celesta, soft piano, jazz brushes, cozy strings, holiday background music'),
]
S = [{'id': f'm{i + 1:02}', 'name': n, 'group': g, 'bpm': b, 'key': k, 'say': s + END, 'len': 120, 'seeds': [101, 102, 103]}
     for i, (g, n, b, k, s) in enumerate(L)]
assert len({s['name'] for s in S}) == len(S)
open(sys.argv[1], 'w').write(json.dumps(S, ensure_ascii=False, indent=1))
print(len(S))
