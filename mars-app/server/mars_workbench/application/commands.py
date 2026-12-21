"""Only this side of the application receives an execution port."""

from dataclasses import dataclass

from ..domain.identity import RunRef
from ..domain.models import ApiEnvelope, ApproveProposals, Conflict, Projection, StartRun
from ..ports import ExecutionPort, ResearchQueries
from .queries import approval_revision, envelope


@dataclass(frozen=True, slots=True)
class Commands:
    execution: ExecutionPort
    research: ResearchQueries

    def start_run(self, command: StartRun) -> ApiEnvelope[RunRef]:
        self.execution.start_run(command)
        return envelope(Projection(command.ref))

    def delete_run(self, ref: RunRef) -> ApiEnvelope[dict]:
        self.execution.delete_run(ref)
        return envelope(Projection({"project_id": ref.project_id, "run_id": ref.run_id, "deleted": True}))

    def approve_proposals(self, command: ApproveProposals) -> ApiEnvelope[RunRef]:
        pending = self.research.summary(command.ref).data.approval
        if not pending or not command.approval_id or pending.get("id") != command.approval_id:
            raise Conflict("确认节点已改变或不存在")
        if command.revision != approval_revision(command.ref, pending):
            raise Conflict("确认内容已更新，请重新读取运行详情")
        self.execution.approve_proposals(command, pending)
        return envelope(Projection(command.ref))

    def interrupt_run(self, ref: RunRef) -> ApiEnvelope[RunRef]:
        self.execution.interrupt_run(ref)
        return envelope(Projection(ref))

    def resume_run(self, ref: RunRef) -> ApiEnvelope[RunRef]:
        summary = self.research.summary(ref).data
        if summary.approval or summary.state == "awaiting_approval":
            raise Conflict("运行正在等待确认")
        self.execution.resume_run(ref)
        return envelope(Projection(ref))
