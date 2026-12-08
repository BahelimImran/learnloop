"""Syllabus + question bank endpoints (D-001). Teachers only; logic lives in
services/question_bank.py."""
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..deps import log_action, require_roles
from ..models import Difficulty, RoleEnum
from ..services import question_bank

router = APIRouter(tags=["questions"])


# Use case 21: Browse question bank - grade -> subject -> chapter -> topic lists
@router.get("/syllabus/{grade}", response_model=schemas.SyllabusOut)
def get_syllabus(
    grade: int = Path(ge=1, le=12),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    return question_bank.load_syllabus(db, grade)


# Use case 21: Browse question bank
# Use case 22: list own questions (mine=true)
@router.get("/questions", response_model=schemas.QuestionPage)
def list_questions(
    subject_id: Optional[int] = None,
    chapter_id: Optional[int] = None,
    topic_ids: list[int] = Query(default=[]),
    difficulty: Optional[Difficulty] = None,
    mine: bool = False,
    class_id: Optional[uuid.UUID] = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    return question_bank.browse_questions(
        db,
        current_user,
        subject_id=subject_id,
        chapter_id=chapter_id,
        topic_ids=topic_ids,
        difficulty=difficulty,
        mine=mine,
        class_id=class_id,
        limit=limit,
        offset=offset,
    )


# Use case 22: Write own question - create (private to the teacher)
@router.post(
    "/questions", response_model=schemas.QuestionOut, status_code=status.HTTP_201_CREATED
)
def create_question(
    payload: schemas.QuestionWrite,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    question = question_bank.create_own_question(db, current_user, payload)
    out = question_bank.to_question_out(question, current_user.id)
    # log_action commits, so the question and its audit row are saved together.
    log_action(db, request, "QUESTION_CREATED", current_user.email, f"question={question.id}")
    return out


# Use case 22: Write own question - edit. Tests keep their snapshot (rule 4).
@router.put("/questions/{question_id}", response_model=schemas.QuestionOut)
def update_question(
    question_id: uuid.UUID,
    payload: schemas.QuestionWrite,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    question = question_bank.update_own_question(db, question_id, current_user, payload)
    out = question_bank.to_question_out(question, current_user.id)
    log_action(db, request, "QUESTION_UPDATED", current_user.email, f"question={question.id}")
    return out


# Use case 22: Write own question - delete (soft, ADR-005). Tests keep their snapshot.
@router.delete("/questions/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_question(
    question_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    question_bank.delete_own_question(db, question_id, current_user)
    log_action(db, request, "QUESTION_DELETED", current_user.email, f"question={question_id}")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# Use case 23: Generate questions - random set from the bank for a class the teacher owns.
# Nothing is saved, so there is no audit entry (S-003 rule 4).
@router.post("/questions/generate", response_model=schemas.GenerateOut)
def generate_questions(
    payload: schemas.GenerateRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    return question_bank.generate(db, current_user, payload)
