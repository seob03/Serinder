# API·채팅 저장 폴더 해설

## main.py

FastAPI 조립 지점이다. 요청 Cookie를 owner hash로 바꾸고, 질문마다 thread를
확보한 뒤 이전 메시지를 router 문맥으로 넘긴다. GET/POST/PATCH/DELETE
/v1/agent/threads와 메시지 조회 endpoint가 채팅방 UI의 backend 계약이다.

## chat_store.py

SQLite 두 테이블(chat_threads, chat_messages)로 방과 메시지를 영속화한다.
role은 human/ai/tool 세 가지며, AI 메시지는 graph가 만든 임시 기록을 HTTP
계층이 최종 AgentResponse payload로 idempotent 보강한다. Cookie 원문 대신
JSESSIONID SHA-256만 owner key로 사용해 방을 계정별로 격리한다.

## 메시지 흐름

1. API가 human을 먼저 저장한다.
2. 그래프가 read/write 실행 결과를 ToolMessage로 추가한다.
3. format 노드가 AIMessage를 추가한다.
4. API가 같은 AI id에 answer/data/metadata/toolPlan을 저장한다.

MemorySaver는 프로세스 내 interrupt 상태를 담당하고, SQLite는 서버 재시작 뒤
화면에 보여줄 대화 기록을 담당한다.
