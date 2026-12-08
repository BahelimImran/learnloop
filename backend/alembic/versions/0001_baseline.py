"""baseline: full LearnLoop schema (D-001)

Creates every table (auth, classes, tests, plus the D-001 syllabus, question bank,
test snapshot and per-question answers) and the Postgres enum types roleenum,
submissionstatus, question_type and difficulty. Downgrade drops all of it.

Generated against an empty database, then edited by hand: the enum types are
created once up front and referenced with create_type=False, because
question_type and difficulty are shared by two tables, and autogenerate never
drops enum types on downgrade.

Revision ID: 0001
Revises:
Create Date: 2026-12-06

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0001'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

roleenum = postgresql.ENUM('student', 'teacher', 'admin', name='roleenum', create_type=False)
submissionstatus = postgresql.ENUM(
    'assigned', 'in_progress', 'completed', name='submissionstatus', create_type=False
)
question_type = postgresql.ENUM('mcq', name='question_type', create_type=False)
difficulty = postgresql.ENUM('easy', 'medium', 'hard', name='difficulty', create_type=False)

ENUM_TYPES = (roleenum, submissionstatus, question_type, difficulty)


def upgrade() -> None:
    bind = op.get_bind()
    for enum_type in ENUM_TYPES:
        enum_type.create(bind)  # fails loudly if the type already exists (not a fresh DB)

    op.create_table('audit_logs',
    sa.Column('id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('user_email', sa.String(), nullable=True),
    sa.Column('action', sa.String(), nullable=False),
    sa.Column('ip_address', sa.String(), nullable=True),
    sa.Column('detail', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('subjects',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('grade', sa.SmallInteger(), nullable=False),
    sa.Column('slug', sa.String(length=40), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('sort_order', sa.SmallInteger(), server_default=sa.text('0'), nullable=False),
    sa.CheckConstraint('grade BETWEEN 1 AND 12', name='ck_subjects_grade'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('grade', 'slug', name='uq_subjects_grade_slug')
    )
    op.create_table('users',
    sa.Column('id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('email', sa.String(), nullable=False),
    sa.Column('hashed_password', sa.String(), nullable=False),
    sa.Column('role', roleenum, nullable=False),
    sa.Column('is_verified', sa.Boolean(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('failed_login_attempts', sa.Integer(), nullable=False),
    sa.Column('locked_until', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_users_email'), 'users', ['email'], unique=True)
    op.create_table('chapters',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('subject_id', sa.Integer(), nullable=False),
    sa.Column('number', sa.SmallInteger(), nullable=False),
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.ForeignKeyConstraint(['subject_id'], ['subjects.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('subject_id', 'number', name='uq_chapters_subject_number')
    )
    op.create_table('classes',
    sa.Column('id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('grade', sa.SmallInteger(), nullable=False),
    sa.Column('teacher_id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('join_code', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.CheckConstraint('grade BETWEEN 1 AND 12', name='ck_classes_grade'),
    sa.ForeignKeyConstraint(['teacher_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_classes_join_code'), 'classes', ['join_code'], unique=True)
    op.create_table('refresh_tokens',
    sa.Column('id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('user_id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('token', sa.String(), nullable=False),
    sa.Column('revoked', sa.Boolean(), nullable=False),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_refresh_tokens_token'), 'refresh_tokens', ['token'], unique=True)
    op.create_table('verification_tokens',
    sa.Column('id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('user_id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('token', sa.String(), nullable=False),
    sa.Column('purpose', sa.String(), nullable=False),
    sa.Column('used', sa.Boolean(), nullable=False),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_verification_tokens_token'), 'verification_tokens', ['token'], unique=True)
    op.create_table('class_memberships',
    sa.Column('id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('student_id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('class_id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('joined_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['class_id'], ['classes.id'], ),
    sa.ForeignKeyConstraint(['student_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('student_id', 'class_id', name='uq_student_class')
    )
    op.create_table('questions',
    sa.Column('id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('owner_id', sa.UUID(as_uuid=False), nullable=True),
    sa.Column('type', question_type, server_default=sa.text("'mcq'"), nullable=False),
    sa.Column('chapter_id', sa.Integer(), nullable=False),
    sa.Column('difficulty', difficulty, nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('body', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('explanation', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['chapter_id'], ['chapters.id'], ),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_questions_chapter_difficulty_live', 'questions', ['chapter_id', 'difficulty'], unique=False, postgresql_where=sa.text('deleted_at IS NULL'))
    op.create_index('ix_questions_owner_live', 'questions', ['owner_id'], unique=False, postgresql_where=sa.text('deleted_at IS NULL'))
    op.create_table('tests',
    sa.Column('id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('title', sa.String(), nullable=False),
    sa.Column('class_id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('subject_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.Column('locked_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['class_id'], ['classes.id'], ),
    sa.ForeignKeyConstraint(['subject_id'], ['subjects.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_tests_class_id'), 'tests', ['class_id'], unique=False)
    op.create_table('topics',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('chapter_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('sort_order', sa.SmallInteger(), server_default=sa.text('0'), nullable=False),
    sa.ForeignKeyConstraint(['chapter_id'], ['chapters.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('chapter_id', 'name', name='uq_topics_chapter_name')
    )
    op.create_table('question_topics',
    sa.Column('question_id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('topic_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['question_id'], ['questions.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['topic_id'], ['topics.id'], ),
    sa.PrimaryKeyConstraint('question_id', 'topic_id', name='pk_question_topics')
    )
    op.create_index('ix_question_topics_topic_id', 'question_topics', ['topic_id'], unique=False)
    op.create_table('test_assignments',
    sa.Column('id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('test_id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('student_id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('status', submissionstatus, nullable=False),
    sa.Column('score', sa.Integer(), nullable=True),
    sa.Column('total', sa.SmallInteger(), nullable=True),
    sa.Column('assigned_at', sa.DateTime(), nullable=True),
    sa.Column('submitted_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['student_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['test_id'], ['tests.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('test_id', 'student_id', name='uq_test_student')
    )
    op.create_index(op.f('ix_test_assignments_test_id'), 'test_assignments', ['test_id'], unique=False)
    op.create_table('test_questions',
    sa.Column('id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('test_id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('position', sa.SmallInteger(), nullable=False),
    sa.Column('source_question_id', sa.UUID(as_uuid=False), nullable=True),
    sa.Column('type', question_type, nullable=False),
    sa.Column('chapter_id', sa.Integer(), nullable=False),
    sa.Column('chapter_name', sa.String(length=160), nullable=False),
    sa.Column('topics', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('difficulty', difficulty, nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('body', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('explanation', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['chapter_id'], ['chapters.id'], ),
    sa.ForeignKeyConstraint(['source_question_id'], ['questions.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['test_id'], ['tests.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('test_id', 'position', name='uq_test_questions_test_position'),
    sa.UniqueConstraint('test_id', 'source_question_id', name='uq_test_questions_test_source')
    )
    op.create_index('ix_test_questions_source_question_id', 'test_questions', ['source_question_id'], unique=False)
    op.create_table('assignment_answers',
    sa.Column('id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('assignment_id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('test_question_id', sa.UUID(as_uuid=False), nullable=False),
    sa.Column('chosen_key', sa.String(length=1), nullable=True),
    sa.Column('is_correct', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['assignment_id'], ['test_assignments.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['test_question_id'], ['test_questions.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('assignment_id', 'test_question_id', name='uq_assignment_answers_assignment_question')
    )


def downgrade() -> None:
    op.drop_table('assignment_answers')
    op.drop_index('ix_test_questions_source_question_id', table_name='test_questions')
    op.drop_table('test_questions')
    op.drop_index(op.f('ix_test_assignments_test_id'), table_name='test_assignments')
    op.drop_table('test_assignments')
    op.drop_index('ix_question_topics_topic_id', table_name='question_topics')
    op.drop_table('question_topics')
    op.drop_table('topics')
    op.drop_index(op.f('ix_tests_class_id'), table_name='tests')
    op.drop_table('tests')
    op.drop_index('ix_questions_owner_live', table_name='questions', postgresql_where=sa.text('deleted_at IS NULL'))
    op.drop_index('ix_questions_chapter_difficulty_live', table_name='questions', postgresql_where=sa.text('deleted_at IS NULL'))
    op.drop_table('questions')
    op.drop_table('class_memberships')
    op.drop_index(op.f('ix_verification_tokens_token'), table_name='verification_tokens')
    op.drop_table('verification_tokens')
    op.drop_index(op.f('ix_refresh_tokens_token'), table_name='refresh_tokens')
    op.drop_table('refresh_tokens')
    op.drop_index(op.f('ix_classes_join_code'), table_name='classes')
    op.drop_table('classes')
    op.drop_table('chapters')
    op.drop_index(op.f('ix_users_email'), table_name='users')
    op.drop_table('users')
    op.drop_table('subjects')
    op.drop_table('audit_logs')

    bind = op.get_bind()
    for enum_type in reversed(ENUM_TYPES):
        enum_type.drop(bind, checkfirst=True)
