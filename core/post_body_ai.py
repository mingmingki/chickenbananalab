"""자동글 본문을 GPT로 쓴다. 호출과 사용량 기록은 core/gpt_ai.py가 한다.

2026-12-08 운영 비교(같은 본문 프롬프트): gemini-2.5-flash 요청은 실제로 3.5-flash-lite가 답해
3번 모두 품질 검사에서 떨어졌다(JSON 깨짐 1, 1500자 미만 2). gpt-6-luna는 통과했고 참고자료 밖의
사실을 지어내지 않았다. 본문 1편 비용은 약 3원이다. 같은 날 Gemini를 모두 걷어내서, 키가 없으면
다른 모델로 넘어가지 않고 오류를 낸다.

키는 OPENAI_BLOG_API_KEY로 따로 둔다. OPENAI_API_KEY는 면접 연습·쇼츠 대본도 읽으므로, 그 이름에
키를 넣으면 그쪽 기능까지 켜진다. 수량산출 키(OPENAI_QUANTITY_API_KEY)와도 일부러 나눈다.
"""
import os

from . import gpt_ai

POST_BODY_MODEL = os.environ.get("OPENAI_POST_BODY_MODEL", "").strip() or "gpt-6-luna"


def is_configured():
    return gpt_ai.is_configured()


def generate_text(prompt):
    """본문 프롬프트를 보내 JSON 문자열을 돌려준다. 실패하면 오류를 그대로 올린다."""
    # 본문 프롬프트는 JSON 하나만 돌려달라고 한다. 형식 모드로 깨진 JSON을 막는다.
    return gpt_ai.generate_text(prompt, json_mode=True, model=POST_BODY_MODEL)
