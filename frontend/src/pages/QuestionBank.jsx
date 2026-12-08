// Use case 21: Browse question bank (Teacher)
// Use case 22: Write own question - "My questions" tab
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import api, { getErrorMessage } from "../api";
import SyllabusPicker from "../components/SyllabusPicker";
import QuestionCard from "../components/QuestionCard";
import QuestionForm from "../components/QuestionForm";

const PAGE_SIZE = 50;
const DEFAULT_GRADE = 6;

function parseGrade(raw) {
  const n = Number(raw);
  return Number.isInteger(n) && n >= 1 && n <= 12 ? n : null;
}

export default function QuestionBank() {
  // Deep link from Create test's "Write a question": /teacher/bank?tab=mine&new=1&grade=6
  const [searchParams, setSearchParams] = useSearchParams();
  const [tab, setTab] = useState(searchParams.get("tab") === "mine" ? "mine" : "browse");
  const [openNew] = useState(() => searchParams.get("new") === "1");
  const [linkGrade] = useState(() => parseGrade(searchParams.get("grade")));

  // Read the deep-link params once, then clear them so a reload doesn't reopen the form.
  useEffect(() => {
    if (searchParams.toString()) setSearchParams({}, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="page-eyebrow">Teacher tools</p>
          <h1 className="page-title">Question bank</h1>
          <p className="page-desc">
            Browse ready-made CBSE / NCERT questions by grade, subject and chapter, or write your own under My
            questions. Answers and explanations are shown so you can check each question before using it in a test.
          </p>
        </div>
      </div>

      <div className="nav-links" role="tablist" aria-label="Question bank sections" style={{ marginBottom: 20, gap: 18 }}>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "browse"}
          className="linklike"
          onClick={() => setTab("browse")}
          style={{ fontWeight: tab === "browse" ? 700 : 500 }}
        >
          Browse
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "mine"}
          className="linklike"
          onClick={() => setTab("mine")}
          style={{ fontWeight: tab === "mine" ? 700 : 500 }}
        >
          My questions
        </button>
      </div>

      {tab === "browse" && <BrowseTab />}

      {tab === "mine" && <MyQuestionsTab openNew={openNew} defaultGrade={linkGrade ?? DEFAULT_GRADE} />}
    </div>
  );
}

// Use case 22: Write own question - list, create, edit and delete the teacher's own MCQs
function MyQuestionsTab({ openNew = false, defaultGrade = DEFAULT_GRADE }) {
  const [page, setPage] = useState(0);
  const [data, setData] = useState({ items: [], total: 0 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  // null = closed, "new" = create, or the QuestionOut being edited
  const [editing, setEditing] = useState(openNew ? "new" : null);
  const [notice, setNotice] = useState("");
  const [actionError, setActionError] = useState("");
  const [deletingId, setDeletingId] = useState(null);

  // Use case 22: GET /questions?mine=true (newest first)
  useEffect(() => {
    let ignore = false;
    setLoading(true);
    setError("");
    api
      .get("/questions", { params: { mine: true, limit: PAGE_SIZE, offset: page * PAGE_SIZE } })
      .then((res) => {
        if (ignore) return;
        const items = res.data.items || [];
        const total = res.data.total || 0;
        // The last question on a later page was deleted: step back a page.
        if (items.length === 0 && page > 0 && total > 0) {
          setPage((p) => p - 1);
          return;
        }
        setData({ items, total });
      })
      .catch((err) => {
        if (!ignore) {
          setData({ items: [], total: 0 });
          setError(getErrorMessage(err, "Couldn't load your questions."));
        }
      })
      .finally(() => {
        if (!ignore) setLoading(false);
      });
    return () => {
      ignore = true;
    };
  }, [page, reloadKey]);

  function openForm(target) {
    setNotice("");
    setActionError("");
    setEditing(target);
  }

  function handleSaved(_question, isNew) {
    setEditing(null);
    setNotice(isNew ? "Question saved. It now shows up in your bank and when you generate a test." : "Changes saved.");
    if (isNew && page !== 0) setPage(0);
    else setReloadKey((k) => k + 1);
  }

  // Use case 22: DELETE /questions/{id} (soft delete; tests keep their copy)
  async function handleDelete(q) {
    const ok = window.confirm(
      "Delete this question? It disappears from your bank. Tests that already use it keep their copy."
    );
    if (!ok) return;
    setNotice("");
    setActionError("");
    setDeletingId(q.id);
    try {
      await api.delete(`/questions/${q.id}`);
      setNotice("Question deleted.");
      setReloadKey((k) => k + 1);
    } catch (err) {
      setActionError(getErrorMessage(err, "Couldn't delete the question."));
    } finally {
      setDeletingId(null);
    }
  }

  const firstShown = data.total === 0 ? 0 : page * PAGE_SIZE + 1;
  const lastShown = Math.min((page + 1) * PAGE_SIZE, data.total);
  const hasPrev = page > 0;
  const hasNext = (page + 1) * PAGE_SIZE < data.total;

  return (
    <div role="tabpanel">
      <div className="flex-between" style={{ marginBottom: 16 }}>
        <p className="text-muted" style={{ margin: 0 }}>
          Questions you write are private to you. Use them in your own tests alongside the LearnLoop bank.
        </p>
        <button type="button" className="btn btn-primary" onClick={() => openForm("new")}>
          + New question
        </button>
      </div>

      {notice && (
        <div className="alert alert-success" role="status">
          {notice}
        </div>
      )}
      {actionError && (
        <div className="alert alert-error" role="alert">
          {actionError}
        </div>
      )}

      {loading && <div className="center-loading">Loading your questions...</div>}

      {!loading && error && (
        <div className="alert alert-error">
          {error}{" "}
          <button type="button" className="btn btn-ghost" onClick={() => setReloadKey((k) => k + 1)}>
            Try again
          </button>
        </div>
      )}

      {!loading && !error && data.items.length === 0 && (
        <div className="empty-state card">
          <p>You haven't written any questions yet.</p>
          <button type="button" className="btn btn-primary" onClick={() => openForm("new")}>
            Write your first question
          </button>
        </div>
      )}

      {!loading && !error && data.items.length > 0 && (
        <>
          <p className="text-muted" role="status" style={{ marginTop: 0 }}>
            Showing {firstShown}–{lastShown} of {data.total} question{data.total === 1 ? "" : "s"}
          </p>
          <div className="grid">
            {data.items.map((q) => (
              <QuestionCard
                key={q.id}
                question={q}
                showAnswer
                footer={
                  <div style={{ display: "flex", gap: 8 }}>
                    <button type="button" className="btn btn-ghost" onClick={() => openForm(q)} disabled={deletingId === q.id}>
                      Edit
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost"
                      onClick={() => handleDelete(q)}
                      disabled={deletingId === q.id}
                    >
                      {deletingId === q.id ? "Deleting..." : "Delete"}
                    </button>
                  </div>
                }
              />
            ))}
          </div>
          {(hasPrev || hasNext) && (
            <div className="flex-between mt-24">
              <button type="button" className="btn btn-ghost" disabled={!hasPrev} onClick={() => setPage(page - 1)}>
                Previous
              </button>
              <span className="text-muted">
                Page {page + 1} of {Math.max(1, Math.ceil(data.total / PAGE_SIZE))}
              </span>
              <button type="button" className="btn btn-ghost" disabled={!hasNext} onClick={() => setPage(page + 1)}>
                Next
              </button>
            </div>
          )}
        </>
      )}

      {editing && (
        <QuestionForm
          question={editing === "new" ? null : editing}
          defaultGrade={defaultGrade}
          onSaved={handleSaved}
          onClose={() => setEditing(null)}
        />
      )}
    </div>
  );
}

// Use case 21: Browse question bank - filters, list and pagination
function BrowseTab() {
  const [filters, setFilters] = useState({
    grade: DEFAULT_GRADE,
    subjectId: null,
    chapterId: null,
    topicIds: [],
    difficulty: null,
  });
  const [page, setPage] = useState(0);
  const [data, setData] = useState({ items: [], total: 0 });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  const ready = filters.subjectId != null && filters.chapterId != null;
  const topicKey = filters.topicIds.join(",");

  function handleFiltersChange(next) {
    setFilters(next);
    setPage(0);
  }

  // Use case 21: GET /questions with the chosen filters
  useEffect(() => {
    if (!ready) {
      setData({ items: [], total: 0 });
      setError("");
      setLoading(false);
      return undefined;
    }
    let ignore = false;
    setLoading(true);
    setError("");
    api
      .get("/questions", {
        params: {
          subject_id: filters.subjectId,
          chapter_id: filters.chapterId,
          topic_ids: filters.topicIds.length > 0 ? filters.topicIds : undefined,
          difficulty: filters.difficulty || undefined,
          limit: PAGE_SIZE,
          offset: page * PAGE_SIZE,
        },
        // Send repeated keys (topic_ids=1&topic_ids=2), which is what FastAPI expects for list[int].
        paramsSerializer: { indexes: null },
      })
      .then((res) => {
        if (!ignore) setData({ items: res.data.items || [], total: res.data.total || 0 });
      })
      .catch((err) => {
        if (!ignore) {
          setData({ items: [], total: 0 });
          setError(getErrorMessage(err, "Couldn't load questions."));
        }
      })
      .finally(() => {
        if (!ignore) setLoading(false);
      });
    return () => {
      ignore = true;
    };
    // topicKey stands in for filters.topicIds so a new array with the same topics doesn't refetch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, filters.subjectId, filters.chapterId, topicKey, filters.difficulty, page, reloadKey]);

  function goToPage(next) {
    setPage(next);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  const firstShown = data.total === 0 ? 0 : page * PAGE_SIZE + 1;
  const lastShown = Math.min((page + 1) * PAGE_SIZE, data.total);
  const hasPrev = page > 0;
  const hasNext = (page + 1) * PAGE_SIZE < data.total;

  return (
    <div role="tabpanel">
      <div className="card" style={{ marginBottom: 20 }}>
        <SyllabusPicker grade={DEFAULT_GRADE} value={filters} onChange={handleFiltersChange} />
      </div>

      {!ready && (
        <div className="empty-state card">
          <p>Pick a subject and a chapter to see questions.</p>
        </div>
      )}

      {ready && loading && <div className="center-loading">Loading questions...</div>}

      {ready && !loading && error && (
        <div className="alert alert-error">
          {error}{" "}
          <button type="button" className="btn btn-ghost" onClick={() => setReloadKey((k) => k + 1)}>
            Try again
          </button>
        </div>
      )}

      {ready && !loading && !error && data.items.length === 0 && (
        <div className="empty-state card">
          <p>No questions found for these filters. Try fewer topics or any difficulty.</p>
        </div>
      )}

      {ready && !loading && !error && data.items.length > 0 && (
        <>
          <p className="text-muted" role="status" style={{ marginTop: 0 }}>
            Showing {firstShown}–{lastShown} of {data.total} question{data.total === 1 ? "" : "s"}
          </p>
          <div className="grid">
            {data.items.map((q) => (
              <QuestionCard key={q.id} question={q} showAnswer />
            ))}
          </div>
          {(hasPrev || hasNext) && (
            <div className="flex-between mt-24">
              <button type="button" className="btn btn-ghost" disabled={!hasPrev} onClick={() => goToPage(page - 1)}>
                Previous
              </button>
              <span className="text-muted">
                Page {page + 1} of {Math.max(1, Math.ceil(data.total / PAGE_SIZE))}
              </span>
              <button type="button" className="btn btn-ghost" disabled={!hasNext} onClick={() => goToPage(page + 1)}>
                Next
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
