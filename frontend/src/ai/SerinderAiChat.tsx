import { useEffect, useRef, useState, type FormEvent } from 'react';
import { askSerinderAi, type AiQuestionResponse, type AiSource } from '../api/ai';

interface Exchange {
  question: string;
  response: AiQuestionResponse;
}

export function SerinderAiChat() {
  const [question, setQuestion] = useState('');
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const requestGeneration = useRef(0);

  useEffect(() => () => {
    requestGeneration.current += 1;
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const submitted = question.trim();
    if (!submitted || loading) return;
    const generation = ++requestGeneration.current;
    setLoading(true);
    setError('');
    try {
      const response = await askSerinderAi(submitted);
      if (generation !== requestGeneration.current) return;
      setExchanges((current) => [...current, { question: submitted, response }]);
      setQuestion('');
    } catch {
      if (generation === requestGeneration.current) {
        setError('답변을 가져오지 못했습니다. 다시 시도해 주세요.');
      }
    } finally {
      if (generation === requestGeneration.current) setLoading(false);
    }
  }

  return <div className="serinder-ai-chat">
    <div className="serinder-ai-conversation" aria-live="polite">
      {exchanges.length === 0 && <div className="serinder-ai-empty">
        <span className="ai-empty-orbit" aria-hidden="true">✦</span>
        <strong>동기화한 자료에 무엇이든 물어보세요.</strong>
        <span>예: 운영체제 과제 제출 형식이 뭐야?</span>
      </div>}
      {exchanges.map((exchange, index) => <article className="ai-exchange" key={index}>
        <p className="ai-question"><span>질문</span>{exchange.question}</p>
        <div className="ai-answer">
          <span>답변</span>
          <p>{exchange.response.answer}</p>
          <SourceList sources={exchange.response.sources} />
        </div>
      </article>)}
      {loading && <p className="ai-loading">저장된 자료를 찾고 있어요…</p>}
    </div>

    <form className="serinder-ai-form" onSubmit={(event) => void submit(event)}>
      <label htmlFor="serinder-ai-question">Serinder AI 질문</label>
      <div className="serinder-ai-input-row">
        <textarea id="serinder-ai-question" value={question} maxLength={1000}
          placeholder="동기화한 학습 자료에 질문해 보세요"
          onChange={(event) => setQuestion(event.target.value)} />
        <button className="primary-button" type="submit" disabled={!question.trim() || loading}>
          {loading ? '답변 찾는 중…' : '질문 보내기'}
        </button>
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
    </form>
  </div>;
}

function SourceList({ sources }: { sources: AiSource[] }) {
  const safeSources = sources.flatMap((source) => {
    const url = safeHttpUrl(source.url);
    return url ? [{ ...source, url }] : [];
  });
  if (safeSources.length === 0) return null;
  return <ul className="ai-sources" aria-label="답변 출처">
    {safeSources.map((source) => <li key={`${source.courseName ?? ''}:${source.title}:${source.url}`}>
      <a href={source.url} target="_blank" rel="noopener noreferrer">
        <strong>{source.courseName ?? '강좌 정보 없음'}</strong>
        <span title={source.title}>{source.title}</span>
      </a>
    </li>)}
  </ul>;
}

function safeHttpUrl(value: string): string | null {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.toString() : null;
  } catch {
    return null;
  }
}
