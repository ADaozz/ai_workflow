from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from workflow_schema import ScriptRunResult


class ScriptRunner(ABC):
    @abstractmethod
    async def run(self, script: str, inputs: dict[str, Any], timeout: int) -> ScriptRunResult:
        raise NotImplementedError


class LocalPythonScriptRunner(ScriptRunner):
    async def run(self, script: str, inputs: dict[str, Any], timeout: int) -> ScriptRunResult:
        with tempfile.TemporaryDirectory(prefix="workflow-script-") as tmp_dir:
            script_path = Path(tmp_dir) / "node_script.py"
            input_path = Path(tmp_dir) / "input.json"
            runner_path = Path(tmp_dir) / "runner.py"

            script_path.write_text(script, encoding="utf-8")
            input_path.write_text(
                json.dumps(inputs, ensure_ascii=False),
                encoding="utf-8",
            )
            runner_path.write_text(RUNNER_CODE, encoding="utf-8")

            process = await asyncio.create_subprocess_exec(
                sys.executable,
                str(runner_path),
                str(script_path),
                str(input_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            try:
                stdout_bytes, stderr_bytes = await asyncio.wait_for(
                    process.communicate(),
                    timeout=timeout,
                )
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                return ScriptRunResult(ok=False, error="脚本执行超时")

            stdout = stdout_bytes.decode("utf-8", errors="replace")
            stderr = stderr_bytes.decode("utf-8", errors="replace")
            if process.returncode != 0:
                return ScriptRunResult(ok=False, stdout=stdout, stderr=stderr, error=stderr)

            try:
                payload = json.loads(stdout.strip().splitlines()[-1])
            except (IndexError, json.JSONDecodeError) as exc:
                return ScriptRunResult(
                    ok=False,
                    stdout=stdout,
                    stderr=stderr,
                    error=f"脚本没有返回合法 JSON: {exc}",
                )

            return ScriptRunResult(
                ok=True,
                result=payload.get("result"),
                stdout=payload.get("stdout", stdout),
                stderr=stderr,
            )


RUNNER_CODE = r'''
from __future__ import annotations

import importlib.util
import json
import sys

script_path = sys.argv[1]
input_path = sys.argv[2]

with open(input_path, "r", encoding="utf-8") as input_file:
    inputs = json.load(input_file)

spec = importlib.util.spec_from_file_location("node_script", script_path)
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(module)

if not hasattr(module, "main"):
    raise RuntimeError("脚本必须定义 main(payload, context)")

result = module.main(inputs.get("payload"), inputs.get("context", {}))
print(json.dumps({"result": result, "stdout": "ok"}, ensure_ascii=False))
'''
