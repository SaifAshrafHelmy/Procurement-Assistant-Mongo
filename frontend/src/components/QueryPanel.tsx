import { copyText, downloadText, toCSV } from "../export";
import type { ChatResponse } from "../types";
import { ResultsTable } from "./ResultsTable";

/**
 * Transparency panel: the LLM-generated MongoDB pipeline, the returned data
 * (with export), and per-turn cost/latency. Makes the agent auditable.
 */
export function QueryPanel({ meta }: { meta: ChatResponse }) {
  const hasQuery = Boolean(meta.pipeline && meta.pipeline.length > 0);
  if (!hasQuery && meta.results.length === 0) return null;

  const u = meta.cost.total_usage;
  const pipelineJson = JSON.stringify(meta.pipeline, null, 2);

  return (
    <details className="query-panel">
      <summary>
        <span>Show query &amp; data</span>
        <span className="badges">
          <span className="badge">{meta.result_count} rows</span>
          {meta.is_truncated && <span className="badge warn">capped</span>}
          <span className="badge">{meta.took_ms} ms</span>
          {meta.retries > 0 && (
            <span className="badge warn">
              {meta.retries} retr{meta.retries === 1 ? "y" : "ies"}
            </span>
          )}
          <span className="badge">${meta.cost.total_cost_usd.toFixed(4)}</span>
        </span>
      </summary>

      {meta.rationale && <p className="rationale">{meta.rationale}</p>}

      {hasQuery && (
        <>
          <div className="panel-head">
            <h4>Generated MongoDB pipeline</h4>
            <button className="mini" onClick={() => copyText(pipelineJson)}>
              Copy
            </button>
          </div>
          <pre className="code">{pipelineJson}</pre>
        </>
      )}

      {meta.results.length > 0 && (
        <>
          <div className="panel-head">
            <h4>Results</h4>
            <div className="mini-group">
              <button className="mini" onClick={() => copyText(JSON.stringify(meta.results, null, 2))}>
                Copy JSON
              </button>
              <button
                className="mini"
                onClick={() => downloadText("procurement_results.csv", toCSV(meta.results))}
              >
                Download CSV
              </button>
            </div>
          </div>
          <ResultsTable rows={meta.results} />
        </>
      )}

      {meta.warnings.length > 0 && (
        <ul className="warnings">
          {meta.warnings.map((w, i) => (
            <li key={i}>⚠ {w}</li>
          ))}
        </ul>
      )}

      <div className="cost">
        <strong>LLM:</strong> {meta.cost.llm_calls} call(s), {u.input_tokens} in /{" "}
        {u.output_tokens} out tokens, est. ${meta.cost.total_cost_usd.toFixed(6)}
      </div>
    </details>
  );
}
