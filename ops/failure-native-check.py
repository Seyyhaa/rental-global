"""Prove request correlation and 5xx metrics with an isolated Fleet instance."""

import json
import subprocess
import sys
import tempfile
import time

import httpx

from native import ROOT, environment


def run():
    env = {**environment("fleet", True), "IDENTITY_URL": "http://127.0.0.1:1"}
    with tempfile.TemporaryFile() as output:
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--port", "18122", "--no-access-log"],
            cwd=ROOT.parent / "rental-fleet", env=env, stdout=output, stderr=output,
        )
        base = "http://127.0.0.1:18122"
        try:
            for _ in range(30):
                try:
                    if httpx.get(base + "/health/ready", timeout=1).is_success:
                        break
                except httpx.RequestError:
                    time.sleep(0.25)
            else:
                raise AssertionError("Fleet test instance was not ready")
            response = httpx.get(base + "/v1/listings/demo-scooter", timeout=10)
            request_id = response.headers["x-request-id"]
            assert response.status_code == 503
            metrics = httpx.get(base + "/metrics").text
            sample = next(line for line in metrics.splitlines()
                          if line.startswith("motokh_requests_total{") and 'status="503"' in line)
            output.seek(0)
            records = [json.loads(line) for line in output.read().decode().splitlines() if line.startswith("{")]
            log = next(record for record in records if record["request_id"] == request_id)
            assert log["severity"] == "error" and log["outcome"] == 503
            trace = {"request_id": request_id, "status": response.status_code, "log": log, "metric": sample}
            print(json.dumps(trace, indent=2))
        finally:
            process.terminate()
            process.wait(timeout=10)


if __name__ == "__main__":
    run()
