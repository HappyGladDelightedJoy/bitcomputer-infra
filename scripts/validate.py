#!/usr/bin/env python3
"""Schema validation and provider-mocked plans; no AWS account or backend access.

Prerequisites: Python 3.9+, Terraform 1.16.x, network access to provider registries
(or a configured, verified provider mirror). Run from any directory. TF_BINARY
can point to a Terraform executable; otherwise Terraform is resolved from PATH.
"""
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    env = os.environ.copy()
    for key in list(env):
        if key.startswith(("AWS_", "TF_VAR_", "TF_CLI_ARGS")):
            env.pop(key)
    env.update(
        TF_IN_AUTOMATION="1",
        TF_INPUT="0",
        AWS_EC2_METADATA_DISABLED="true",
        AWS_CONFIG_FILE=os.devnull,
        AWS_SHARED_CREDENTIALS_FILE=os.devnull,
        CHECKPOINT_DISABLE="1",
    )
    binary = env.get("TF_BINARY", "terraform")

    def run(*args):
        print("terraform " + " ".join(args), flush=True)
        subprocess.run([binary, *args], cwd=ROOT, env=env, check=True)

    run("fmt", "-check", "-recursive", "-no-color")
    for target in ("00-bootstrap", "environments/dev", "environments/prod"):
        run(f"-chdir={target}", "init", "-backend=false", "-input=false", "-lockfile=readonly", "-no-color")
        # Aliased child-module test providers are resolved by `test`, not standalone validation.
        test_options = ["-no-tests"] if target == "environments/prod" else []
        run(f"-chdir={target}", "validate", "-no-color", *test_options)
    for target in ("environments/dev", "environments/prod"):
        run(f"-chdir={target}", "test", "-no-color")
    print("PASS: 3 roots validated; provider-mocked plan tests passed. No AWS deployment performed.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
