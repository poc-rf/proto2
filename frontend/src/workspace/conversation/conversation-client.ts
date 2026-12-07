import type { RequestOptions } from "../../runtime";
import { requestFailure } from "../../shared/request-error";
import type { ChatRecord, MessageCommand } from "./contracts";

export function conversationPath(cid: string) {
  return "/api/conversations/" + encodeURIComponent(cid);
}

export async function sendMessage(
  cid: string,
  request: RequestOptions,
  shouldRefresh: (received: ChatRecord) => boolean,
) {
  const app = window.recipeforgeRuntime;
  const path = conversationPath(cid);
  const received = await app.request<ChatRecord>(path + "/messages", request);
  return shouldRefresh(received) ? app.request<ChatRecord>(path, { signal: request.signal }) : received;
}

export async function cancelMessage(cid: string, body: MessageCommand) {
  const app = window.recipeforgeRuntime;
  const path = conversationPath(cid);
  try {
    return await app.request<{ cancelled: boolean; conversation: ChatRecord }>(path + "/messages/cancel", { body });
  } catch (cause) {
    const error = requestFailure(cause);
    if (error.code !== "stale_revision") throw error;
    return { cancelled: true, conversation: await app.request<ChatRecord>(path) };
  }
}
