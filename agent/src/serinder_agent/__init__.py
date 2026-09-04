"""Serinder 학업 비서 Agent 패키지.

FastAPI 진입점은 ``main.py``에 있고, 실제 그래프 조립은 ``graph_impl.py``가
담당한다. 나머지 모듈은 라우팅 계획, Tool-CRAG 검증, 백엔드 호출, 응답
포맷처럼 한 단계씩 책임을 나눠 가진다.
"""
