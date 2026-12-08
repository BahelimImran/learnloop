// Use case 21: Browse question bank - one MCQ with its options, tags and (optionally) the answer
import { useId } from "react";

const DIFFICULTY_LABELS = { easy: "Easy", medium: "Medium", hard: "Hard" };
const SOURCE_LABELS = { bank: "LearnLoop bank", mine: "My question" };

/**
 * Props:
 * - question: QuestionOut
 * - showAnswer: bool. Marks the correct option and shows the explanation.
 * - selectable, selected, onToggle: optional checkbox to pick the question.
 * - onReplace: optional. Shows a "Replace" button.
 * - replacing: bool. Disables the Replace button and shows "Replacing..." (use case 23).
 * - replaceDisabled: bool. Disables the Replace button without the label (another request
 *   is in flight).
 * - footer: optional node (e.g. the usage badge, S-010).
 * - number: optional. Shows "Question N" above the text (use case 15: a saved test's order).
 *
 * Also renders TestQuestionOut (a test's snapshot), which has no `source`: the source tag is
 * simply left out.
 *
 * Everything is rendered as plain text. Never use dangerouslySetInnerHTML here.
 */
export default function QuestionCard({
  question,
  showAnswer = false,
  selectable = false,
  selected = false,
  onToggle,
  onReplace,
  replacing = false,
  replaceDisabled = false,
  footer,
  number,
}) {
  const uid = useId();
  const q = question;
  const difficultyLabel = DIFFICULTY_LABELS[q.difficulty] || q.difficulty;
  const sourceLabel = SOURCE_LABELS[q.source] || q.source;

  return (
    <article className="card" aria-labelledby={`${uid}-text`}>
      <div className="flex-between" style={{ alignItems: "flex-start" }}>
        <div>
          {difficultyLabel && <span className={`tag tag-${q.difficulty}`}>{difficultyLabel}</span>}
          {sourceLabel && <span className="tag tag-source">{sourceLabel}</span>}
          {q.chapter_name && <span className="tag">{q.chapter_name}</span>}
          {(q.topics || []).map((t) => (
            <span key={t.id} className="tag">
              {t.name}
            </span>
          ))}
        </div>
        {selectable && (
          <label className={`check-row ${selected ? "checked" : ""}`} style={{ flexShrink: 0 }}>
            <input type="checkbox" checked={selected} onChange={() => onToggle && onToggle(q)} />
            {selected ? "Selected" : "Select"}
          </label>
        )}
      </div>

      <p id={`${uid}-text`} style={{ fontWeight: 600, margin: "10px 0 14px", whiteSpace: "pre-wrap" }}>
        {number != null && <span className="question-number">Question {number}</span>}
        {q.text}
      </p>

      <ul style={{ padding: 0, margin: 0 }}>
        {(q.options || []).map((opt) => {
          const isCorrect = showAnswer && opt.key === q.correct_key;
          return (
            <li key={opt.key} className={`option-row ${isCorrect ? "option-correct" : ""}`}>
              <strong>{opt.key}.</strong>
              <span style={{ whiteSpace: "pre-wrap" }}>{opt.text}</span>
              {isCorrect && (
                <span className="status-badge status-completed" style={{ marginLeft: "auto", flexShrink: 0 }}>
                  Correct answer
                </span>
              )}
            </li>
          );
        })}
      </ul>

      {showAnswer && q.explanation && (
        <p className="text-muted" style={{ margin: "14px 0 0", whiteSpace: "pre-wrap" }}>
          <strong>Explanation:</strong> {q.explanation}
        </p>
      )}

      {(onReplace || footer) && (
        <div className="flex-between" style={{ marginTop: 14 }}>
          <div>{footer}</div>
          {onReplace && (
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => onReplace(q)}
              disabled={replacing || replaceDisabled}
            >
              {replacing ? "Replacing..." : "Replace"}
            </button>
          )}
        </div>
      )}
    </article>
  );
}
