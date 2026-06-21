from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from workflow_db import (
    GenerationHistoryRow,
    NodeRunLogRow,
    SessionLocal,
    WorkflowRow,
    WorkflowRunRow,
    WorkflowVersionRow,
    init_db,
)
from workflow_schema import (
    GenerationHistoryEntry,
    VersionState,
    WorkflowDsl,
    WorkflowRecord,
    WorkflowStatus,
    WorkflowVersion,
    new_id,
    utc_now_iso,
)


class WorkflowStore:
    def __init__(self) -> None:
        init_db()
        self._import_legacy_json_if_needed()

    def save_draft(self, workflow: WorkflowDsl) -> WorkflowRecord:
        with SessionLocal() as session:
            workflow.workflowId = workflow.workflowId or workflow.id or new_id("wf")
            workflow.id = workflow.workflowId
            now = utc_now_iso()

            record = session.get(WorkflowRow, workflow.workflowId)
            if record is None:
                record = WorkflowRow(
                    workflow_id=workflow.workflowId,
                    name=workflow.name,
                    created_at=now,
                    updated_at=now,
                )
                session.add(record)

            next_number = (
                max((version.number for version in record.versions), default=0) + 1
            )
            version = WorkflowVersion(
                id=new_id("ver"),
                number=next_number,
                state=VersionState.draft,
                createdAt=now,
                updatedAt=now,
            )
            workflow.status = WorkflowStatus.draft
            workflow.versionInfo = version
            workflow.draftVersionId = version.id
            workflow.publishedVersionId = record.published_version_id

            row = WorkflowVersionRow(
                version_id=version.id,
                workflow_id=record.workflow_id,
                number=version.number,
                state=version.state.value,
                workflow_json=json.dumps(workflow.model_dump(mode="json"), ensure_ascii=False),
                created_at=version.createdAt,
                updated_at=version.updatedAt,
                published_at=None,
            )
            session.add(row)

            record.name = workflow.name
            record.draft_version_id = version.id
            record.updated_at = now
            self._replace_generation_history(session, workflow)
            session.commit()
            return self._record_from_row(record)

    def publish(self, workflow_id: str, version_id: str | None = None) -> WorkflowRecord:
        with SessionLocal() as session:
            record = session.get(WorkflowRow, workflow_id)
            if record is None:
                raise KeyError("流程不存在")
            target_version_id = version_id or record.draft_version_id
            if target_version_id is None:
                raise KeyError("流程没有可发布的草稿版本")
            version_row = session.get(WorkflowVersionRow, target_version_id)
            if version_row is None or version_row.workflow_id != workflow_id:
                raise KeyError("流程或版本不存在")

            now = utc_now_iso()
            workflow = WorkflowDsl.model_validate(json.loads(version_row.workflow_json))
            workflow.status = WorkflowStatus.published
            workflow.publishedVersionId = target_version_id
            workflow.draftVersionId = record.draft_version_id
            workflow.versionInfo.state = VersionState.published
            workflow.versionInfo.publishedAt = now
            workflow.versionInfo.updatedAt = now

            version_row.state = VersionState.published.value
            version_row.published_at = now
            version_row.updated_at = now
            version_row.workflow_json = json.dumps(workflow.model_dump(mode="json"), ensure_ascii=False)
            record.published_version_id = target_version_id
            record.updated_at = now
            session.commit()
            return self._record_from_row(record)

    def rollback(self, workflow_id: str, version_id: str) -> WorkflowDsl:
        record = self.get(workflow_id)
        source = record.versions.get(version_id)
        if source is None:
            raise KeyError("版本不存在")
        workflow = WorkflowDsl.model_validate(source.model_dump())
        workflow.status = WorkflowStatus.draft
        workflow.publishedVersionId = record.publishedVersionId
        updated_record = self.save_draft(workflow)
        if updated_record.draftVersionId is None:
            raise KeyError("回滚后没有生成草稿版本")
        return updated_record.versions[updated_record.draftVersionId]

    def diff_versions(self, workflow_id: str, left_id: str, right_id: str) -> dict[str, Any]:
        record = self.get(workflow_id)
        left = record.versions.get(left_id)
        right = record.versions.get(right_id)
        if left is None or right is None:
            raise KeyError("版本不存在")
        left_nodes = {node.id: node.model_dump(mode="json") for node in left.nodes}
        right_nodes = {node.id: node.model_dump(mode="json") for node in right.nodes}
        left_edges = {edge.id: edge.model_dump(mode="json") for edge in left.edges}
        right_edges = {edge.id: edge.model_dump(mode="json") for edge in right.edges}
        return {
            "nodes": _diff_maps(left_nodes, right_nodes),
            "edges": _diff_maps(left_edges, right_edges),
        }

    def get(self, workflow_id: str) -> WorkflowRecord:
        with SessionLocal() as session:
            record = session.get(WorkflowRow, workflow_id)
            if record is None:
                raise KeyError("流程不存在")
            return self._record_from_row(record)

    def delete(self, workflow_id: str) -> None:
        with SessionLocal() as session:
            record = session.get(WorkflowRow, workflow_id)
            if record is None:
                raise KeyError("流程不存在")
            session.delete(record)
            session.commit()

    def list(self) -> list[WorkflowRecord]:
        with SessionLocal() as session:
            rows = session.query(WorkflowRow).order_by(WorkflowRow.updated_at.desc()).all()
            return [self._record_from_row(row) for row in rows]

    def save_run(self, run: dict[str, Any]) -> dict[str, Any]:
        with SessionLocal() as session:
            workflow_id = run["workflowId"]
            record = session.get(WorkflowRow, workflow_id)
            if record is None:
                now = utc_now_iso()
                session.add(
                    WorkflowRow(
                        workflow_id=workflow_id,
                        name=run.get("workflowName") or workflow_id,
                        created_at=now,
                        updated_at=now,
                    )
                )
            row = WorkflowRunRow(
                run_id=run["runId"],
                workflow_id=workflow_id,
                version_id=run.get("versionId"),
                status=run["status"],
                input_json=json.dumps(run.get("input", {}), ensure_ascii=False),
                output_json=json.dumps(run.get("output", {}), ensure_ascii=False),
                error=run.get("error"),
                started_at=run["startedAt"],
                finished_at=run.get("finishedAt"),
            )
            session.add(row)
            for log in run.get("nodeLogs", []):
                session.add(
                    NodeRunLogRow(
                        run_id=run["runId"],
                        node_id=log["nodeId"],
                        node_label=log["nodeLabel"],
                        node_kind=log["nodeKind"],
                        status=log["status"],
                        input_json=json.dumps(log.get("input", {}), ensure_ascii=False),
                        output_json=json.dumps(log.get("output", {}), ensure_ascii=False),
                        error=log.get("error"),
                        started_at=log["startedAt"],
                        finished_at=log.get("finishedAt"),
                    )
                )
            session.commit()
            return self.get_run(run["runId"])

    def get_run(self, run_id: str) -> dict[str, Any]:
        with SessionLocal() as session:
            row = session.get(WorkflowRunRow, run_id)
            if row is None:
                raise KeyError("运行记录不存在")
            return {
                "runId": row.run_id,
                "workflowId": row.workflow_id,
                "versionId": row.version_id,
                "status": row.status,
                "input": json.loads(row.input_json),
                "output": json.loads(row.output_json),
                "error": row.error,
                "startedAt": row.started_at,
                "finishedAt": row.finished_at,
                "nodeLogs": [
                    {
                        "nodeId": log.node_id,
                        "nodeLabel": log.node_label,
                        "nodeKind": log.node_kind,
                        "status": log.status,
                        "input": json.loads(log.input_json),
                        "output": json.loads(log.output_json),
                        "error": log.error,
                        "startedAt": log.started_at,
                        "finishedAt": log.finished_at,
                    }
                    for log in row.node_logs
                ],
            }

    def _record_from_row(self, row: WorkflowRow) -> WorkflowRecord:
        versions = {
            version.version_id: WorkflowDsl.model_validate(json.loads(version.workflow_json))
            for version in row.versions
        }
        return WorkflowRecord(
            workflowId=row.workflow_id,
            name=row.name,
            draftVersionId=row.draft_version_id,
            publishedVersionId=row.published_version_id,
            versions=versions,
            createdAt=row.created_at,
            updatedAt=row.updated_at,
        )

    def _replace_generation_history(self, session: Any, workflow: WorkflowDsl) -> None:
        workflow_id = workflow.workflowId or workflow.id
        session.query(GenerationHistoryRow).filter_by(workflow_id=workflow_id).delete()
        for item in workflow.generationHistory:
            session.add(
                GenerationHistoryRow(
                    workflow_id=workflow_id,
                    role=item.role,
                    content=item.content,
                    changed_nodes_json=json.dumps(item.changedNodes, ensure_ascii=False),
                    changed_edges_json=json.dumps(item.changedEdges, ensure_ascii=False),
                    created_at=item.createdAt,
                )
            )

    def _import_legacy_json_if_needed(self) -> None:
        legacy_path = Path(".workflow_data/workflows.json")
        if not legacy_path.exists():
            return
        with SessionLocal() as session:
            has_rows = session.query(WorkflowRow).first() is not None
            if has_rows:
                return
            raw = json.loads(legacy_path.read_text(encoding="utf-8"))
            used_version_ids: set[str] = set()
            for record_payload in raw.values():
                record = WorkflowRecord.model_validate(record_payload)
                versions_to_import: list[WorkflowDsl] = []
                for workflow in record.versions.values():
                    version = workflow.versionInfo
                    old_version_id = version.id
                    if version.id in used_version_ids:
                        version.id = f"{version.id}_{record.workflowId[-8:]}"
                        workflow.versionInfo.id = version.id
                        if workflow.draftVersionId == old_version_id:
                            workflow.draftVersionId = version.id
                        if workflow.publishedVersionId == old_version_id:
                            workflow.publishedVersionId = version.id
                        if record.draftVersionId == old_version_id:
                            record.draftVersionId = version.id
                        if record.publishedVersionId == old_version_id:
                            record.publishedVersionId = version.id
                    used_version_ids.add(version.id)
                    versions_to_import.append(workflow)
                row = WorkflowRow(
                    workflow_id=record.workflowId,
                    name=record.name,
                    draft_version_id=record.draftVersionId,
                    published_version_id=record.publishedVersionId,
                    created_at=record.createdAt,
                    updated_at=record.updatedAt,
                )
                session.add(row)
                for workflow in versions_to_import:
                    version = workflow.versionInfo
                    session.add(
                        WorkflowVersionRow(
                            version_id=version.id,
                            workflow_id=record.workflowId,
                            number=version.number,
                            state=version.state.value if hasattr(version.state, "value") else str(version.state),
                            workflow_json=json.dumps(workflow.model_dump(mode="json"), ensure_ascii=False),
                            created_at=version.createdAt,
                            updated_at=version.updatedAt,
                            published_at=version.publishedAt,
                        )
                    )
                first_workflow = next(iter(record.versions.values()), None)
                for item in (first_workflow.generationHistory if first_workflow else []):
                    session.add(
                        GenerationHistoryRow(
                            workflow_id=record.workflowId,
                            role=item.role,
                            content=item.content,
                            changed_nodes_json=json.dumps(item.changedNodes, ensure_ascii=False),
                            changed_edges_json=json.dumps(item.changedEdges, ensure_ascii=False),
                            created_at=item.createdAt,
                        )
                    )
            session.commit()


def _diff_maps(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    left_keys = set(left)
    right_keys = set(right)
    shared = left_keys & right_keys
    return {
        "added": [right[key] for key in sorted(right_keys - left_keys)],
        "removed": [left[key] for key in sorted(left_keys - right_keys)],
        "changed": [
            {"id": key, "before": left[key], "after": right[key]}
            for key in sorted(shared)
            if left[key] != right[key]
        ],
        "unchanged": [key for key in sorted(shared) if left[key] == right[key]],
    }
