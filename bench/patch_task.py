"""Make the downloaded LogiBench task load in current Harbor without changing what it measures.

Harbor 0.28 rejects a task.toml whose MCP `Authorization` header holds a literal token:
"MCP HTTP header 'Authorization' must reference credentials as ${VAR}". The published task
hardcodes its mailbox token there (the same token is hardcoded for the mailbox server in
environment/docker-compose.yaml). This script swaps the literal for ${LOGIBENCH_MCP_TOKEN}
and writes the token into an env file, so the agent sees exactly the same server and token.

Usage: python3 bench/patch_task.py TASK_DIR ENV_FILE
"""

import re
import sys
from pathlib import Path

task_dir, env_file = Path(sys.argv[1]), Path(sys.argv[2])
toml_path = task_dir / "task.toml"
text = toml_path.read_text()

pattern = re.compile(r'(Authorization\s*=\s*"Bearer\s+)([^"$][^"]*)(")')
match = pattern.search(text)
if match:
    token = match.group(2)
    text = pattern.sub(r"\g<1>${LOGIBENCH_MCP_TOKEN}\g<3>", text, count=1)
    toml_path.write_text(text)
    print(f"patched {toml_path}: Authorization header now reads ${{LOGIBENCH_MCP_TOKEN}}")
else:
    token_match = re.search(r'FORWARDER_MCP_TOKEN:\s*"([^"]+)"', (task_dir / "environment/docker-compose.yaml").read_text())
    if not token_match:
        sys.exit("no literal token found in task.toml or docker-compose.yaml")
    token = token_match.group(1)
    print(f"{toml_path} already uses an env reference; token taken from docker-compose.yaml")

compose_token = re.search(r'FORWARDER_MCP_TOKEN:\s*"([^"]+)"', (task_dir / "environment/docker-compose.yaml").read_text())
if not compose_token or compose_token.group(1) != token:
    sys.exit("task.toml and docker-compose.yaml tokens disagree; refusing to guess")

lines = env_file.read_text().splitlines() if env_file.exists() else []
lines = [line for line in lines if not line.startswith("LOGIBENCH_MCP_TOKEN=")]
lines.append(f"LOGIBENCH_MCP_TOKEN={token}")
env_file.write_text("\n".join(lines) + "\n")
env_file.chmod(0o600)
print(f"wrote LOGIBENCH_MCP_TOKEN to {env_file}")
