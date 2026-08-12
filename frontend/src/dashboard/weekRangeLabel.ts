export function weekRangeLabel(start: string, end: string) {
  const [startYear, startMonth, startDay] = start.split('-').map(Number);
  const [endYear, endMonth, endDay] = end.split('-').map(Number);
  if (startYear !== endYear) {
    return `${startYear}년 ${startMonth}월 ${startDay}일 – ${endYear}년 ${endMonth}월 ${endDay}일`;
  }
  if (startMonth !== endMonth) {
    return `${startYear}년 ${startMonth}월 ${startDay}일 – ${endMonth}월 ${endDay}일`;
  }
  return `${startYear}년 ${startMonth}월 ${startDay}일 – ${endDay}일`;
}
