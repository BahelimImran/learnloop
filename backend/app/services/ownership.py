"""Ownership checks shared by the routers (D-001, services/ownership.py).

A role check (deps.require_roles) is not enough: the caller must also own the row.
Every helper returns the row, or raises 404 so the response never reveals that a
row owned by someone else exists. IDs may be a uuid.UUID or a str; a malformed
str is treated as "not found" instead of reaching Postgres as a DataError (500).
"""
import uuid
from typing import Union

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from .. import models

IdLike = Union[str, uuid.UUID]


def _normalise_id(value: IdLike, not_found: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=not_found)


# Use case 13: teacher owns the class
def get_owned_class(db: Session, class_id: IdLike, teacher: models.User) -> models.ClassRoom:
    detail = "Class not found"
    cid = _normalise_id(class_id, detail)
    class_room = (
        db.query(models.ClassRoom)
        .filter(models.ClassRoom.id == cid, models.ClassRoom.teacher_id == teacher.id)
        .first()
    )
    if class_room is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)
    return class_room


# Use case 15: teacher owns the test (through the test's class).
# for_update=True locks the tests row (SELECT ... FOR UPDATE OF tests) until commit, so
# assign/delete on the same test run one after the other (S-004).
def get_owned_test(
    db: Session, test_id: IdLike, teacher: models.User, for_update: bool = False
) -> models.Test:
    detail = "Test not found"
    tid = _normalise_id(test_id, detail)
    query = (
        db.query(models.Test)
        .join(models.ClassRoom, models.ClassRoom.id == models.Test.class_id)
        .filter(models.Test.id == tid, models.ClassRoom.teacher_id == teacher.id)
    )
    if for_update:
        query = query.with_for_update(of=models.Test).populate_existing()
    test = query.first()
    if test is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)
    return test


# Use case 17/18/24: student owns the assignment.
# for_update=True locks the test_assignments row (SELECT ... FOR UPDATE) until commit, so
# two submits of the same assignment run one after the other (S-005, ADR-003).
def get_own_assignment(
    db: Session, assignment_id: IdLike, student: models.User, for_update: bool = False
) -> models.TestAssignment:
    detail = "Assignment not found"
    aid = _normalise_id(assignment_id, detail)
    query = db.query(models.TestAssignment).filter(
        models.TestAssignment.id == aid,
        models.TestAssignment.student_id == student.id,
    )
    if for_update:
        query = query.with_for_update().populate_existing()
    assignment = query.first()
    if assignment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)
    return assignment


# Use case 19: teacher owns the assignment (assignment -> test -> class)
def get_teacher_assignment(
    db: Session, assignment_id: IdLike, teacher: models.User
) -> models.TestAssignment:
    detail = "Assignment not found"
    aid = _normalise_id(assignment_id, detail)
    assignment = (
        db.query(models.TestAssignment)
        .join(models.Test, models.Test.id == models.TestAssignment.test_id)
        .join(models.ClassRoom, models.ClassRoom.id == models.Test.class_id)
        .filter(
            models.TestAssignment.id == aid,
            models.ClassRoom.teacher_id == teacher.id,
        )
        .first()
    )
    if assignment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)
    return assignment
