// Use case 23: Generate questions - "Create test" step 1
// Use case 15: CREATE TEST - step 2 "Review and select" and step 3 "Title and create"
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import api, { getErrorMessage } from "../api";
import SyllabusPicker from "../components/SyllabusPicker";
import QuestionCard from "../components/QuestionCard";
import AddQuestionsModal from "../components/AddQuestionsModal";

const MAX_COUNT = 50;
const MAX_TITLE = 200;
const STEPS = ["Generate questions", "Review and select", "Title and create"];
const UNUSABLE_PREFIX = "These questions can't be used";
const UUID_RE = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi;

function parseCount(raw) {
  const n = Number(raw);
  return Number.isInteger(n) && n >= 1 && n <= MAX_COUNT ? n : null;
}

function distinct(values) {
  return [...new Set(values.filter(Boolean))];
}

export default function CreateTest() {
  const { classId } = useParams();
  const navigate = useNavigate();

  const [classInfo, setClassInfo] = useState(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  const [step, setStep] = useState(0);

  const [filters, setFilters] = useState(null);
  const [countInput, setCountInput] = useState("10");

  // The generated set and the request that produced it ("Replace" reuses that request).
  const [result, setResult] = useState(null); // {items, requested, returned, message}
  const [lastRequest, setLastRequest] = useState(null);
  const [generating, setGenerating] = useState(false);
  const [generateError, setGenerateError] = useState("");
  const [replacingId, setReplacingId] = useState(null);
  const [replaceNotice, setReplaceNotice] = useState("");

  // Use case 15: step 2. Questions added from the bank, and the ticked ids (keyed by question id).
  const [added, setAdded] = useState([]);
  const [selected, setSelected] = useState(() => new Set());
  const [addOpen, setAddOpen] = useState(false);
  const [subjectNotice, setSubjectNotice] = useState("");

  // Use case 15: step 3
  const [title, setTitle] = useState("");
  const [titleTouched, setTitleTouched] = useState(false);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");
  const [unusableIds, setUnusableIds] = useState(() => new Set());

  // Use case 23: the class gives the grade (404/422 = not this teacher's class)
  useEffect(() => {
    let ignore = false;
    setLoading(true);
    setLoadError("");
    setNotFound(false);
    api
      .get(`/teacher/class/${classId}`)
      .then((res) => {
        if (ignore) return;
        setClassInfo(res.data);
        setFilters({ grade: res.data.grade, subjectId: null, chapterId: null, topicIds: [], difficulty: "mixed" });
      })
      .catch((err) => {
        if (ignore) return;
        const status = err.response?.status;
        if (status === 404 || status === 422) setNotFound(true);
        else setLoadError(getErrorMessage(err, "Couldn't load this class."));
      })
      .finally(() => {
        if (!ignore) setLoading(false);
      });
    return () => {
      ignore = true;
    };
  }, [classId, reloadKey]);

  // The list shown in step 2, in test order: the generated set first, then added questions in
  // the order they were added (skipping any that a later "Generate again" also returned).
  const generated = result?.items || [];
  const generatedIds = new Set(generated.map((q) => q.id));
  const ordered = [...generated, ...added.filter((q) => !generatedIds.has(q.id))];
  const listIds = new Set(ordered.map((q) => q.id));
  const chosen = ordered.filter((q) => selected.has(q.id));
  const selectedCount = chosen.length;
  const overMax = selectedCount > MAX_COUNT;
  const selectionOk = selectedCount >= 1 && !overMax;

  const trimmedTitle = title.trim();
  const titleProblem =
    trimmedTitle.length === 0
      ? "Enter a title."
      : trimmedTitle.length > MAX_TITLE
        ? `Keep the title to ${MAX_TITLE} characters or fewer.`
        : "";

  // Optional safety net: warn before closing the tab with an unsaved set on screen.
  const hasUnsaved = ordered.length > 0 && !creating;
  useEffect(() => {
    if (!hasUnsaved) return undefined;
    function onBeforeUnload(e) {
      e.preventDefault();
      e.returnValue = "";
    }
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [hasUnsaved]);

  const count = parseCount(countInput);
  const canGenerate =
    filters && filters.subjectId != null && filters.chapterId != null && filters.difficulty && count != null;

  function goToStep(next) {
    setStep(next);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  // Use case 23: POST /questions/generate. Also used by "Generate again" (a fresh call).
  async function handleGenerate(e) {
    e.preventDefault();
    if (!canGenerate || generating || replacingId) return;
    const request = {
      class_id: classId,
      subject_id: filters.subjectId,
      chapter_id: filters.chapterId,
      topic_ids: filters.topicIds,
      difficulty: filters.difficulty,
      count,
    };
    setGenerating(true);
    setGenerateError("");
    setReplaceNotice("");
    setSubjectNotice("");
    try {
      const res = await api.post("/questions/generate", request);
      const items = res.data.items || [];
      // Use case 15: added questions belong to the old subject and would be rejected on create.
      const subjectChanged = lastRequest != null && lastRequest.subject_id !== request.subject_id;
      if (subjectChanged && added.length > 0) {
        setAdded([]);
        setSubjectNotice("The subject changed, so the questions you added from the bank were removed.");
      }
      // Use case 15: a new set starts ticked. Added questions keep their tick.
      setSelected((prev) => {
        const next = new Set(subjectChanged ? [] : prev);
        items.forEach((q) => next.add(q.id));
        return next;
      });
      setUnusableIds(new Set());
      setCreateError("");
      setResult(res.data);
      setLastRequest(request);
    } catch (err) {
      setGenerateError(getErrorMessage(err, "Couldn't generate questions."));
    } finally {
      setGenerating(false);
    }
  }

  // Use case 23: "Replace" one question = count 1, excluding everything already in the set
  // One request at a time: a replace racing "Generate again" could put a duplicate on screen.
  async function handleReplace(question) {
    if (!lastRequest || replacingId || generating) return;
    setReplacingId(question.id);
    setReplaceNotice("");
    setGenerateError("");
    try {
      // Also skip questions added from the bank (exclude_ids is capped at 50; the set comes first).
      const excludeIds = distinct([...result.items.map((q) => q.id), ...added.map((q) => q.id)]).slice(0, MAX_COUNT);
      const res = await api.post("/questions/generate", {
        ...lastRequest,
        count: 1,
        exclude_ids: excludeIds,
      });
      const [replacement] = res.data.items;
      if (!replacement) {
        setReplaceNotice(res.data.message || "No more matching questions.");
        return;
      }
      setResult((prev) => ({
        ...prev,
        items: prev.items.map((q) => (q.id === question.id ? replacement : q)),
      }));
      // Use case 15: the replacement starts ticked, like the rest of a new set.
      setSelected((prev) => new Set(prev).add(replacement.id));
    } catch (err) {
      setGenerateError(getErrorMessage(err, "Couldn't replace that question."));
    } finally {
      setReplacingId(null);
    }
  }

  // Use case 15: step 2 selection
  function toggleQuestion(q) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(q.id)) next.delete(q.id);
      else next.add(q.id);
      return next;
    });
  }

  function selectAll() {
    setSelected((prev) => {
      const next = new Set(prev);
      ordered.forEach((q) => next.add(q.id));
      return next;
    });
  }

  function clearAll() {
    setSelected((prev) => {
      const next = new Set(prev);
      ordered.forEach((q) => next.delete(q.id));
      return next;
    });
  }

  // Use case 15: "Add questions" appends one question, ticked
  function handleAddQuestion(q) {
    if (listIds.has(q.id)) return;
    setAdded((prev) => [...prev, q]);
    setSelected((prev) => new Set(prev).add(q.id));
  }

  // Use case 15: CREATE TEST - POST /test/create with the ticked questions in the order shown
  async function handleCreate(e) {
    e.preventDefault();
    if (creating) return;
    setTitleTouched(true);
    if (titleProblem || !selectionOk || !lastRequest) return;
    setCreating(true);
    setCreateError("");
    try {
      const res = await api.post("/test/create", {
        class_id: classId,
        title: trimmedTitle,
        subject_id: lastRequest.subject_id,
        question_ids: chosen.map((q) => q.id),
      });
      const savedTitle = res.data?.title || trimmedTitle;
      navigate(`/teacher/class/${classId}`, {
        state: {
          tab: "tests",
          flash: `Test "${savedTitle}" created. Assign it to students from the Tests tab.`,
        },
      });
    } catch (err) {
      const message = getErrorMessage(err, "Couldn't create the test.");
      setCreateError(message);
      if (message.startsWith(UNUSABLE_PREFIX)) {
        setUnusableIds(new Set((message.match(UUID_RE) || []).map((id) => id.toLowerCase())));
      }
      setCreating(false);
    }
  }

  if (loading) return <div className="center-loading">Loading class...</div>;

  if (notFound) {
    return (
      <div className="page">
        <div className="empty-state card">
          <h1 className="page-title" style={{ fontSize: "1.4rem" }}>Class not found</h1>
          <p>This class doesn't exist or isn't one of yours.</p>
          <Link to="/dashboard" className="btn btn-ghost">
            Back to your classes
          </Link>
        </div>
      </div>
    );
  }

  if (!classInfo) {
    return (
      <div className="page">
        <div className="alert alert-error">
          {loadError || "Couldn't load this class."}{" "}
          <button type="button" className="btn btn-ghost" onClick={() => setReloadKey((k) => k + 1)}>
            Try again
          </button>
        </div>
      </div>
    );
  }

  // Use case 22: opens "My questions" with the new-question form at this class's grade.
  const writeQuestionLink = `/teacher/bank?tab=mine&new=1&grade=${classInfo.grade}`;
  // Steps 2-3 need a generated set (it fixes the subject); fall back to step 1 otherwise.
  const activeStep = lastRequest ? step : 0;
  const subjectName = ordered[0]?.subject_name || "";
  const createUnusable = createError.startsWith(UNUSABLE_PREFIX);
  const unusableTicked = chosen.filter((q) => unusableIds.has(String(q.id).toLowerCase())).length;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="page-eyebrow">
            <Link to={`/teacher/class/${classId}`}>← {classInfo.name}</Link>
          </p>
          <h1 className="page-title">Create a test</h1>
          <p className="page-desc">
            Class {classInfo.grade}. Pick a chapter and get a ready set of questions to review. Nothing is saved until
            you create the test.
          </p>
        </div>
      </div>

      <ol className="stepper" aria-label="Create test steps">
        {STEPS.map((label, i) => (
          <li
            key={label}
            className={i === activeStep ? "active" : i < activeStep ? "done" : ""}
            aria-current={i === activeStep ? "step" : undefined}
          >
            {label}
            {i < activeStep && <span className="visually-hidden"> (done)</span>}
          </li>
        ))}
      </ol>

      {activeStep === 0 && (
        <>
          <form className="card" style={{ marginBottom: 20 }} onSubmit={handleGenerate}>
            <SyllabusPicker
              grade={classInfo.grade}
              gradeLocked
              allowMixed
              allowAny={false}
              value={filters}
              onChange={setFilters}
            />
            <div className="field" style={{ maxWidth: 220 }}>
              <label htmlFor="questionCount">Number of questions (1–{MAX_COUNT})</label>
              <input
                id="questionCount"
                type="number"
                min={1}
                max={MAX_COUNT}
                step={1}
                required
                value={countInput}
                onChange={(e) => setCountInput(e.target.value)}
                aria-invalid={count == null}
              />
            </div>
            {count == null && countInput !== "" && (
              <p className="text-muted" role="alert" style={{ marginTop: -8 }}>
                Enter a whole number from 1 to {MAX_COUNT}.
              </p>
            )}
            <button
              type="submit"
              className="btn btn-primary"
              disabled={!canGenerate || generating || replacingId != null}
            >
              {generating ? "Generating..." : result ? "Generate again" : "Generate"}
            </button>
          </form>

          {generateError && <div className="alert alert-error">{generateError}</div>}
          {subjectNotice && <div className="alert alert-info">{subjectNotice}</div>}

          {!result && !generating && (
            <div className="empty-state card">
              <p>Choose a subject, chapter and difficulty, then click Generate.</p>
            </div>
          )}

          {result && generated.length === 0 && (
            <div className="empty-state card">
              <p>
                <strong>No questions match these filters.</strong>
              </p>
              <p>Try fewer topics, a different chapter, or Mixed difficulty.</p>
              <div style={{ display: "flex", gap: 10, justifyContent: "center", flexWrap: "wrap" }}>
                {/* Use case 22: Write own question */}
                <Link to={writeQuestionLink} className="btn btn-ghost">
                  Write a question
                </Link>
                {/* Use case 15: pick from the bank instead */}
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => {
                    goToStep(1);
                    setAddOpen(true);
                  }}
                >
                  Pick from the bank instead
                </button>
              </div>
            </div>
          )}

          {result && generated.length > 0 && (
            <>
              <p className="text-muted" role="status" style={{ marginTop: 0 }}>
                {generated.length} question{generated.length === 1 ? "" : "s"} ready to review.
              </p>
              {result.message && (
                <div className="alert alert-info">
                  {result.message} <Link to={writeQuestionLink}>Write a question</Link>
                </div>
              )}
              {replaceNotice && <div className="alert alert-info">{replaceNotice}</div>}
              <div className="grid">
                {generated.map((q) => (
                  <QuestionCard
                    key={q.id}
                    question={q}
                    showAnswer
                    onReplace={handleReplace}
                    replacing={replacingId === q.id}
                    replaceDisabled={generating || replacingId != null}
                  />
                ))}
              </div>
            </>
          )}

          {result && ordered.length > 0 && (
            <div className="flex-between mt-24">
              <span className="text-muted">
                Next: tick the questions to keep{added.length > 0 ? ` (${added.length} added from the bank)` : ""}.
              </span>
              <button
                type="button"
                className="btn btn-marigold"
                onClick={() => goToStep(1)}
                disabled={generating || replacingId != null}
              >
                Continue to review
              </button>
            </div>
          )}
        </>
      )}

      {activeStep === 1 && (
        <>
          <div className="card step-toolbar" style={{ marginBottom: 20 }}>
            <div>
              <p style={{ margin: 0, fontWeight: 600 }} role="status" aria-live="polite">
                {selectedCount} selected (max {MAX_COUNT})
              </p>
              <p className="text-muted" style={{ margin: "4px 0 0", fontSize: "0.88rem" }}>
                {subjectName ? `${subjectName} · ` : ""}The test keeps the questions in the order shown.
              </p>
            </div>
            <div className="card-actions" style={{ marginTop: 0 }}>
              <button type="button" className="btn btn-ghost" onClick={selectAll} disabled={ordered.length === 0}>
                Select all
              </button>
              <button type="button" className="btn btn-ghost" onClick={clearAll} disabled={selectedCount === 0}>
                Clear all
              </button>
              <button type="button" className="btn btn-marigold" onClick={() => setAddOpen(true)}>
                + Add questions
              </button>
            </div>
          </div>

          {overMax && (
            <div className="alert alert-error" role="alert">
              A test can have at most {MAX_COUNT} questions. Untick {selectedCount - MAX_COUNT} to continue.
            </div>
          )}
          {unusableTicked > 0 && (
            <div className="alert alert-error" role="alert">
              {unusableTicked} selected question{unusableTicked === 1 ? " can" : "s can"} no longer be used (marked
              below). Untick {unusableTicked === 1 ? "it" : "them"}, then create the test again.
            </div>
          )}

          {ordered.length === 0 ? (
            <div className="empty-state card">
              <p>No questions yet. Add some from the bank, or go back and generate a set.</p>
              <button type="button" className="btn btn-marigold" onClick={() => setAddOpen(true)}>
                + Add questions
              </button>
            </div>
          ) : (
            <div className="grid">
              {ordered.map((q) => {
                const fromBank = !generatedIds.has(q.id);
                const unusable = unusableIds.has(String(q.id).toLowerCase());
                return (
                  <QuestionCard
                    key={q.id}
                    question={q}
                    showAnswer
                    selectable
                    selected={selected.has(q.id)}
                    onToggle={toggleQuestion}
                    footer={
                      fromBank || unusable ? (
                        <div>
                          {fromBank && <span className="tag tag-source">Added by you</span>}
                          {unusable && (
                            <span className="status-badge status-unusable">Can't be used. Untick it.</span>
                          )}
                        </div>
                      ) : null
                    }
                  />
                );
              })}
            </div>
          )}

          <div className="flex-between mt-24">
            <button type="button" className="btn btn-ghost" onClick={() => goToStep(0)}>
              ← Back
            </button>
            <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
              {selectedCount === 0 && <span className="text-muted">Select at least one question.</span>}
              <button
                type="button"
                className="btn btn-marigold"
                onClick={() => goToStep(2)}
                disabled={!selectionOk}
              >
                Continue
              </button>
            </div>
          </div>

          {addOpen && lastRequest && (
            <AddQuestionsModal
              grade={classInfo.grade}
              subjectId={lastRequest.subject_id}
              defaultChapterId={lastRequest.chapter_id}
              existingIds={listIds}
              onAdd={handleAddQuestion}
              onClose={() => setAddOpen(false)}
            />
          )}
        </>
      )}

      {activeStep === 2 && (
        <form onSubmit={handleCreate} noValidate>
          {createError && (
            <div className="alert alert-error" role="alert">
              {createError}
              {createUnusable && (
                <>
                  {" "}
                  Go back to step 2 to untick or replace them.{" "}
                  <button type="button" className="btn btn-ghost" onClick={() => goToStep(1)}>
                    Back to review
                  </button>
                </>
              )}
            </div>
          )}

          <div className="card" style={{ marginBottom: 20 }}>
            <div className="field" style={{ marginBottom: 6 }}>
              <label htmlFor="testTitle">Test title</label>
              <input
                id="testTitle"
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                onBlur={() => setTitleTouched(true)}
                placeholder="e.g. Fractions - weekly check"
                aria-invalid={titleTouched && !!titleProblem}
                aria-describedby="testTitlePrivacyHint testTitleHint"
                autoFocus
              />
              {/* Use case 15: CREATE TEST - students see the title (KNOWN_ISSUES #29) */}
              <p id="testTitlePrivacyHint" className="field-hint">
                Students see this title. Don't include names or marks.
              </p>
            </div>
            <p id="testTitleHint" className="field-hint" style={{ marginTop: 0 }}>
              {titleTouched && titleProblem ? (
                <span className="field-error">{titleProblem}</span>
              ) : (
                `${trimmedTitle.length}/${MAX_TITLE} characters`
              )}
            </p>
          </div>

          <div className="card" style={{ marginBottom: 20 }}>
            <h2 className="section-title">Summary</h2>
            <dl className="summary-list">
              <dt>Class</dt>
              <dd>
                {classInfo.name} (Class {classInfo.grade})
              </dd>
              <dt>Subject</dt>
              <dd>{subjectName || "—"}</dd>
              <dt>Chapters</dt>
              <dd>{distinct(chosen.map((q) => q.chapter_name)).join(", ") || "—"}</dd>
              <dt>Topics</dt>
              <dd>{distinct(chosen.flatMap((q) => (q.topics || []).map((t) => t.name))).join(", ") || "—"}</dd>
              <dt>Questions</dt>
              <dd>{selectedCount}</dd>
              <dt>Created on</dt>
              <dd className="text-muted">Set automatically when you create the test.</dd>
            </dl>

            <h3 className="section-title" style={{ fontSize: "1rem", marginTop: 20 }}>
              Questions in order
            </h3>
            <ol className="summary-questions">
              {chosen.map((q) => (
                <li key={q.id}>{q.text}</li>
              ))}
            </ol>
          </div>

          {!selectionOk && (
            <div className="alert alert-error" role="alert">
              {overMax
                ? `A test can have at most ${MAX_COUNT} questions. Go back and untick some.`
                : "Select at least one question."}
            </div>
          )}

          <div className="flex-between">
            <button type="button" className="btn btn-ghost" onClick={() => goToStep(1)} disabled={creating}>
              ← Back
            </button>
            <button type="submit" className="btn btn-marigold" disabled={creating || !selectionOk}>
              {creating ? "Creating..." : "Create test"}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
