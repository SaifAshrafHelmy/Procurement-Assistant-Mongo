import { useEffect, useRef, useState } from "react";
import { getHealth, postChat } from "./api";
import type { HealthResponse } from "./api";
import { ChatInput } from "./components/ChatInput";
import { ChatMessageView } from "./components/ChatMessageView";
import { FollowUps } from "./components/FollowUps";
import { SuggestedQuestions } from "./components/SuggestedQuestions";
import type { ChatMessage } from "./types";

export default function App() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    getHealth()
      .then(setHealth)
      .catch(() => setHealth(null));
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  const send = async (text: string) => {
    setMessages((m) => [...m, { role: "user", content: text }]);
    setLoading(true);
    try {
      const res = await postChat(text, sessionId);
      setSessionId(res.session_id);
      setMessages((m) => [...m, { role: "assistant", content: res.answer, meta: res }]);
    } catch (err) {
      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          content: `Sorry, something went wrong: ${(err as Error).message}`,
          error: true,
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const last = messages[messages.length - 1];
  const showFollowUps =
    last?.role === "assistant" && !!last.meta && last.meta.category === "data_query";

  return (
    <div className="app">
      <header className="header">
        <div>
          <h1>AI Procurement Assistant</h1>
          <p className="subtitle">Ask questions about California state purchases.</p>
        </div>
        {health && <HealthBadge health={health} />}
      </header>

      <main className="chat">
        {messages.length === 0 && <SuggestedQuestions onPick={send} />}
        {messages.map((m, i) => (
          <ChatMessageView key={i} msg={m} />
        ))}
        {loading && (
          <div className="msg assistant">
            <div className="bubble">
              <span className="typing">Analyzing your question…</span>
            </div>
          </div>
        )}
        {!loading && showFollowUps && (
          <FollowUps onPick={send} items={last?.meta?.followups} />
        )}
        <div ref={endRef} />
      </main>

      <footer className="footer">
        <ChatInput onSend={send} disabled={loading} />
      </footer>
    </div>
  );
}

function HealthBadge({ health }: { health: HealthResponse }) {
  const ok = health.mongo_connected;
  return (
    <div className={`health ${ok ? "ok" : "degraded"}`}>
      <span className="dot" />
      <span>{health.provider}</span>
      <span className="sep">·</span>
      <span>{ok ? `${health.doc_count.toLocaleString()} docs` : "DB offline"}</span>
    </div>
  );
}
