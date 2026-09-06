# Router 폴더 해설

핵심 폴더: agent/src/serinder_agent/

## models.py

LLM과 그래프 사이의 타입 계약이다. LLMRouteDecision이 구조화 출력 원본을
받고 IntentPlan으로 승격한다. DateSpec은 “내일/다음 주 금요일”의 의미만
저장하며, HITLReinterpretation은 필수 입력을 다시 해석한 결과다. API에서 쓰는
thread/message 모델도 이 파일에 있어 프론트와 이름이 어긋나지 않는다.

## router_impl.py

- ROUTER_SYSTEM_PROMPT: 허용 intent·도구·operation·slot 규칙.
- ROUTER_FEW_SHOT_EXAMPLES: 실제 한국어 질문과 기대 JSON을 함께 주는 few-shot
  영역. “시간표와”를 todoQuery로 넣지 않는 예와 생성/삭제 operation 예를 제공한다.
- LLMQuestionRouter.plan(): 최근 대화와 현재 시각을 system/user message로
  묶고 with_structured_output(LLMRouteDecision) runnable을 호출한다.
- supplement_intent_plan(): LLM 의미를 다시 추측하지 않는다. 날짜는 DateSpec을
  date_resolution.py에 넘겨 서울 시간대 ISO로 계산하고, LLM의 todoQuery에서는
  날짜·라우팅 단어만 제거한다. LLM 장애일 때만 fallback parser가 의미 슬롯을
  보충한다.
- LLMQuestionRouter.reinterpret(): HITL 답변에도 별도 구조화 schema를 적용한다.
  기존 질문·pending 필드·선택 Todo를 함께 보내 “이번 주 기준으로” 같은 짧은
  답변을 해석한다.

## date_resolution.py

자연어를 직접 파싱하지 않는 작은 검증기다. DateSpec의 offset/요일/명시 날짜를
서울 시간대 기준으로 계산하고, 유효하지 않은 날짜나 범위는 예외로 남긴다.
따라서 로컬 코드가 LLM의 의도를 새로 추측하는 범위를 날짜 산술로 제한한다.

## router.py

공개 import facade와 API 키가 없을 때의 fallback 진입점이다. LLM 실패 시에도
최소한의 조회·생성 계획을 만들지만, 최종 도구 실행 권한은 항상 CRAG에 있다.
