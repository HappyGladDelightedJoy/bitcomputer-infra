#!/usr/bin/env python3
"""Run offline unit tests and Terraform validation without cloud credentials."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terraform", default="terraform")
    parser.add_argument("--init", action="store_true", help="Provider 다운로드를 허용하는 로컬 init; GCP API는 호출하지 않음")
    parser.add_argument("--helm", help="지정하면 GCP/ESO 실제 차트 렌더 검사도 실행합니다")
    parser.add_argument("--eso-chart", help="미리 받은 ESO 2.10.0 차트 디렉터리 또는 tgz")
    parser.add_argument("--gcp-chart", help="GitOps 저장소의 charts/emr-gcp-dr 경로")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    terraform = shutil.which(args.terraform)
    if not terraform:
        parser.error("terraform 실행 파일이 필요합니다")
    environment = os.environ.copy()
    environment.update(TF_IN_AUTOMATION="true", TF_INPUT="0", PYTHONUTF8="1")
    # 자격 증명/전역 CLI 인자를 mock 검증 경로에 전달하지 않습니다.
    for key in list(environment):
        if key.startswith(("TF_CLI_ARGS", "TF_VAR_", "GOOGLE_")) or key == "CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE":
            environment.pop(key)
    commands = [
        [sys.executable, "-m", "unittest", "discover", "-s", str(root / "tests"), "-v"],
        [sys.executable, "-m", "unittest", "discover", "-s", str(root / "environments" / "dr" / "tests"), "-p", "test_*.py", "-v"],
        [terraform, f"-chdir={root}", "fmt", "-check", "-recursive"],
    ]
    for command in commands:
        print("RUN:", " ".join(command), flush=True)
        subprocess.run(command, cwd=root.parent, env=environment, check=True)
    if args.helm:
        if not args.eso_chart or not args.gcp_chart or not shutil.which(args.helm):
            parser.error("차트 검사에는 --helm, --eso-chart, --gcp-chart 경로가 필요합니다")
        environment.update(HELM_BINARY=shutil.which(args.helm), ESO_CHART_PATH=str(Path(args.eso_chart).resolve()),
                           GCP_CHART_PATH=str(Path(args.gcp_chart).resolve()))
        subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', str(root / 'chart-tests'), '-v'],
                       cwd=root.parent, env=environment, check=True)
    for directory in (root / "00-bootstrap", root / "environments" / "dr"):
        with tempfile.TemporaryDirectory(prefix="gcp-terraform-data-") as terraform_data:
            terraform_environment = environment.copy()
            terraform_environment["TF_DATA_DIR"] = terraform_data
            commands = []
            if args.init:
                commands.append([terraform, f"-chdir={directory}", "init", "-reconfigure", "-backend=false", "-input=false", "-lockfile=readonly"])
            commands.append([terraform, f"-chdir={directory}", "validate", "-no-color"])
            for command in commands:
                print("RUN:", " ".join(command), flush=True)
                subprocess.run(command, cwd=root.parent, env=terraform_environment, check=True)
            with tempfile.TemporaryDirectory(prefix="gcp-mock-plans-") as temporary:
                plan_path = Path(temporary) / "plans.jsonl"
                command = [terraform, f"-chdir={directory}", "test", "-json", "-verbose"]
                print("RUN:", " ".join(command), flush=True)
                with plan_path.open("w", encoding="utf-8") as stream:
                    completed = subprocess.run(command, cwd=root.parent, env=terraform_environment, stdout=stream, check=False)
                if completed.returncode:
                    for line in plan_path.read_text(encoding="utf-8").splitlines():
                        event = json.loads(line)
                        if event.get("type") in ("diagnostic", "test_run", "test_summary"):
                            print(event.get("@message", ""), file=sys.stderr)
                    raise subprocess.CalledProcessError(completed.returncode, command)
                subprocess.run([sys.executable, str(root / "environments" / "dr" / "tests" / "check_plan_policy.py"), "--json", str(plan_path)], cwd=root.parent, env=terraform_environment, check=True)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
