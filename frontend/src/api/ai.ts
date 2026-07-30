import { apiRequest } from './client';

export type AiSource = {
  courseName: string | null;
  title: string;
  url: string;
};

export type AiQuestionResponse = {
  answer: string;
  sources: AiSource[];
};

export function askSerinderAi(question: string): Promise<AiQuestionResponse> {
  return apiRequest<AiQuestionResponse>('/api/ai/questions', {
    method: 'POST',
    body: JSON.stringify({ question }),
  });
}
