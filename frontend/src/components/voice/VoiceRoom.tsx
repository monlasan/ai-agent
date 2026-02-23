import { LiveKitRoom, RoomAudioRenderer, useParticipants } from "@livekit/components-react";
import "@livekit/components-styles";
import { X } from "lucide-react";

interface Props {
  token: string;
  serverUrl: string;
  onDisconnect: () => void;
}

function AgentIndicator() {
  const participants = useParticipants();
  const agentPresent = participants.some((p) => p.isAgent);

  return (
    <div className="flex items-center gap-2 text-sm">
      <span
        className={`w-2 h-2 rounded-full ${agentPresent ? "bg-green-500 animate-pulse" : "bg-muted-foreground"}`}
      />
      <span className="text-muted-foreground">
        {agentPresent ? "Agent connected" : "Waiting for agent..."}
      </span>
    </div>
  );
}

export function VoiceRoom({ token, serverUrl, onDisconnect }: Props) {
  return (
    <LiveKitRoom
      token={token}
      serverUrl={serverUrl}
      audio={true}
      video={false}
      onDisconnected={onDisconnect}
      className="contents"
    >
      <RoomAudioRenderer />
      <div className="flex items-center justify-between px-4 py-2 bg-secondary/50 rounded-xl border border-border">
        <AgentIndicator />
        <button
          onClick={onDisconnect}
          className="p-1.5 rounded-lg hover:bg-muted transition-colors text-muted-foreground hover:text-foreground"
          title="End voice session"
        >
          <X size={16} />
        </button>
      </div>
    </LiveKitRoom>
  );
}
