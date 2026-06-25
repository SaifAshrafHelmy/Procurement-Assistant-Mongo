const GROUPS: { title: string; questions: string[] }[] = [
  {
    title: "💰 Spending",
    questions: [
      "What is the total spending across all purchase orders?",
      "Which department had the highest total spending?",
      "Which quarter had the highest spending?",
    ],
  },
  {
    title: "🏢 Suppliers",
    questions: [
      "Which supplier received the most orders?",
      "Which supplier had the highest total spending?",
      "How many distinct suppliers are there?",
    ],
  },
  {
    title: "📦 Items & categories",
    questions: [
      "What are the most frequently ordered line items?",
      "What is the most common acquisition type?",
      "What is the average unit price across all orders?",
    ],
  },
  {
    title: "📈 Trends",
    questions: [
      "How many orders were created in 2014?",
      "What was the average order value in 2013?",
      "What was the total spending in fiscal year 2014-2015?",
    ],
  },
];

export function SuggestedQuestions({ onPick }: { onPick: (q: string) => void }) {
  return (
    <div className="suggestions">
      <p className="welcome">Ask anything about California state purchases (2012–2015).</p>
      <div className="groups">
        {GROUPS.map((g) => (
          <div className="group" key={g.title}>
            <div className="group-title">{g.title}</div>
            {g.questions.map((q) => (
              <button key={q} className="chip" onClick={() => onPick(q)}>
                {q}
              </button>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
