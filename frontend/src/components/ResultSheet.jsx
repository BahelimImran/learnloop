// Use case 24: View my result - score header plus every question with the chosen, correct
// and wrong options marked, and the explanation. Reused by the teacher AnswerSheet (S-006).

/**
 * Props:
 * - result: ResultOut {title, subject_name, score, total, percent, submitted_at,
 *   questions: [{id, position, text, options: [{key, text}], chosen_key, correct_key,
 *   is_correct, explanation}]}
 * - chosenLabel: text for the option the student picked. "Your answer" for the student;
 *   the teacher view (S-006) can pass "Student's answer".
 *
 * Marks are always text labels too, never colour alone.
 * Everything is rendered as plain text. Never use dangerouslySetInnerHTML here.
 */
export default function ResultSheet({ result, chosenLabel = "Your answer" }) {
  const questions = [...(result.questions || [])].sort((a, b) => a.position - b.position);
  const total = result.total ?? questions.length;
  const score = result.score ?? 0;
  const percent = result.percent ?? (total ? Math.round((score / total) * 100) : 0);

  const blankCount = questions.filter((q) => !q.chosen_key).length;
  const correctCount = questions.filter((q) => q.is_correct).length;
  const wrongCount = questions.length - correctCount - blankCount;

  return (
    <div>
      <section className="card score-card" aria-label="Score">
        <p className="score-figure">
          {score} / {total} · {percent}%
        </p>
        <p className="text-muted" style={{ margin: 0 }}>
          {correctCount} correct · {wrongCount} wrong · {blankCount} not answered
        </p>
      </section>

      {questions.length === 0 ? (
        <div className="empty-state card mt-24">
          <p>This test has no questions.</p>
        </div>
      ) : (
        <div className="card mt-24">
          {questions.map((q) => (
            <ResultQuestion key={q.id} question={q} chosenLabel={chosenLabel} />
          ))}
        </div>
      )}
    </div>
  );
}

// Use case 24: View my result - one question with its marks
function ResultQuestion({ question: q, chosenLabel }) {
  const answered = !!q.chosen_key;
  let outcome;
  if (!answered) outcome = { label: "Not answered", className: "status-blank" };
  else if (q.is_correct) outcome = { label: "Right", className: "status-right" };
  else outcome = { label: "Wrong", className: "status-wrong" };

  return (
    <section className="question-block" aria-labelledby={`result-q-${q.id}`}>
      <div className="flex-between" style={{ alignItems: "flex-start" }}>
        <p id={`result-q-${q.id}`} className="result-question-text">
          Q{q.position}. {q.text}
        </p>
        <span className={`status-badge ${outcome.className}`} style={{ flexShrink: 0 }}>
          {outcome.label}
        </span>
      </div>

      <ul style={{ padding: 0, margin: 0 }}>
        {(q.options || []).map((opt) => {
          const isCorrect = opt.key === q.correct_key;
          const isChosen = opt.key === q.chosen_key;
          const rowClass = isCorrect ? "option-correct" : isChosen ? "option-wrong" : "";
          return (
            <li key={opt.key} className={`option-row ${rowClass}`}>
              <strong>{opt.key}.</strong>
              <span style={{ whiteSpace: "pre-wrap" }}>{opt.text}</span>
              {(isCorrect || isChosen) && (
                <span className="option-marks">
                  {isChosen && (
                    <span className={`status-badge ${isCorrect ? "status-right" : "status-wrong"}`}>
                      {chosenLabel}
                    </span>
                  )}
                  {isCorrect && <span className="status-badge status-right">Correct answer</span>}
                </span>
              )}
            </li>
          );
        })}
      </ul>

      {q.explanation && (
        <p className="text-muted" style={{ margin: "14px 0 0", whiteSpace: "pre-wrap" }}>
          <strong>Explanation:</strong> {q.explanation}
        </p>
      )}
    </section>
  );
}
