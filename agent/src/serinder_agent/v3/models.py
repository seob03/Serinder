"""모델은 의미 행동만 제안한다. 실행 상태와 도구 인자는 코드가 소유한다."""
from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, TypeAdapter, model_validator

from ..models import DateSpec as SharedDateSpec


class DateSpec(SharedDateSpec):
    model_config = ConfigDict(extra='forbid', populate_by_name=True)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Reference(StrictModel):
    ref: StrictStr = Field(min_length=1)
    field: Literal[
        'id', 'title', 'content', 'body', 'text', 'summary', 'courseName', 'sourceUrl',
        'publishedAt', 'dueAt', 'start', 'end', 'date', 'startsAt', 'endsAt', 'value',
    ] | None = None


class TargetReference(StrictModel):
    """A Todo identity reference; field=id is accepted only as an identity hint."""
    ref: StrictStr = Field(min_length=1)
    field: Literal['id'] | None = None


Text = Union[StrictStr, Reference]
DateValue = Union[StrictStr, Reference, DateSpec]


class TargetExists(StrictModel):
    model_config = ConfigDict(extra='forbid', frozen=True)
    kind: Literal['target_exists']
    query: StrictStr = Field(min_length=1)

    @model_validator(mode='after')
    def nonblank_query(self):
        if not self.query.strip():
            raise ValueError('target_exists requires an explicit query')
        return self


class ReadCompletion(StrictModel):
    """Machine-checkable information a read goal must establish."""
    evidence: Literal['notices', 'notice_detail', 'todos', 'planner', 'deadlines',
                      'schedule', 'course', 'sync']
    query: StrictStr | None = None
    period: DateSpec | None = None
    required: list[Literal['notice', 'todo', 'planner', 'deadlines', 'slots', 'date']] = Field(
        default_factory=list,
    )

    @model_validator(mode='after')
    def scoped_requirement(self):
        if self.evidence == 'todos' and (self.query is None or not self.query.strip()):
            raise ValueError('Todo read completion requires an explicit query')
        if len(set(self.required)) != len(self.required):
            raise ValueError('read completion requirements must be unique')
        return self


class ScheduleRequest(StrictModel):
    """User-owned values shared by create and schedule goals."""

    target_intent: Literal['new', 'existing']
    title: StrictStr | None = Field(default=None, min_length=1)
    query: StrictStr | None = Field(default=None, min_length=1)
    start: Union[StrictStr, DateSpec] | None = None
    duration: StrictInt | None = Field(default=None, ge=30, le=1440)
    title_source: Literal['user', 'existing'] | None = None
    start_source: Literal['user', 'existing'] | None = None
    duration_source: Literal['user', 'existing', 'default'] | None = None

class Goal(StrictModel):
    id: StrictStr = Field(min_length=1)
    description: StrictStr = Field(min_length=1)
    kind: Literal['read', 'compare', 'create', 'update', 'delete', 'place', 'move', 'resize', 'remove', 'unsupported']
    depends_on: list[StrictStr] = Field(default_factory=list)
    condition: TargetExists | None = Field(default=None, frozen=True)
    completion: ReadCompletion | None = Field(default=None, frozen=True)
    schedule: ScheduleRequest | None = None

    @model_validator(mode='after')
    def conditional_target_mutation(self):
        if self.condition and self.kind not in {'update', 'delete', 'place', 'move', 'resize', 'remove'}:
            raise ValueError('target_exists requires a mutation of an existing Todo')
        if self.completion and self.kind != 'read':
            raise ValueError('read completion is allowed only on read goals')
        if self.schedule and self.kind not in {'create', 'place', 'move', 'resize'}:
            raise ValueError('schedule context is allowed only on scheduling goals')
        if self.schedule and self.schedule.target_intent == 'existing' and self.kind == 'create':
            raise ValueError('existing schedule target cannot create a Todo')
        return self


class GoalPlan(StrictModel):
    goals: list[Goal] = Field(min_length=1, max_length=12)

    @model_validator(mode='after')
    def unique_goals(self):
        if len({g.id for g in self.goals}) != len(self.goals):
            raise ValueError('goal IDs must be unique')
        goals = {goal.id: goal for goal in self.goals}
        visited, active = set(), set()
        def visit(identifier):
            if identifier not in goals:
                raise ValueError('unknown goal dependency')
            if identifier in active:
                raise ValueError('cyclic goal dependency')
            if identifier in visited:
                return
            active.add(identifier)
            for dependency in goals[identifier].depends_on:
                visit(dependency)
            active.remove(identifier)
            visited.add(identifier)
        for identifier in goals:
            visit(identifier)
        return self


def ready_goals(
    goals: list[dict[str, Any]], done: list[str] | set[str], failed: dict | list | set,
) -> list[dict[str, Any]]:
    """Return unfinished goals whose dependencies have completed successfully."""
    completed = set(done)
    failed_ids = set(failed)
    return [
        goal for goal in goals
        if goal.get('id') not in completed
        and goal.get('id') not in failed_ids
        and set(goal.get('depends_on', [])) <= completed
    ]


class GoalRevision(StrictModel):
    """Replacement of an unfinished subgraph; engine validates the merged DAG."""

    goals: list[Goal] = Field(min_length=1, max_length=12)
    target_behavior: Literal['preserve', 'reselect'] = 'reselect'

    @model_validator(mode='after')
    def unique_goals(self):
        if len({goal.id for goal in self.goals}) != len(self.goals):
            raise ValueError('goal IDs must be unique')
        return self


class ActionBase(StrictModel):
    goal_id: StrictStr = Field(min_length=1)


class ListNotices(ActionBase):
    kind: Literal['list_notices']
    period: DateSpec | None = None


class SearchNotices(ActionBase):
    kind: Literal['search_notices']
    query: Text | None = None
    period: DateSpec | None = None


class ReadNotice(ActionBase):
    kind: Literal['read_notice']
    notice: Reference | None = None


class CourseContext(ActionBase):
    kind: Literal['course_context']
    course_name: Text | None = None


class ListPlanner(ActionBase):
    kind: Literal['list_planner']
    period: DateSpec | None = None
    query: Text | None = None


class DeadlineSummary(ActionBase):
    kind: Literal['summarize_deadlines']
    period: DateSpec | None = None


class AnalyzeSchedule(ActionBase):
    kind: Literal['analyze_schedule']
    planner: Reference | None = None
    period: DateSpec | None = None
    duration: StrictInt = Field(default=30, ge=30, le=1440, multiple_of=30)


class SyncStatus(ActionBase):
    kind: Literal['sync_status']


class ResolveTodo(ActionBase):
    kind: Literal['resolve_todo']
    query: Text | None = None


class CreateTodo(ActionBase):
    kind: Literal['create_todo']
    title: Text | None = None
    due_date: DateValue | None = None
    subject: Text | None = None


class UpdateTodo(ActionBase):
    kind: Literal['update_todo']
    target: TargetReference | None = None
    title: Text | None = None
    due_date: DateValue | None = None
    subject: Text | None = None
    completed: StrictBool | None = None


class DeleteTodo(ActionBase):
    kind: Literal['delete_todo']
    target: TargetReference | None = None


class PlaceSchedule(ActionBase):
    kind: Literal['place_schedule', 'move_schedule']
    target: TargetReference | None = None
    start: DateValue | None = None
    date: DateValue | None = None
    duration: StrictInt | None = Field(default=None, ge=30, le=1440, multiple_of=30)


class ResizeSchedule(ActionBase):
    kind: Literal['resize_schedule']
    target: TargetReference | None = None
    duration: StrictInt | None = Field(default=None, ge=30, le=1440, multiple_of=30)


class RemoveSchedule(ActionBase):
    kind: Literal['remove_schedule']
    target: TargetReference | None = None


class Select(ActionBase):
    kind: Literal['select']
    candidates: list[Reference] = Field(min_length=1)
    rule: Literal['user', 'earliest', 'latest', 'urgent'] = 'user'


class FactReference(StrictModel):
    """A whole registered fact; extraction never addresses a nested field."""
    ref: StrictStr = Field(min_length=1)


class ExtractFact(ActionBase):
    kind: Literal['extract_fact']
    source: FactReference
    value: StrictStr
    quote: StrictStr = Field(min_length=1)


class NoChange(ActionBase):
    kind: Literal['no_change']
    evidence: Reference


class NoticeTodoMatch(StrictModel):
    notice: Reference
    todo: Reference


class MissingTodos(StrictModel):
    kind: Literal['missing_todos']
    notices: Reference
    todos: Reference
    matches: list[NoticeTodoMatch]
    unmatched: list[Reference]


class DateOrder(StrictModel):
    kind: Literal['date_order']
    left: Reference
    right: Reference


Comparison = Annotated[Union[MissingTodos, DateOrder], Field(discriminator='kind')]


class Answer(ActionBase):
    kind: Literal['answer']
    evidence: list[Reference] = Field(min_length=1)
    comparison: Comparison | None = None


Action = Annotated[Union[ListNotices, SearchNotices, ReadNotice, CourseContext, ListPlanner,
    DeadlineSummary, AnalyzeSchedule, SyncStatus, ResolveTodo, CreateTodo, UpdateTodo,
    DeleteTodo, PlaceSchedule, ResizeSchedule, RemoveSchedule, Select, ExtractFact, NoChange, Answer], Field(discriminator='kind')]
ACTION_ADAPTER = TypeAdapter(Action)


class ActionDecision(StrictModel):
    action: Action


def parse_action(value) -> Action:
    return ACTION_ADAPTER.validate_python(value)
