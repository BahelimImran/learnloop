// Use case 15: CREATE TEST - "Add questions" while reviewing a test: browse the bank (UC 21)
// and the teacher's own questions (UC 22), limited to the test's subject.
import { useEffect, useId, useRef, useState } from "react";
import api, { getErrorMessage } from "../api";
import SyllabusPicker from "./SyllabusPicker";
import QuestionCard from "./QuestionCard";

const PAGE_SIZE = 20;

/**
 * Props:
 * - grade: the class grade (fixed).
 * - subjectId: the test's subject (fixed; questions from other subjects would be rejected).
 * - defaultChapterId: the chapter the picker starts at (the one used to generate).
 * - existingIds: Set of question ids already in the test list. They show as "Added".
 * - onAdd(question): appends one QuestionOut to the list.
 * - onClose()
 */
export default function AddQuestionsModal({ grade, subjectId, defaultChapterId, existingIds, onAdd, onClose }) {
  const uid = useId();
  const closeRef = useRef(null);
  const [filters, setFilters] = useState({
    grade,
    subjectId,
    chapterId: defaultChapterId ?? null,
    topicIds: [],
    difficulty: null,
  });
  const [mineOnly, setMineOnly] = useState(false);
  const [data, setData] = useState({ items: [], total: 0 });
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [addedCount, setAddedCount] = useState(0);
  // Bumped on every filter change, so a late "Load more" answer for old filters is ignored.
  const requestSeq = useRef(0);

  const ready = filters.chapterId != null;
  const topicKey = filters.topicIds.join(",");

  // Focus the dialog on open and give focus back to the opener on close.
  useEffect(() => {
    const opener = document.activeElement;
    closeRef.current?.focus();
    return () => {
      if (opener && typeof opener.focus === "function") opener.focus();
    };
  }, []);

  useEffect(() => {
    function onKey(e) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  // The subject never changes here: keep it pinned whatever the picker sends back.
  function handleFiltersChange(next) {
    setFilters({ ...next, grade, subjectId });
  }

  function buildParams(offset) {
    return {
      subject_id: subjectId,
      chapter_id: filters.chapterId,
      topic_ids: filters.topicIds.length > 0 ? filters.topicIds : undefined,
      difficulty: filters.difficulty || undefined,
      mine: mineOnly || undefined,
      limit: PAGE_SIZE,
      offset,
    };
  }

  // Use case 21/22: GET /questions for the chosen chapter (first page)
  useEffect(() => {
    requestSeq.current += 1;
    const seq = requestSeq.current;
    if (!ready) {
      setData({ items: [], total: 0 });
      setError("");
      setLoading(false);
      return;
    }
    setLoading(true);
    setLoadingMore(false);
    setError("");
    api
      .get("/questions", { params: buildParams(0), paramsSerializer: { indexes: null } })
      .then((res) => {
        if (seq === requestSeq.current) setData({ items: res.data.items || [], total: res.data.total || 0 });
      })
      .catch((err) => {
        if (seq === requestSeq.current) {
          setData({ items: [], total: 0 });
          setError(getErrorMessage(err, "Couldn't load questions."));
        }
      })
      .finally(() => {
        if (seq === requestSeq.current) setLoading(false);
      });
    // topicKey stands in for filters.topicIds so a new array with the same topics doesn't refetch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, filters.chapterId, topicKey, filters.difficulty, mineOnly, reloadKey]);

  // Use case 21/22: next page, appended below
  async function handleLoadMore() {
    if (loadingMore || loading) return;
    const seq = requestSeq.current;
    setLoadingMore(true);
    setError("");
    try {
      const res = await api.get("/questions", {
        params: buildParams(data.items.length),
        paramsSerializer: { indexes: null },
      });
      if (seq !== requestSeq.current) return;
      setData((prev) => {
        const seen = new Set(prev.items.map((q) => q.id));
        const more = (res.data.items || []).filter((q) => !seen.has(q.id));
        return { items: [...prev.items, ...more], total: res.data.total ?? prev.total };
      });
    } catch (err) {
      if (seq === requestSeq.current) setError(getErrorMessage(err, "Couldn't load more questions."));
    } finally {
      if (seq === requestSeq.current) setLoadingMore(false);
    }
  }

  function handleAdd(q) {
    if (existingIds.has(q.id)) return;
    onAdd(q);
    setAddedCount((n) => n + 1);
  }

  const hasMore = data.items.length < data.total;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-card modal-card-wide"
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${uid}-title`}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex-between" style={{ alignItems: "flex-start" }}>
          <div>
            <h2 id={`${uid}-title`} className="page-title" style={{ fontSize: "1.4rem", marginBottom: 6 }}>
              Add questions
            </h2>
            <p className="field-hint" style={{ marginTop: 0, marginBottom: 18 }}>
              From the LearnLoop bank and your own questions, for this test's subject. Added questions go to the end
              of the list, already selected.
            </p>
          </div>
          <button ref={closeRef} type="button" className="btn btn-ghost" onClick={onClose}>
            Done
          </button>
        </div>

        <SyllabusPicker
          grade={grade}
          gradeLocked
          subjectLocked
          value={filters}
          onChange={handleFiltersChange}
        />

        <label className={`check-row ${mineOnly ? "checked" : ""}`} style={{ display: "inline-flex", marginBottom: 18 }}>
          <input type="checkbox" checked={mineOnly} onChange={(e) => setMineOnly(e.target.checked)} />
          My questions only
        </label>

        {addedCount > 0 && (
          <p className="text-muted" role="status" style={{ marginTop: 0 }}>
            {addedCount} question{addedCount === 1 ? "" : "s"} added.
          </p>
        )}

        {!ready && (
          <div className="empty-state">
            <p>Pick a chapter to see questions.</p>
          </div>
        )}

        {ready && loading && <div className="center-loading">Loading questions...</div>}

        {ready && !loading && error && (
          <div className="alert alert-error" role="alert">
            {error}{" "}
            <button type="button" className="btn btn-ghost" onClick={() => setReloadKey((k) => k + 1)}>
              Try again
            </button>
          </div>
        )}

        {ready && !loading && !error && data.items.length === 0 && (
          <div className="empty-state">
            <p>
              {mineOnly
                ? "You have no questions in this chapter with these filters."
                : "No questions found for these filters. Try fewer topics or any difficulty."}
            </p>
          </div>
        )}

        {ready && !loading && data.items.length > 0 && (
          <>
            <p className="text-muted" style={{ marginTop: 0 }}>
              Showing {data.items.length} of {data.total} question{data.total === 1 ? "" : "s"}
            </p>
            <div className="grid">
              {data.items.map((q) => {
                const inList = existingIds.has(q.id);
                return (
                  <QuestionCard
                    key={q.id}
                    question={q}
                    showAnswer
                    footer={
                      <button
                        type="button"
                        className={inList ? "btn btn-ghost" : "btn btn-marigold"}
                        onClick={() => handleAdd(q)}
                        disabled={inList}
                      >
                        {inList ? "Added" : "Add to test"}
                      </button>
                    }
                  />
                );
              })}
            </div>
            {hasMore && (
              <div className="mt-24" style={{ textAlign: "center" }}>
                <button type="button" className="btn btn-ghost" onClick={handleLoadMore} disabled={loadingMore}>
                  {loadingMore ? "Loading..." : "Load more"}
                </button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
