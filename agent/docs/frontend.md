# Frontend 채팅방 폴더 해설

## frontend/src/api/agent.ts

Agent 응답·결과 목록·필수 입력 form·thread/message DTO를 선언한다. 질문 POST와
방 목록/생성/메시지 복원/이름 수정/삭제 요청을 한 곳에서 처리해 인증·오류 문구를
통일한다.

## frontend/src/agent/LangGraphAgentChat.tsx

채팅 화면의 상태 오케스트레이터다. 시작 시 방 목록과 현재 방 메시지를 복원하고,
방을 바꾸면 해당 방의 human/ai payload를 exchange로 재구성한다. 왼쪽 베이지
sidebar의 +로 독립 thread를 만들며 ••• 메뉴에서 이름 수정·삭제를 수행한다.
응답 상태에 따라 HITL 입력 form, Todo 후보, 공지/마감/충돌 결과 목록을 렌더링한다.

## frontend/src/styles/app.css

채팅을 agent-thread-sidebar + agent-chat-main 2열로 배치한다. 방 목록은
스크롤 가능하고 active room, hover, inline rename, context menu 상태를 각각
표현한다. 좁은 화면에서는 sidebar가 위로 이동해 대화를 가리지 않는다.

## 테스트

LangGraphAgentChat.hitl.test.tsx는 방 복원·이름 수정·결과 목록을,
agent.threads.test.ts는 thread API 호출과 204 삭제 응답을 검증한다.
