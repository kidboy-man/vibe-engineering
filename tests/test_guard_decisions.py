import importlib.util
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
GUARD_PATH = ROOT / "agents" / "kits" / "guardrails" / "templates" / "guardrails" / "hooks" / "vibe-guardrails" / "guard.py"

spec = importlib.util.spec_from_file_location("guard", GUARD_PATH)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

CWD = "/work/repo"


def bash(command: str, tool: str = "Bash") -> dict:
    return {"tool_name": tool, "tool_input": {"command": command}, "cwd": CWD}


def file_tool(path: str, tool: str = "Read") -> dict:
    return {"tool_name": tool, "tool_input": {"file_path": path}, "cwd": CWD}


BLOCKED = [
    ("rm -rf root", bash("rm -rf /")),
    ("rm -rf root glob", bash("rm -rf /*")),
    ("rm -rf home tilde", bash("rm -rf ~")),
    ("rm -rf home var", bash("rm -rf $HOME/projects")),
    ("rm -fr outside cwd", bash("rm -fr /etc/nginx")),
    ("rm --recursive parent", bash("rm --recursive --force ../other")),
    ("rm -rf cwd dot", bash("rm -rf .")),
    ("rm chained", bash("make build && rm -rf /var/lib")),
    ("rm cwd itself", bash("rm -rf /work/repo")),
    ("rm cwd itself trailing slash", bash("rm -rf /work/repo/")),
    ("rm outside when cwd is root", {**bash("rm -rf /home/u/projects"), "cwd": "/"}),
    ("rm outside when cwd is home", {**bash("rm -rf /home/u/projects"), "cwd": os.path.expanduser("~")}),
    (
        "notebook edit of secret",
        {"tool_name": "NotebookEdit", "tool_input": {"notebook_path": "/work/repo/.env"}},
    ),
    ("force push", bash("git push --force origin main")),
    ("force push short", bash("git push -f origin main")),
    ("force push after remote", bash("git push origin main --force")),
    ("reset hard", bash("git reset --hard HEAD~3")),
    ("clean fdx", bash("git clean -fdx")),
    ("psql drop", bash('psql -c "DROP TABLE users"')),
    ("mysql truncate", bash("mysql -e 'truncate table orders'")),
    ("cat env", bash("cat .env")),
    ("cat env local", bash("cat .env.local")),
    ("head pem", bash("head -n1 certs/server.pem")),
    ("cat ssh key", bash("cat ~/.ssh/id_rsa")),
    ("cat aws creds", bash("cat ~/.aws/credentials")),
    ("redirect into env", bash("echo SECRET=1 > .env")),
    ("append into env", bash("echo SECRET=1 >> .env.production")),
    ("read tool env", file_tool("/work/repo/.env")),
    ("read tool ssh key", file_tool("/home/u/.ssh/id_ed25519")),
    ("write tool env", file_tool("/work/repo/.env", tool="Write")),
    ("edit tool pem", file_tool("/work/repo/tls/key.pem", tool="Edit")),
    ("aws creds via read tool", file_tool("/home/u/.aws/credentials")),
    ("cursor shell payload", {"command": "git push --force", "cwd": CWD}),
    ("cursor read payload", {"file_path": "/work/repo/.env"}),
    ("shell tool name", bash("rm -rf /", tool="Shell")),
    (
        "codex apply_patch touching env",
        {
            "tool_name": "apply_patch",
            "tool_input": {"command": "*** Begin Patch\n*** Update File: .env\n@@\n-A=1\n+A=2\n*** End Patch"},
        },
    ),
    ("force push refspec", bash("git push origin +main")),
    ("force push full refspec", bash("git push origin +HEAD:refs/heads/main")),
    ("force push combined short flags", bash("git push -uf origin main")),
    ("lease does not cover a plus refspec", bash("git push --force-with-lease origin +main")),
    ("clean fd", bash("git clean -fd")),
    ("clean split flags", bash("git clean -f -d")),
    ("clean long force", bash("git clean --force -d")),
    ("clean fd on dot", bash("git clean -fd .")),
    ("clean exclude is not a pathspec", bash("git clean -fd -e keep.txt")),
    ("nested bash", bash("bash -c 'rm -rf ~'")),
    ("nested login shell", bash('bash -lc "git push --force"')),
    ("nested with options", bash("bash -euo pipefail -c 'cat .env'")),
    ("nested absolute sudo", bash("sudo /bin/sh -c 'rm -rf /etc'")),
    ("nested twice", bash("""sh -c "bash -c 'rm -rf ~'" """)),
    ("eval", bash("eval 'rm -rf ~'")),
    ("find home delete", bash("find ~ -delete")),
    ("find home filtered delete", bash("find ~ -name '*.log' -delete")),
    ("find unfiltered delete", bash("find . -delete")),
    ("find type only delete", bash("find . -type f -delete")),
    ("find implicit cwd", bash("find -type f -delete")),
    ("find exec rm", bash("find /etc -name x -exec rm -rf {} +")),
    ("find option before path", bash("find -L /etc -delete")),
    ("cat kubeconfig", bash("cat ~/.kube/config")),
    ("read tool kubeconfig", file_tool("/home/u/.kube/config")),
    ("cat gcloud adc", bash("cat ~/.config/gcloud/application_default_credentials.json")),
    ("jq gcloud adc", bash("jq . ~/.config/gcloud/application_default_credentials.json")),
    ("gcloud token db", file_tool("/home/u/.config/gcloud/access_tokens.db")),
    ("gcloud legacy credentials", file_tool("/home/u/.config/gcloud/legacy_credentials/me/adc.json")),
    ("azure token cache", file_tool("/home/u/.azure/msal_token_cache.json")),
    ("psql delete without where", bash('psql -c "DELETE FROM users"')),
    ("mysql second delete without where", bash("mysql -e 'delete from a where id=1; delete from b'")),
    ("terraform destroy", bash("terraform destroy -auto-approve")),
    ("terraform chdir destroy", bash("terraform -chdir=infra destroy")),
    ("terraform apply destroy", bash("terraform apply -destroy")),
    ("tofu destroy", bash("tofu destroy")),
    ("kubectl delete namespace", bash("kubectl delete namespace prod")),
    ("kubectl delete ns with context", bash("kubectl --context prod delete ns/payments")),
    ("kubectl delete namespaces flag first", bash("kubectl delete --context prod namespaces a b")),
    ("jq on secret file", bash("jq '.a' .env.json")),
    ("jq filter from file", bash("jq -f filter.jq credentials.json")),
    ("jq slurpfile secret", bash("jq --slurpfile c credentials.json '.a' x.json")),
    ("yq eval on kubeconfig", bash("yq eval '.users' ~/.kube/config")),
    ("find project root unfiltered", bash("find /work/repo -delete")),
    ("find pwd unfiltered", bash("find $PWD -delete")),
    ("find tmp itself unfiltered", bash("find /tmp -delete")),
    ("find delete before filter", bash("find . -delete -name x")),
    ("find exec rm before filter", bash("find . -exec rm {} + -name x")),
    ("find or branch without filter", bash("find . -path ./vendor -prune -o -delete")),
    ("find negation without root", bash("find ! -type d -delete")),
    ("find home as cwd", {**bash(f"find {os.path.expanduser('~')} -name x -delete"), "cwd": os.path.expanduser("~")}),
    ("clean fd dot slash", bash("git clean -fd ./")),
    ("clean fd project root", bash("git clean -fd /work/repo")),
    ("clean fd top pathspec", bash("git clean -fd :/")),
    ("rm dot slash", bash("rm -rf ./")),
    ("rm pwd", bash('rm -rf "$PWD"')),
    ("delete with where only in a string", bash("""psql -c "DELETE FROM a RETURNING 'where'" """)),
    ("delete quoted identifier", bash("""psql -c 'DELETE FROM "users"' """)),
    ("terragrunt run-all destroy", bash("terragrunt run-all destroy")),
    ("terragrunt run all destroy", bash("terragrunt run --all destroy")),
    ("terragrunt run separator", bash("terragrunt run --all -- destroy")),
    ("terragrunt stack destroy", bash("terragrunt stack run destroy")),
    ("terragrunt run-all apply destroy", bash("terragrunt run-all apply -destroy")),
    ("nested with rcfile", bash("bash --rcfile x -c 'rm -rf ~'")),
    ("nested with shopt", bash("bash -O extglob -c 'rm -rf ~'")),
    ("jq secret file after filter", bash("jq . .env")),
    ("jq secret raw file", bash("jq -n --rawfile x .env '$x'")),
    ("jq file only", bash("yq ~/.kube/config")),
    ("jq filter from file (variant 2)", bash("jq -f prog.jq server.key")),
    ("find home as cwd (variant 2)", {**bash("find ~ -name x -delete"), "cwd": os.path.expanduser("~")}),
    ("clean parent", bash("git clean -fd ..")),
    ("terragrunt destroy", bash("terragrunt destroy")),
    ("delete quoted table", bash("""psql -c 'DELETE FROM "Users"'""")),
    ("where only inside a string", bash("""psql -c "DELETE FROM a; SELECT 'where'" """)),
    ("subshell", bash("(rm -rf ~)")),
    ("nested subshell", bash("((rm -rf ~))")),
    ("brace group", bash("{ rm -rf ~; }")),
    ("if then", bash("if true; then rm -rf ~; fi")),
    ("if condition", bash("if rm -rf ~; then echo ok; fi")),
    ("else branch", bash("if false; then :; else git push -f; fi")),
    ("loop body", bash("for d in a b; do rm -rf ~; done")),
    ("while loop", bash("while true; do git push --force; done")),
    ("negated command", bash("! rm -rf ~")),
    ("command after subshell", bash("(ls); rm -rf ~")),
    ("command after glued subshell", bash("(ls)&&rm -rf ~")),
    ("command substitution", bash("echo $(cat .env)")),
    ("assignment substitution", bash("X=$(cat .env)")),
    ("timeout", bash("timeout 5 rm -rf ~")),
    ("timeout with options", bash("timeout -k 5 --signal=KILL 10s git push -f")),
    ("sudo with user", bash("sudo -u root rm -rf /etc")),
    ("sudo end of options", bash("sudo -n -- rm -rf /etc")),
    ("env ignore environment", bash("env -i A=1 bash -c 'rm -rf ~'")),
    ("nice with level", bash("nice -n 10 rm -rf ~")),
    ("xargs with targets", bash("echo x | xargs -n 1 rm -rf ~")),
    ("stacked wrappers", bash("sudo -u me timeout 5 env A=1 git push -f")),
    ("rm pwd glob", bash("rm -rf $PWD/*")),
    ("rm absolute project glob", bash("rm -rf /work/repo/*")),
    ("terraform destroy flag value", bash("terraform apply -destroy=true")),
    ("terragrunt value flag first", bash("terragrunt --working-dir x destroy")),
    ("terragrunt value flag run-all", bash("terragrunt --working-dir x run-all destroy")),
    ("find negated name", bash("find . ! -name keep -delete")),
    ("find not name", bash("find . -not -name .git -delete")),
    ("find negated group", bash("find . ! \\( -name a -o -name b \\) -delete")),
    ("find half filtered group", bash("find . \\( -name a -o -type f \\) -delete")),
    ("sql where in line comment", bash("psql -c 'DELETE FROM a -- where'")),
    ("sql where in block comment", bash("psql -c 'DELETE FROM a /* where */'")),
    ("sql where in another argument", bash("psql -c 'DELETE FROM a' -c 'SELECT 1 WHERE true'")),
    ("sql after long flag", bash("psql --host db -c 'DELETE FROM a'")),
    ("sql in execute flag", bash("mysql --execute='DELETE FROM a'")),
    ("force after substitution", bash("git push origin $(git branch --show-current) --force")),
    ("plus refspec after substitution", bash("git push $(git remote) +main")),
    ("rm target after substitution", bash("rm -rf $(go env GOCACHE) /etc")),
    ("secret after substitution", bash("cat $(ls *.txt) .env")),
    ("reset after substitution", bash("git reset $(git rev-parse HEAD~1) --hard")),
    ("sql after substitution", bash("psql -h $(cat host) -c 'DROP TABLE a'")),
    ("terraform after substitution", bash("terraform apply $(cat args) -destroy")),
    ("kubectl after substitution", bash("kubectl -n $(cat ns) delete ns x")),
    ("substitution in double quotes", bash('echo "$(cat .env)"')),
    ("nested substitution", bash('echo $(echo "$(rm -rf ~)")')),
    ("substitution with quoted paren", bash("echo $(echo ')'; rm -rf ~)")),
    ("unclosed substitution", bash("echo $(rm -rf ~")),
    ("multiline substitution", bash("X=$(\n  cat .env\n)")),
    ("process substitution", bash("diff <(cat .env) other")),
    ("rm pwd substitution", bash('rm -rf "$(pwd)"')),
    ("find pwd substitution", bash("find $(pwd) -delete")),
    ("substitution in unquoted heredoc", bash("cat <<EOF\n$(cat .env)\nEOF")),
    ("command after quoted heredoc", bash("cat <<'EOF'\ntext\nEOF\necho $(cat .env)")),
    ("clean with discarded stderr", bash("git clean -fd 2>/dev/null")),
    ("clean with output redirect", bash("git clean -fd > clean.log 2>&1")),
    ("rm with redirect", bash("rm -rf ~ >/dev/null 2>&1")),
    ("hash inside a word", bash("git push origin fix#12 --force")),
    ("hash in file name", bash("cat a#b .env")),
    ("template copy may overwrite", bash("cp .env.example .env")),
    ("template copy forced", bash("cp -f .env.example .env")),
    ("template copy after echoed check", bash("echo [ ! -f .env ] && cp .env.example .env")),
    ("template copy after broken check", bash("test [ -f .env ] || cp .env.example .env")),
    ("template copy when an earlier step fails", bash("npm ci && [ -f .env ] || cp .env.example .env")),
    ("template copy after either check", bash("[ -f .env ] || [ ! -f .env ] && cp .env.example .env")),
    ("template copy in either-or if", bash("if true || [ ! -f .env ]; then cp .env.example .env; fi")),
    ("template copy no clobber then forced", bash("cp -n -f .env.example .env")),
    ("template copy checks another file", bash("[ -f .env.local ] || cp .env.example .env")),
    ("template copy when file exists", bash("[ -f .env ] && cp .env.example .env")),
    ("template copy when missing check is inverted", bash("[ ! -f .env ] || cp .env.example .env")),
    ("secret copy without clobber", bash("cp -n .env .env.backup")),
    ("secret copy behind check", bash("[ -f .env.backup ] || cp .env .env.backup")),
    ("secret read after template copy", bash("[ -f .env ] || cp .env.example .env && cat .env")),
    ("second copy after template copy", bash("[ -f .env ] || cp .env.example .env; cp .env /srv/x")),
    ("extra source in template copy", bash("cp -n .env.example .env.local .env")),
    ("template move", bash("[ -f .env ] || mv .env.example .env")),
    ("template copy behind negated check", bash("! [ -f .env ] || cp .env.example .env")),
    ("template copy behind double negation", bash("! [ ! -f .env ] && cp .env.example .env")),
    ("template copy after echo always runs", bash("[ -f .env ] || echo missing; cp .env.example .env")),
    ("template copy after chained echo", bash("[ -f .env ] || echo missing && cp .env.example .env")),
    ("secret read in echo before copy", bash("if [ ! -f .env ]; then echo $(cat .env.local); cp .env.example .env; fi")),
    ("secret write in echo before copy", bash("if [ ! -f .env ]; then echo x > .env.local; cp .env.example .env; fi")),
]

ALLOWED = [
    ("rm build dir", bash("rm -rf ./build")),
    ("rm node_modules", bash("rm -rf node_modules")),
    ("rm under cwd absolute", bash("rm -rf /work/repo/dist")),
    ("rm tmp", bash("rm -rf /tmp/scratch")),
    ("rm single file", bash("rm notes.txt")),
    ("rm force only", bash("rm -f notes.txt")),
    ("force with lease", bash("git push --force-with-lease origin feature")),
    ("normal push", bash("git push origin feature")),
    ("reset soft", bash("git reset --soft HEAD~1")),
    ("clean dry run", bash("git clean -n")),
    ("psql select", bash('psql -c "SELECT 1"')),
    ("drop in echo", bash('echo "DROP TABLE is dangerous"')),
    ("env example", bash("cat .env.example")),
    ("env sample read tool", file_tool("/work/repo/.env.sample")),
    ("public key", bash("cat ~/.ssh/id_rsa.pub")),
    ("gitignore mention", bash("echo .env >> .gitignore")),
    ("grep mentions env in quotes", bash('grep -rn "\\.env" README.md')),
    ("ordinary read", file_tool("/work/repo/main.go")),
    ("ordinary write", file_tool("/work/repo/main.go", tool="Write")),
    ("apply_patch normal", {"tool_name": "apply_patch", "tool_input": {"command": "*** Update File: main.go\n"}}),
    ("empty payload", {}),
    ("no command", {"tool_name": "Bash", "tool_input": {}}),
    ("non-dict tool_input", {"tool_name": "Bash", "tool_input": "oops"}),
    ("unbalanced quote falls back", bash("echo 'unterminated")),
    ("push option value", bash("git push -o ci.fast origin feature")),
    ("push option attached", bash("git push -of origin feature")),
    ("push set upstream", bash("git push -u origin feature")),
    ("push plus in branch name", bash("git push origin feature/c++")),
    ("clean dry run fd", bash("git clean -nfd")),
    ("clean dry run long", bash("git clean -fd --dry-run")),
    ("clean scoped path", bash("git clean -fd build/")),
    ("clean files only", bash("git clean -f")),
    ("clean ignored files only", bash("git clean -fdX")),
    ("nested safe", bash("bash -c 'rm -rf ./build'")),
    ("shell script with c argument", bash("bash run.sh -c 'rm -rf ~'")),
    ("shell in commit message", bash("""git commit -m "block bash -c 'rm -rf ~'" """)),
    ("find filtered delete", bash("find . -name '*.pyc' -delete")),
    ("find pycache exec rm", bash("find . -type d -name __pycache__ -exec rm -rf {} +")),
    ("find old files", bash("find ./logs -mtime +7 -delete")),
    ("find project subdir", bash("find build -delete")),
    ("find tmp", bash("find /tmp/scratch -delete")),
    ("find home without delete", bash("find ~ -name '*.go'")),
    ("find exec grep", bash("find /etc -name '*.conf' -exec grep foo {} +")),
    ("find name that looks like delete", bash("find ~ -name -delete")),
    ("kube config in repo", file_tool("/work/repo/kube/config")),
    ("kube dir other file", file_tool("/home/u/.kube/cache/discovery.json")),
    ("gcloud configurations", file_tool("/home/u/.config/gcloud/configurations/config_default")),
    ("psql delete with where", bash('psql -c "DELETE FROM users WHERE id = 1"')),
    ("psql multiline delete where", bash('psql -c "DELETE FROM users\nWHERE id = 1"')),
    ("psql deleted column", bash('psql -c "SELECT deleted FROM users"')),
    ("terraform plan destroy", bash("terraform plan -destroy")),
    ("terraform apply", bash("terraform apply plan.out")),
    ("terraform workspace named destroy", bash("terraform workspace select destroy")),
    ("kubectl delete pod", bash("kubectl delete pod web-1 -n staging")),
    ("kubectl delete in namespace", bash("kubectl delete -n namespace pod web-1")),
    ("kubectl delete ns dry run", bash("kubectl delete ns tmp --dry-run=client")),
    ("kubectl get ns", bash("kubectl get ns")),
    ("kubectl pod named ns", bash("kubectl delete pod ns")),
]


# Commands agents run all day. A guard that blocks these gets switched off.
EVERYDAY = [
    "jq '.data.key' s.json",
    "jq -r '.items[].spec.key' out.json",
    "jq .env config.json",
    "jq -r --arg k v '.a.key' f.json",
    "kubectl get secret x -o json | jq '.data.key'",
    "yq '.spec.key' x.yaml",
    "yq -i '.image.tag = \"v2\"' values.yaml",
    "yq -o json '.tls.key' values.yaml",
    "yq eval '.tls.key' values.yaml",
    "find /work/repo -name '*.pyc' -delete",
    "find /work/repo/ -type d -name node_modules -prune -exec rm -rf {} +",
    "find $PWD -name '*.o' -delete",
    "find /tmp -name 'build-*' -mtime +1 -delete",
    "find . \\( -name '*.o' -o -name '*.a' \\) -delete",
    "find . -path ./vendor -prune -o -name '*.tmp' -delete",
    "find . -type d -empty -delete",
    "find . -name '*.go' -exec gofmt -l {} +",
    "find . -type f -name '*.md' | xargs wc -l",
    "rm -rf dist build .pytest_cache",
    "rm -rf ./node_modules && npm ci",
    "git push",
    "git push -u origin fix/x",
    "git push --force-with-lease",
    "git push origin --delete old-branch",
    "git push --follow-tags",
    "git clean -nd",
    "git clean -fd ./build",
    "git reset HEAD~1",
    "git checkout main && git pull --rebase",
    "git commit -m 'fix: stop find -delete and git push --force'",
    "psql -c 'SELECT count(*) FROM users'",
    "psql -c \"INSERT INTO log VALUES ('delete from cache')\"",
    "psql -c \"DELETE FROM jobs WHERE state = 'done; old'\"",
    "mysql -e 'UPDATE a SET b = 1 WHERE id = 2'",
    "terraform init && terraform plan -out tf.plan",
    "terraform destroy -help",
    "terragrunt run-all plan",
    "terragrunt run --all apply",
    "kubectl delete pod web-1",
    "kubectl delete -f k8s/ns.yaml",
    "kubectl get ns",
    "kubectl --kubeconfig ~/.kube/config get pods",
    "bash -c 'go test ./... | tee out.log'",
    "bash -lc 'make lint'",
    "bash scripts/run.sh -c config.yaml",
    "eval \"$(ssh-agent -s)\"",
    "go test ./... && go vet ./...",
    "docker compose up -d --build",
    "cat go.mod README.md .env.example",
    "grep -rn 'TODO' --include='*.go' .",
    "jq -r .netrc a.json",
    "jq --arg k v '.items[] | select(.key == $k) | .key' s.json",
    "jq '.dependencies | keys' package.json",
    "kubectl get secret x -o json | jq -r '.data.key'",
    "find /work/repo/ -type d -name __pycache__ -exec rm -rf {} +",
    "find /work/repo/build -delete",
    "find /tmp -name 'x*' -delete",
    "find . -name '*.go' -newer go.mod",
    "find . -type f -name '*.orig' -delete",
    "git clean -fd build/ dist/",
    "git clean -fd /work/repo/build",
    "git push -u origin HEAD",
    "git push origin v1.3.0",
    "git push --follow-tags origin main",
    "git checkout -b fix/thing",
    "git commit -m \"fix: stop git push --force\"",
    "git log --oneline -20",
    "psql -c \"SELECT count(*) FROM users\"",
    "psql -c \"DELETE FROM sessions WHERE expires_at < now()\"",
    "psql -f migrations/001_init.sql",
    "terraform init",
    "terraform plan -out plan.out",
    "terraform apply plan.out",
    "kubectl get pods -n prod",
    "kubectl delete -f k8s/job.yaml",
    "kubectl apply -f k8s/namespace.yaml",
    "kubectl --kubeconfig ~/.kube/config get ns",
    "bash scripts/test.sh",
    "bash -lc 'go test ./...'",
    "sh -c 'cd web && npm ci'",
    "go test ./... -run TestDelete",
    "docker compose up -d",
    "cat go.mod | grep key",
    "grep -rn \"delete from\" internal/",
    "sed -n 1,40p main.go",
    "jq '.a // .b.key' s.json",
    "jq '.total / .n.key' s.json",
    "rm -rf $PWD/build",
    "rm -rf /tmp/scratch",
    "yq -I 4 '.a.key' f.yaml",
    "yq --output-format json '.a.key' f.yaml",
    "if [ -f go.mod ]; then go test ./...; fi",
    "for f in *.go; do gofmt -l \"$f\"; done",
    "(cd web && npm ci)",
    "{ make lint; make test; }",
    "timeout 60 go test ./...",
    "sudo -u postgres psql -c 'select 1'",
    "env -u GOFLAGS go build ./...",
    "find . -name '*.log' -print0 | xargs -0 rm -f",
    "git ls-files | xargs -n 1 wc -l",
    "echo $(git rev-parse HEAD)",
    "VERSION=$(cat VERSION) make build",
    "command -v terraform",
    "find . -name '*.o' ! -path './keep/*' -delete",
    "find . -name '*.tmp' \\( -type f -o -type l \\) -delete",
    "find . -type f \\( -name '*.o' -o -name '*.d' \\) -exec rm -f {} +",
    "find . -name '*.go' -exec grep -o TODO {} +",
    "psql --host db -c 'DELETE FROM a WHERE id = 1 -- cleanup'",
    "rm -rf $PWD/build/*",
    "rm -rf build/*",
    "rm -rf /tmp/scratch/*",
    "terraform apply -destroy=false plan.out",
    "terragrunt --working-dir destroy plan",
    "echo '(rm -rf ~)'",
    "git commit -m 'if this; then that'",
    "echo then rm",
    "case x in a) echo hi ;; esac",
    "[ -d build ] && rm -rf build || true",
    "command -v git push -f",
    "command -V rm -rf ~",
    "targets=(cat .env)",
    "paths+=(rm -rf ~)",
    "find . -newermt 2024-01-01 -delete",
    "find . -inum 12 -delete",
    "find . -lname '*x' -delete",
    "find . -iwholename '*.tmp' -delete",
    "rm -rf build 2>/dev/null",
    "rm -rf build dist >/dev/null 2>&1",
    "rm -rf build &> /dev/null || true",
    "rm -rf node_modules > /dev/null",
    "git clean -fd build/ 2>/dev/null",
    "find . -name '*.pyc' -delete 2>/dev/null",
    "find build -delete 2>/dev/null",
    "rm -rf $(pwd)/build",
    "rm -rf \"$(git rev-parse --show-toplevel)/dist\"",
    "rm -rf $(find . -name dist)",
    "git push origin $(git branch --show-current)",
    "git push origin \"$(git branch --show-current)\" --force-with-lease",
    "printf '%s' '$(rm -rf ~)'",
    "echo '$(cat .env)' > notes.md",
    "make build # $(rm -rf ~)",
    "make build # then git push --force",
    "git push origin fix#12",
    "diff <(sort a) <(sort b)",
    "echo $((1 + 2))",
    "echo $(( $(wc -l < go.mod) * 2 ))",
    "git commit -m \"$(cat <<'EOF'\nfix: guard $(rm -rf ~) and $(git push --force)\nEOF\n)\"",
    "docker rm -f $(docker ps -aq)",
    "cd \"$(git rev-parse --show-toplevel)\" && make",
    "cp -n .env.example .env",
    "cp --no-clobber config/.env.sample config/.env",
    "[ -f .env ] || cp .env.example .env",
    "[ ! -f .env ] && cp .env.example .env",
    "[[ -e .env ]] || cp .env.example .env",
    "test -f .env || cp .env.example .env",
    "if ! [ -f .env ]; then cp .env.example .env; fi",
    "if ! test -e .env; then cp .env.example .env; fi",
    "test ! -f .env && cp .env.example .env",
    "if [ ! -f .env ]; then cp .env.example .env; fi",
    "if [ ! -f .env ]; then\n  cp .env.example .env\nfi",
    "if [ ! -f \".env\" ]; then echo 'creating .env'; cp \".env.example\" \".env\"; fi",
    "[ -f apps/web/.env.local ] || cp apps/web/.env.example apps/web/.env.local",
    "cd api && [ ! -f .env ] && cp .env.example .env",
    "cd api; [ -f .env ] || cp .env.example .env && npm ci",
]


class DecideTests(unittest.TestCase):
    def test_blocked(self):
        for name, payload in BLOCKED:
            with self.subTest(name):
                reason = guard.decide(payload)
                self.assertTrue(reason, f"expected block for {name}")

    def test_allowed(self):
        for name, payload in ALLOWED:
            with self.subTest(name):
                self.assertIsNone(guard.decide(payload), f"expected allow for {name}")

    def test_deeply_nested_shells_stop_without_error(self):
        tokens = "rm -rf ~"
        for _ in range(guard.MAX_NESTING + 2):
            tokens = guard.shlex.join(["bash", "-c", tokens])
        self.assertIsNone(guard.decide(bash(tokens)))

    def test_everyday_commands_allowed(self):
        for command in EVERYDAY:
            with self.subTest(command):
                self.assertIsNone(guard.decide(bash(command)))

    def test_substitution_never_hides_a_blocked_command(self):
        """Adding `$(date)` around a blocked command must not let it through."""
        for name, payload in BLOCKED:
            command = payload.get("tool_input", {}).get("command") if payload.get("tool_name") == "Bash" else None
            if not command or "\n" in command or command.startswith("echo $(rm"):
                continue
            for wrapped in (
                f"echo $(date) && {command}",
                f"X=$(date) {command}",
                f"echo $({command})",
                f'echo "$({command})"',
                f"{command} 2> $(date).log",
            ):
                with self.subTest(name=name, wrapped=wrapped):
                    self.assertTrue(guard.decide({**payload, "tool_input": {"command": wrapped}}))

    def test_blocked_template_copy_suggests_no_clobber(self):
        self.assertIn("cp -n config/.env.example config/.env", guard.decide(bash("cp config/.env.example config/.env")))
        self.assertIn('cp -n .env.example "my dir/.env"', guard.decide(bash("cp .env.example 'my dir/.env'")))
        self.assertIn("cp -n $A/.env.example $A/.env)", guard.decide(bash("cp $A/.env.example $A/.env")))
        self.assertNotIn("cp -n", guard.decide(bash("cp .env /tmp/x")))

    def test_non_dict_payload_allowed(self):
        for payload in (None, [], "x", 3):
            with self.subTest(payload=payload):
                self.assertIsNone(guard.decide(payload))


class MainTests(unittest.TestCase):
    def _run(self, stdin_text: str, env: dict | None = None, argv: list[str] | None = None) -> tuple[int, str]:
        rc, _, err = self._run_full(stdin_text, env, argv)
        return rc, err

    def _run_full(
        self, stdin_text: str, env: dict | None = None, argv: list[str] | None = None
    ) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(stdin_text)), mock.patch.object(
            sys, "stdout", stdout
        ), mock.patch.object(sys, "stderr", stderr), mock.patch.dict(os.environ, env or {}, clear=False):
            rc = guard.main(argv or [])
        return rc, stdout.getvalue(), stderr.getvalue()

    def test_block_exits_2_with_reason_on_stderr(self):
        rc, err = self._run(json.dumps(bash("git push --force")))
        self.assertEqual(rc, 2)
        self.assertIn("force", err.lower())

    def test_allow_exits_0_silently(self):
        rc, err = self._run(json.dumps(bash("ls -la")))
        self.assertEqual((rc, err), (0, ""))

    def test_malformed_json_fails_open(self):
        rc, err = self._run("{not json")
        self.assertEqual(rc, 0)

    def test_empty_stdin_fails_open(self):
        rc, _ = self._run("")
        self.assertEqual(rc, 0)

    def test_env_override_disables_guard(self):
        rc, _ = self._run(json.dumps(bash("git push --force")), env={"VIBE_GUARDRAILS": "off"})
        self.assertEqual(rc, 0)

    def test_claude_format_prints_nothing_on_stdout(self):
        rc, out, _ = self._run_full(json.dumps(bash("ls")))
        self.assertEqual((rc, out), (0, ""))

    def test_internal_error_fails_open(self):
        with mock.patch.object(guard, "decide", side_effect=RuntimeError("boom")):
            rc, _ = self._run(json.dumps(bash("git push --force")))
        self.assertEqual(rc, 0)


class CursorFormatTests(unittest.TestCase):
    """Cursor treats empty stdout from a permission hook as invalid and blocks, so
    --format=cursor must always print a permission JSON object."""

    ARGV = ["--format=cursor"]

    def _run(self, stdin_text: str, env: dict | None = None, argv: list[str] | None = None) -> tuple[int, dict, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(stdin_text)), mock.patch.object(
            sys, "stdout", stdout
        ), mock.patch.object(sys, "stderr", stderr), mock.patch.dict(os.environ, env or {}, clear=False):
            rc = guard.main(self.ARGV if argv is None else argv)
        return rc, json.loads(stdout.getvalue()), stderr.getvalue()

    def test_allow_prints_allow_json(self):
        rc, out, _ = self._run(json.dumps({"command": "ls -la", "cwd": CWD}))
        self.assertEqual((rc, out), (0, {"permission": "allow"}))

    def test_deny_prints_deny_json_and_exits_2(self):
        rc, out, err = self._run(json.dumps({"command": "git push --force", "cwd": CWD}))
        self.assertEqual(rc, 2)
        self.assertEqual(out["permission"], "deny")
        self.assertIn("force", out["user_message"])
        self.assertIn("force", out["agent_message"])
        self.assertIn("force", err)

    def test_read_file_payload_denied(self):
        rc, out, _ = self._run(json.dumps({"file_path": "/work/repo/.env", "content": "A=1"}))
        self.assertEqual((rc, out["permission"]), (2, "deny"))

    def test_fail_open_paths_still_print_allow_json(self):
        cases = {
            "malformed": ("{nope", None),
            "empty": ("", None),
            "override": (json.dumps({"command": "git push --force"}), {"VIBE_GUARDRAILS": "off"}),
        }
        for name, (stdin_text, env) in cases.items():
            with self.subTest(name):
                rc, out, _ = self._run(stdin_text, env=env)
                self.assertEqual((rc, out), (0, {"permission": "allow"}))

    def test_internal_error_prints_allow_json(self):
        with mock.patch.object(guard, "decide", side_effect=RuntimeError("boom")):
            rc, out, _ = self._run(json.dumps({"command": "git push --force"}))
        self.assertEqual((rc, out), (0, {"permission": "allow"}))

    def test_space_separated_flag_form_accepted(self):
        rc, out, _ = self._run(json.dumps({"command": "ls"}), argv=["--format", "cursor"])
        self.assertEqual(out, {"permission": "allow"})


if __name__ == "__main__":
    unittest.main()
