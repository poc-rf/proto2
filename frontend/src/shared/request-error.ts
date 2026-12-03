export interface ErrorDetails {
  message?: string;
  code?: string;
  field?: string;
}

export class RequestError extends Error {
  readonly status: number;
  readonly code?: string;
  readonly field?: string;

  constructor(status: number, detail: ErrorDetails, fallback: string) {
    super(detail.message || fallback);
    this.status = status;
    this.code = detail.code;
    this.field = detail.field;
  }
}

export type RequestFailure = Error & { status?: number; code?: string; field?: string };

export function requestFailure(cause: unknown): RequestFailure {
  if (cause instanceof Error) return cause;
  return new Error(typeof cause === "string" ? cause : "요청을 처리하지 못했습니다.");
}
