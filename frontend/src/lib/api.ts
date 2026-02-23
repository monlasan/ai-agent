const API_BASE = import.meta.env.VITE_API_URL ?? "";

export interface Message {
  role: "user" | "assistant" | "system";
  content: string;
  created_at?: string;
}

export interface ChatResponse {
  reply: string;
  session_id: string;
}

export interface VoiceTokenResponse {
  token: string;
  url: string;
}

export interface HistoryResponse {
  session_id: string;
  messages: Message[];
}

async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...options?.headers },
    ...options,
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${path} → ${res.status}: ${body}`);
  }
  return res.json() as Promise<T>;
}

export async function sendChat(
  message: string,
  sessionId = "default"
): Promise<ChatResponse> {
  return apiFetch<ChatResponse>("/api/chat", {
    method: "POST",
    body: JSON.stringify({ message, session_id: sessionId }),
  });
}

export async function getVoiceToken(
  roomName: string,
  participantName: string
): Promise<VoiceTokenResponse> {
  return apiFetch<VoiceTokenResponse>("/api/voice/token", {
    method: "POST",
    body: JSON.stringify({ room_name: roomName, participant_name: participantName }),
  });
}

export async function getHistory(
  sessionId = "default",
  limit = 50
): Promise<HistoryResponse> {
  return apiFetch<HistoryResponse>(
    `/api/history?session_id=${encodeURIComponent(sessionId)}&limit=${limit}`
  );
}

export async function clearHistory(sessionId: string): Promise<void> {
  await apiFetch(`/api/history/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
  });
}
