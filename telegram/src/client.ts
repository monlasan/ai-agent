/**
 * BackendClient — typed HTTP client for the FastAPI backend.
 */

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

export interface ChatResult {
  reply: string;
  session_id: string;
}

export interface TranscribeResult {
  text: string;
}

export class BackendClient {
  private baseUrl: string;

  constructor(baseUrl = BACKEND_URL) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
  }

  async sendMessage(
    chatId: number,
    message: string,
    sessionId?: string
  ): Promise<ChatResult> {
    const res = await fetch(`${this.baseUrl}/api/telegram/message`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        chat_id: chatId,
        message,
        session_id: sessionId ?? `telegram_${chatId}`,
      }),
    });
    if (!res.ok) {
      throw new Error(`Backend error ${res.status}: ${await res.text()}`);
    }
    return res.json() as Promise<ChatResult>;
  }

  async transcribeVoice(buffer: ArrayBuffer, mime = "audio/ogg"): Promise<TranscribeResult> {
    const form = new FormData();
    form.append("file", new Blob([buffer], { type: mime }), "voice.ogg");

    const res = await fetch(`${this.baseUrl}/api/transcribe`, {
      method: "POST",
      body: form,
    });
    if (!res.ok) {
      throw new Error(`Transcribe error ${res.status}: ${await res.text()}`);
    }
    return res.json() as Promise<TranscribeResult>;
  }

  async clearSession(sessionId: string): Promise<void> {
    const res = await fetch(
      `${this.baseUrl}/api/history/${encodeURIComponent(sessionId)}`,
      { method: "DELETE" }
    );
    if (!res.ok) {
      throw new Error(`Clear session error ${res.status}: ${await res.text()}`);
    }
  }
}

export const backend = new BackendClient();
