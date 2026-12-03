import { RequestError, type ErrorDetails } from "./shared/request-error";
import type { ReplyBlock } from "./workspace/conversation/contracts";

export type StreamEvent = { type: "delta"; text: string } | { type: "blocks"; blocks: ReplyBlock[] };
interface StreamOptions {
  result: string;
  update: (event: StreamEvent) => void;
}
export interface RequestOptions {
  body?: unknown;
  method?: string;
  signal?: AbortSignal;
  stream?: StreamOptions;
  errorMessage?: string;
}

const marker = document.querySelector<HTMLMetaElement>('meta[name="recipeforge-api"]');
const connected = /^https?:$/.test(location.protocol) && marker?.content === "/api";
const datasetView =
  document.querySelector<HTMLMetaElement>('meta[name="recipeforge-datasets"]')?.content === "enabled";
document.body.classList.toggle("dataset-view", datasetView);
document.body.classList.toggle("workspace-live", connected);

function randomUUID(): string {
  if (crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}

function isLoopbackAddress(address: string): boolean {
  try {
    const host = new URL(address).hostname.toLowerCase();
    return host === "localhost" || host.endsWith(".localhost") || host === "[::1]" || /^127\./.test(host);
  } catch {
    return false;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function errorDetails(value: unknown): ErrorDetails {
  if (!isRecord(value)) return {};
  return {
    message: typeof value.message === "string" ? value.message : undefined,
    field: typeof value.field === "string" ? value.field : undefined,
    code: typeof value.code === "string" ? value.code : undefined,
  };
}

function isReplyBlock(value: unknown): value is ReplyBlock {
  return (
    isRecord(value) &&
    typeof value.text === "string" &&
    (value.type === undefined || typeof value.type === "string")
  );
}

async function readStream(response: Response, stream: StreamOptions, errorMessage: string): Promise<unknown> {
  if (!response.body) throw new Error("답변 스트림을 열 수 없습니다.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const fragments: string[] = [];

  function readLine(line: string): unknown {
    if (!line.trim()) return;
    let event: unknown;
    try {
      event = JSON.parse(line);
    } catch {
      throw new Error("응답 스트림의 내용을 읽을 수 없습니다. 다시 시도하세요.");
    }
    if (!isRecord(event)) return;
    if (event.type === "error") {
      throw new RequestError(
        typeof event.status === "number" ? event.status : response.status,
        errorDetails(event.error),
        errorMessage,
      );
    }
    if (event.type === "complete") return event[stream.result];
    if (event.type === "delta" && typeof event.text === "string")
      stream.update({ type: "delta", text: event.text });
    if (event.type === "blocks" && Array.isArray(event.blocks) && event.blocks.every(isReplyBlock)) {
      stream.update({ type: "blocks", blocks: event.blocks });
    }
  }
  try {
    for (;;) {
      const { value, done } = await reader.read();
      const lines = decoder.decode(value, { stream: !done }).split("\n");
      const tail = lines.pop() ?? "";
      for (const line of lines) {
        fragments.push(line);
        const result = readLine(fragments.join(""));
        fragments.length = 0;
        if (result !== undefined) return result;
      }
      fragments.push(tail);
      if (done) {
        const result = readLine(fragments.join(""));
        if (result !== undefined) return result;
        throw new Error("답변을 받는 중 연결이 끊겼습니다. 다시 시도하세요.");
      }
    }
  } catch (error) {
    void reader.cancel().catch(() => {});
    throw error;
  } finally {
    reader.releaseLock();
  }
}

async function request<T = unknown>(
  path: string,
  {
    body,
    method = body === undefined ? "GET" : "POST",
    signal,
    stream,
    errorMessage = "요청을 처리하지 못했습니다.",
  }: RequestOptions = {},
): Promise<T> {
  const response = await fetch(path, {
    method,
    signal,
    cache: method === "GET" ? "no-store" : "default",
    headers: {
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      ...(stream ? { Accept: "application/x-ndjson" } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const type = response.headers.get("content-type") || "";
  if (stream && response.ok && /^application\/x-ndjson(?:;|$)/i.test(type)) {
    return (await readStream(response, stream, errorMessage)) as T;
  }
  if (!/^application\/(?:[\w.+-]+\+)?json(?:;|$)/i.test(type)) {
    const pathname = new URL(response.url || path, location.href).pathname;
    throw new Error("로컬 API 응답을 확인할 수 없습니다. " + pathname + " (" + response.status + ")");
  }
  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    throw new Error("로컬 API의 응답을 읽을 수 없습니다. 다시 시도하세요.");
  }
  if (!response.ok) {
    throw new RequestError(
      response.status,
      errorDetails(isRecord(payload) ? payload.error : undefined),
      errorMessage,
    );
  }
  return payload as T;
}

function waitingIndicator(message: string): HTMLSpanElement {
  const label = document.createElement("span");
  label.className = "waiting-indicator";
  const dots = document.createElement("span");
  dots.className = "waiting-dots";
  dots.setAttribute("aria-hidden", "true");
  for (let i = 0; i < 3; i++) dots.append(document.createElement("span"));
  label.append(message, dots);
  return label;
}
const runtime = {
  connected: Boolean(connected),
  datasetView,
  randomUUID,
  isLoopbackAddress,
  request,
  waitingIndicator,
};
declare global {
  interface Window {
    recipeforgeRuntime: typeof runtime;
  }
}
window.recipeforgeRuntime = runtime;
