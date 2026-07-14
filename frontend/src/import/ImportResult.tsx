import type { ImportResult as ImportResultData } from '../api/calendar';

export function ImportResult({ result }: { result: ImportResultData }) {
  return <section className="import-result" aria-labelledby="import-result-title">
    <h3 id="import-result-title">가져오기가 완료되었습니다.</h3>
    <ul className="import-counts">
      <li>새 일정 {result.created}개</li>
      <li>변경된 일정 {result.updated}개</li>
      <li className={result.archived > 0 ? 'import-warning' : undefined}>보관된 일정 {result.archived}개</li>
      <li>복원된 일정 {result.restored}개</li>
    </ul>
    {result.skipped > 0 && <details className="skipped-events">
      <summary>건너뛴 일정 {result.skipped}개</summary>
      <ul>
        {result.skippedEvents.map((event, index) => <li key={`${event.sequence ?? index}-${event.summary ?? ''}`}>
          <strong>{event.summary || `일정 ${event.sequence ?? index + 1}`}</strong>: {event.reason}
        </li>)}
      </ul>
    </details>}
  </section>;
}
