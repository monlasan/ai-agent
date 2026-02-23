import { useState, useEffect, useRef, useCallback } from "react";
import { Moon, Sun, Plus, Trash2 } from "lucide-react";
import { MessageBubble } from "./components/chat/MessageBubble";
import { ChatInput } from "./components/chat/ChatInput";
import { VoiceButton } from "./components/voice/VoiceButton";
import { sendChat, getHistory, clearHistory, type Message } from "./lib/api";
import { cn } from "./lib/utils";

interface Session {
  id: string;
  label: string;
  messages: Message[];
}

function newSessionId() {
  return `session-${Date.now()}`;
}

export default function App() {
  const [dark, setDark] = useState(() => {
    return localStorage.getItem("theme") === "dark" ||
      (!localStorage.getItem("theme") && window.matchMedia("(prefers-color-scheme: dark)").matches);
  });
  const [sessions, setSessions] = useState<Session[]>([
    { id: newSessionId(), label: "New Chat", messages: [] },
  ]);
  const [activeId, setActiveId] = useState<string>(sessions[0].id);
  const [loading, setLoading] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  // Apply dark mode
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("theme", dark ? "dark" : "light");
  }, [dark]);

  // Scroll to bottom on new messages
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [sessions, activeId]);

  const activeSession = sessions.find((s) => s.id === activeId) ?? sessions[0];

  const updateSession = useCallback(
    (id: string, update: Partial<Session> | ((s: Session) => Partial<Session>)) => {
      setSessions((prev) =>
        prev.map((s) => (s.id === id ? { ...s, ...(typeof update === "function" ? update(s) : update) } : s))
      );
    },
    []
  );

  // Load history when switching sessions
  useEffect(() => {
    const session = sessions.find((s) => s.id === activeId);
    if (!session || session.messages.length > 0) return;

    getHistory(activeId)
      .then((res) => {
        if (res.messages.length > 0) {
          updateSession(activeId, { messages: res.messages });
        }
      })
      .catch(() => {});
  }, [activeId]);

  const handleSend = async (message: string) => {
    if (loading) return;

    const userMsg: Message = { role: "user", content: message };
    updateSession(activeId, (s) => ({ messages: [...s.messages, userMsg] }));
    setLoading(true);

    // Auto-label session from first message
    if (activeSession.messages.length === 0) {
      updateSession(activeId, { label: message.slice(0, 40) + (message.length > 40 ? "…" : "") });
    }

    try {
      const res = await sendChat(message, activeId);
      const assistantMsg: Message = { role: "assistant", content: res.reply };
      updateSession(activeId, (s) => ({ messages: [...s.messages, assistantMsg] }));
    } catch (err) {
      const errorMsg: Message = {
        role: "assistant",
        content: `Sorry, I encountered an error: ${err}`,
      };
      updateSession(activeId, (s) => ({ messages: [...s.messages, errorMsg] }));
    } finally {
      setLoading(false);
    }
  };

  const handleNewChat = () => {
    const id = newSessionId();
    setSessions((prev) => [...prev, { id, label: "New Chat", messages: [] }]);
    setActiveId(id);
  };

  const handleClearSession = async (id: string) => {
    await clearHistory(id).catch(() => {});
    updateSession(id, { messages: [], label: "New Chat" });
  };

  return (
    <div className="flex h-screen bg-background text-foreground overflow-hidden">
      {/* Sidebar */}
      <aside className="w-64 flex-shrink-0 border-r border-border flex flex-col bg-secondary/20">
        <div className="p-4 border-b border-border flex items-center justify-between">
          <h1 className="font-semibold text-sm">Personal AI</h1>
          <button
            onClick={handleNewChat}
            className="p-1.5 rounded-lg hover:bg-accent transition-colors"
            title="New chat"
          >
            <Plus size={16} />
          </button>
        </div>
        <nav className="flex-1 overflow-y-auto p-2 space-y-1">
          {sessions.map((s) => (
            <div
              key={s.id}
              className={cn(
                "group flex items-center justify-between rounded-lg px-3 py-2 text-sm cursor-pointer transition-colors",
                s.id === activeId
                  ? "bg-accent text-accent-foreground"
                  : "hover:bg-accent/50 text-muted-foreground hover:text-foreground"
              )}
              onClick={() => setActiveId(s.id)}
            >
              <span className="truncate flex-1">{s.label}</span>
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  handleClearSession(s.id);
                }}
                className="opacity-0 group-hover:opacity-100 p-0.5 rounded hover:text-red-500 transition-all"
                title="Clear chat"
              >
                <Trash2 size={13} />
              </button>
            </div>
          ))}
        </nav>
        <div className="p-4 border-t border-border">
          <p className="text-xs text-muted-foreground">
            {import.meta.env.VITE_API_URL ? "Connected" : "Local mode"}
          </p>
        </div>
      </aside>

      {/* Main content */}
      <main className="flex-1 flex flex-col overflow-hidden">
        {/* Top bar */}
        <header className="border-b border-border px-6 py-3 flex items-center justify-between flex-shrink-0">
          <div>
            <h2 className="font-medium text-sm">{activeSession.label}</h2>
            <p className="text-xs text-muted-foreground">
              {activeSession.messages.length} messages
            </p>
          </div>
          <button
            onClick={() => setDark((d) => !d)}
            className="p-2 rounded-lg hover:bg-accent transition-colors"
            title="Toggle theme"
          >
            {dark ? <Sun size={16} /> : <Moon size={16} />}
          </button>
        </header>

        {/* Message list */}
        <div className="flex-1 overflow-y-auto px-4 py-6">
          <div className="max-w-4xl mx-auto">
            {activeSession.messages.length === 0 ? (
              <div className="flex flex-col items-center justify-center h-full min-h-96 gap-4 text-center">
                <div className="w-16 h-16 rounded-full bg-primary/10 flex items-center justify-center">
                  <span className="text-2xl">🤖</span>
                </div>
                <div>
                  <h3 className="font-semibold text-lg">Personal AI Assistant</h3>
                  <p className="text-muted-foreground text-sm mt-1">
                    Type a message or click the mic to start a voice conversation.
                  </p>
                </div>
              </div>
            ) : (
              activeSession.messages
                .filter((m) => m.role !== "system")
                .map((m, i) => <MessageBubble key={i} message={m} />)
            )}
            {loading && (
              <div className="flex justify-start mb-4">
                <div className="bg-card border border-border rounded-2xl rounded-bl-sm px-4 py-3">
                  <div className="flex gap-1 items-center">
                    <span className="w-2 h-2 rounded-full bg-muted-foreground animate-bounce [animation-delay:-0.3s]" />
                    <span className="w-2 h-2 rounded-full bg-muted-foreground animate-bounce [animation-delay:-0.15s]" />
                    <span className="w-2 h-2 rounded-full bg-muted-foreground animate-bounce" />
                  </div>
                </div>
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>
        </div>

        {/* Chat input */}
        <ChatInput
          onSend={handleSend}
          disabled={loading}
          voiceButton={<VoiceButton />}
        />
      </main>
    </div>
  );
}
