from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .jd_image import ScreenshotJD
from .llm import LLMClient
from .models import Job, JobWorkflow, UserProfile, utc_now
from .schemas_resources import UserRequirements
from .scoring import heuristic_requirements
from .services import ConstraintRejectedError, _job_input, _profile_input, score_job_snapshot


class WorkflowStart(BaseModel):
    job_id: str | None = None
    screenshot: ScreenshotJD | None = None

    @model_validator(mode="after")
    def one_source(self):
        if bool(self.job_id) == bool(self.screenshot):
            raise ValueError("请选择岗位库或截图 JD")
        return self


class WorkflowRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    jd_revision_id: str
    source_job_id: str | None
    jd: dict
    baseline: dict | None


def start_workflow(session: Session, user_id: str, data: WorkflowStart) -> JobWorkflow:
    if data.job_id:
        job = session.get(Job, data.job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="找不到岗位")
        jd = {name: getattr(job, name) for name in (
            "title", "company", "location", "description", "requirements",
            "employment_type", "salary_min", "salary_max", "salary_period",
            "source_name", "source_url", "verification_status",
        )}
    else:
        jd = data.screenshot.model_dump()
        jd["source_name"] = "screenshot"
    run = JobWorkflow(id=str(uuid4()), user_id=user_id, jd_revision_id=str(uuid4()),
                      source_job_id=data.job_id, jd=jd, baseline=None)
    session.add(run)
    session.commit()
    return run


def baseline_workflow(session: Session, run: JobWorkflow, client: LLMClient | None) -> JobWorkflow:
    if run.baseline is not None:
        return run
    profile = session.scalar(select(UserProfile).where(UserProfile.user_id == run.user_id))
    if profile is None:
        raise HTTPException(status_code=422, detail="请先确认求职画像")
    candidate = _profile_input(profile)
    preferences = UserRequirements.model_validate(profile.requirements)
    profile_id, resume_id = profile.id, profile.source_resume_id
    jd = {**run.jd}
    for name in ("title", "company", "description", "requirements"):
        jd[name] = jd.get(name) or "未提供"
    job = Job(**jd)
    try:
        result, outcome, requirement_set = score_job_snapshot(session, job, candidate, preferences, client)
    except ConstraintRejectedError as exc:
        raise HTTPException(status_code=422, detail="；".join(exc.outcome.rejections)) from exc
    baseline = {
        "id": str(uuid4()),
        "created_at": utc_now().isoformat(),
        "profile_id": profile_id,
        "source_resume_id": resume_id,
        "candidate": candidate.model_dump(mode="json"),
        "preferences": preferences.model_dump(mode="json"),
        "requirements": (requirement_set or heuristic_requirements(
            _job_input(job, preferences.employment_type)
        )).model_dump(mode="json"),
        "scoring_version": "v1",
        "result": result.model_dump(mode="json"),
        "constraint_unknowns": outcome.unknowns,
    }
    session.execute(update(JobWorkflow).where(JobWorkflow.id == run.id, JobWorkflow.baseline.is_(None)).values(baseline=baseline))
    session.commit()
    session.refresh(run)
    return run
