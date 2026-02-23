import { useState } from "react";
import { Mic, MicOff, Loader2 } from "lucide-react";
import { cn } from "../../lib/utils";
import { getVoiceToken } from "../../lib/api";
import { VoiceRoom } from "./VoiceRoom";

type VoiceState = "idle" | "connecting" | "connected";

const LIVEKIT_URL = import.meta.env.VITE_LIVEKIT_URL ?? "ws://localhost:7880";

export function VoiceButton() {
  const [state, setState] = useState<VoiceState>("idle");
  const [token, setToken] = useState<string | null>(null);
  const [serverUrl, setServerUrl] = useState<string>(LIVEKIT_URL);
  const [error, setError] = useState<string | null>(null);

  const handleConnect = async () => {
    setState("connecting");
    setError(null);
    try {
      const roomName = `room-${Date.now()}`;
      const participantName = `user-${Math.random().toString(36).slice(2, 8)}`;
      const resp = await getVoiceToken(roomName, participantName);
      setToken(resp.token);
      if (resp.url) setServerUrl(resp.url);
      setState("connected");
    } catch (err) {
      setError(String(err));
      setState("idle");
    }
  };

  const handleDisconnect = () => {
    setToken(null);
    setState("idle");
  };

  if (state === "connected" && token) {
    return (
      <div className="flex-shrink-0 w-full max-w-xs">
        <VoiceRoom token={token} serverUrl={serverUrl} onDisconnect={handleDisconnect} />
      </div>
    );
  }

  return (
    <div className="flex flex-col items-center gap-1">
      <button
        onClick={handleConnect}
        disabled={state === "connecting"}
        className={cn(
          "p-3 rounded-xl border transition-all",
          state === "connecting"
            ? "bg-muted border-border cursor-not-allowed"
            : "bg-background border-input hover:bg-accent hover:border-ring"
        )}
        title="Start voice session"
      >
        {state === "connecting" ? (
          <Loader2 size={20} className="animate-spin text-muted-foreground" />
        ) : (
          <Mic size={20} className="text-foreground" />
        )}
      </button>
      {error && <p className="text-xs text-red-500 max-w-xs text-center">{error}</p>}
    </div>
  );
}
