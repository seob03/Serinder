export type NoticeCategory = '수업' | '과제' | '시험' | '학교';

export interface NoticeItem {
  id: string;
  courseId: string;
  courseName: string;
  courseLabel: string;
  title: string;
  summary: string;
  body: string[];
  publishedAt: string;
  author: string;
  unread: boolean;
  important: boolean;
  category: NoticeCategory;
}

export const MOCK_NOTICES: NoticeItem[] = [
  {
    id: 'notice-os-midterm',
    courseId: 'course-os',
    courseName: '운영체제',
    courseLabel: '운영체제',
    title: '중간고사 일정 및 범위 안내',
    summary: '중간고사 일시와 Chapter 1~7 시험 범위를 확인하세요.',
    body: [
      '중간고사는 10월 22일 수업 시간에 진행합니다.',
      '시험 범위는 Chapter 1부터 Chapter 7까지이며, 프로세스와 메모리 관리 내용을 포함합니다.',
      '학생증을 반드시 지참해 주세요.',
    ],
    publishedAt: '2026-08-01T09:30:00+09:00',
    author: '김현우 교수',
    unread: false,
    important: true,
    category: '시험',
  },
  {
    id: 'notice-project-first',
    courseId: 'course-software',
    courseName: '소프트웨어공학',
    courseLabel: '소프트웨어공학',
    title: '팀 프로젝트 1차 제출 안내',
    summary: 'API 명세와 ERD를 포함한 1차 산출물을 제출해 주세요.',
    body: [
      '팀 프로젝트 1차 제출물은 API 명세와 ERD, 역할 분담표입니다.',
      '파일은 하나의 PDF로 합쳐 팀 대표가 eCampus 과제함에 제출해 주세요.',
      '제출 마감은 8월 8일 23:59입니다.',
    ],
    publishedAt: '2026-08-01T14:10:00+09:00',
    author: '박서연 교수',
    unread: true,
    important: false,
    category: '과제',
  },
  {
    id: 'notice-learning-period',
    courseId: 'course-learning',
    courseName: 'LEARNING-01 (LEARNING-01)',
    courseLabel: 'LEARNING-01',
    title: '온라인 강의 수강 기간 안내',
    summary: '이번 주 온라인 강의는 8월 7일까지 수강할 수 있습니다.',
    body: [
      '3주차 온라인 강의 수강 기간은 8월 1일부터 8월 7일까지입니다.',
      '진도율이 90% 이상이어야 출석으로 인정됩니다.',
    ],
    publishedAt: '2026-07-31T18:00:00+09:00',
    author: '교육지원팀',
    unread: true,
    important: false,
    category: '수업',
  },
  {
    id: 'notice-prevention',
    courseId: 'course-svp',
    courseName: '[학부생 의무교육] 2026학년도 성폭력·가정폭력 예방교육(필수)',
    courseLabel: '폭력예방교육',
    title: '2026학년도 폭력예방교육 필수 이수 안내',
    summary: '모든 학부 재학생은 11월 30일까지 온라인 교육을 이수해야 합니다.',
    body: [
      '본 교육은 양성평등기본법에 따라 실시되는 법정의무교육입니다.',
      '교육 기간은 2026년 4월 10일부터 11월 30일까지이며 온라인으로 수강합니다.',
      '기간 종료 후에는 추가 수강 및 이수가 불가능합니다.',
    ],
    publishedAt: '2026-04-07T17:18:00+09:00',
    author: '인권·성평등센터',
    unread: false,
    important: true,
    category: '학교',
  },
  {
    id: 'notice-os-makeup',
    courseId: 'course-os',
    courseName: '운영체제',
    courseLabel: '운영체제',
    title: '보강 수업 강의실 변경',
    summary: '8월 12일 보강 수업은 율곡관 202호에서 진행합니다.',
    body: [
      '8월 12일 보강 수업 강의실이 율곡관 202호로 변경되었습니다.',
      '수업 시간은 기존과 동일합니다.',
    ],
    publishedAt: '2026-07-29T11:20:00+09:00',
    author: '김현우 교수',
    unread: false,
    important: false,
    category: '수업',
  },
  {
    id: 'notice-software-feedback',
    courseId: 'course-software',
    courseName: '소프트웨어공학',
    courseLabel: '소프트웨어공학',
    title: '요구사항 명세서 피드백 공개',
    summary: '팀별 요구사항 명세서 피드백을 확인할 수 있습니다.',
    body: [
      '1차 요구사항 명세서에 대한 팀별 피드백을 공개했습니다.',
      '다음 제출 전에 누락된 비기능 요구사항과 예외 흐름을 보완해 주세요.',
    ],
    publishedAt: '2026-07-28T16:45:00+09:00',
    author: '박서연 교수',
    unread: false,
    important: false,
    category: '과제',
  },
];
