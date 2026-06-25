import type { ChatMessage } from "../types";
import { extractSeries, extractStat } from "../viz";
import { FormattedText, stripMarkdownTables } from "./FormattedText";
import { QueryPanel } from "./QueryPanel";
import { ResultViz } from "./ResultViz";

export function ChatMessageView({ msg }: { msg: ChatMessage }) {
  const isAssistant = msg.role === "assistant";
  const results = msg.meta?.results ?? [];
  // A bar chart renders for multi-row series. When it does, drop the duplicate
  // inline table from the prose (the exact rows stay in the query panel below).
  const hasChart = isAssistant && !!msg.meta && !extractStat(results) && !!extractSeries(results);
  const text = hasChart ? stripMarkdownTables(msg.content) : msg.content;
  return (
    <div className={`msg ${msg.role}`}>
      <div className={`bubble ${msg.error ? "error" : ""}`}>
        {isAssistant ? <FormattedText text={text} /> : <p className="text">{msg.content}</p>}
        {isAssistant && msg.meta && <ResultViz meta={msg.meta} />}
        {isAssistant && msg.meta && <QueryPanel meta={msg.meta} />}
      </div>
    </div>
  );
}
