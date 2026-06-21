from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from script_runner import LocalPythonScriptRunner
from workflow_generator import WorkflowStreamGenerator
from workflow_schema import (
    GenerateWorkflowRequest,
    HttpNodeTestRequest,
    PublishWorkflowRequest,
    SaveWorkflowRequest,
    ScriptRunRequest,
    WorkflowRunRequest,
)
from workflow_store import WorkflowStore
from workflow_executor import WorkflowExecutor
from http_node_runner import run_http_node


router = APIRouter(prefix="/api/workflows", tags=["workflows"])
store = WorkflowStore()
generator = WorkflowStreamGenerator(store)
script_runner = LocalPythonScriptRunner()
executor = WorkflowExecutor(store, script_runner)


@router.get("")
async def list_workflows() -> dict[str, object]:
    return {
        "data": [record.model_dump(mode="json") for record in store.list()],
    }


@router.get("/{workflow_id}")
async def get_workflow(workflow_id: str) -> dict[str, object]:
    try:
        record = store.get(workflow_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="流程不存在") from exc
    return record.model_dump(mode="json")


@router.delete("/{workflow_id}")
async def delete_workflow(workflow_id: str) -> dict[str, object]:
    try:
        store.delete(workflow_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="流程不存在") from exc
    return {"ok": True, "workflowId": workflow_id}


@router.post("")
async def save_workflow(request: SaveWorkflowRequest) -> dict[str, object]:
    record = store.save_draft(request.workflow)
    workflow = record.versions[record.draftVersionId] if record.draftVersionId else request.workflow
    return {
        "workflowId": record.workflowId,
        "draftVersionId": record.draftVersionId,
        "publishedVersionId": record.publishedVersionId,
        "workflow": workflow.model_dump(mode="json"),
    }


@router.post("/{workflow_id}/publish")
async def publish_workflow(
    workflow_id: str,
    request: PublishWorkflowRequest,
) -> dict[str, object]:
    try:
        record = store.publish(workflow_id, request.versionId)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="流程或版本不存在") from exc
    return {
        "workflowId": record.workflowId,
        "publishedVersionId": record.publishedVersionId,
        "workflow": record.versions[record.publishedVersionId].model_dump(mode="json")
        if record.publishedVersionId
        else None,
    }


@router.post("/{workflow_id}/rollback/{version_id}")
async def rollback_workflow(workflow_id: str, version_id: str) -> dict[str, object]:
    try:
        workflow = store.rollback(workflow_id, version_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="流程或版本不存在") from exc
    return {"workflow": workflow.model_dump(mode="json")}


@router.get("/{workflow_id}/diff")
async def diff_workflow_versions(
    workflow_id: str,
    left: str,
    right: str,
) -> dict[str, object]:
    try:
        return store.diff_versions(workflow_id, left, right)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="流程或版本不存在") from exc


@router.post("/{workflow_id}/execute")
async def run_saved_workflow(
    workflow_id: str,
    request: WorkflowRunRequest,
) -> dict[str, object]:
    try:
        if request.workflow is not None:
            workflow = request.workflow
            version_id = request.versionId
        else:
            record = store.get(workflow_id)
            version_id = request.versionId or record.publishedVersionId or record.draftVersionId
            if version_id is None:
                raise KeyError("流程没有可运行版本")
            workflow = record.versions[version_id]
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="流程或版本不存在") from exc
    return await executor.run(workflow, request.input, version_id)


@router.post("/generate/stream")
async def generate_workflow_stream(
    request: GenerateWorkflowRequest,
) -> StreamingResponse:
    return StreamingResponse(
        generator.generate(request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/script/run")
async def run_script(request: ScriptRunRequest) -> dict[str, object]:
    result = await script_runner.run(request.script, request.inputs, request.timeout)
    return result.model_dump(mode="json")


@router.post("/http/test")
async def test_http_node(request: HttpNodeTestRequest) -> dict[str, object]:
    return await run_http_node(request.config, request.payload, request.context)
