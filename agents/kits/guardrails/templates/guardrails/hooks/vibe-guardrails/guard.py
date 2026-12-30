#!/usr/bin/env python3
"""Pre-tool-use guard shared by Claude Code, Codex CLI and Cursor.

Reads one tool-call JSON object on stdin. Exit 2 with a reason on stderr
blocks the call (all three tools honour that contract); exit 0 allows it.

Cursor is the exception: it treats empty stdout from a permission hook as
invalid output and blocks, so with --format=cursor every path (allow, deny and
every fail-open case) prints a {"permission": ...} JSON object.

Deliberately narrow: it only blocks catastrophic or secret-exposing actions.
It is a speed bump for a well-meaning agent, not a sandbox — shell parsing is
heuristic and can be bypassed by obfuscation. Any parse or internal error
fails open, so a bug here can never brick the agent. Set VIBE_GUARDRAILS=off
to disable it for a session.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shlex
import sys

SHELL_TOOLS = {"", "bash", "shell", "local_shell"}
# Words that can sit in front of a command without being one.
SHELL_KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "{", "!"}
# Commands that run another command -> their options that take a separate value.
COMMAND_WRAPPERS: dict[str, set[str]] = {
    "sudo": {"-u", "--user", "-g", "--group", "-h", "--host", "-p", "--prompt", "-C", "-D", "-R", "-T", "-U"},
    "doas": {"-u", "-C"},
    "env": {"-u", "--unset", "-C", "--chdir"},
    "nice": {"-n", "--adjustment"},
    "timeout": {"-k", "--kill-after", "-s", "--signal"},
    "xargs": {"-I", "-n", "-P", "-L", "-d", "-a", "-s", "-E", "--max-args", "--max-procs", "--delimiter", "--arg-file"},
    "stdbuf": {"-i", "-o", "-e"},
    "time": {"-f", "-o"},
    "exec": {"-a"},
    "command": set(),
    "nohup": set(),
}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
MAX_NESTING = 5  # `bash -c "bash -c ..."` levels to look into
# Commands that read, copy, or write file contents; a secret path argument is only
# an exposure when handed to one of these (or redirected into).
FILE_READERS_WRITERS = {
    "cat", "less", "more", "head", "tail", "bat", "grep", "rg", "sed", "awk", "cut",
    "cp", "mv", "tee", "xxd", "strings", "base64", "source", ".", "scp", "rsync",
    "nano", "vi", "vim", "code", "diff", "sort", "openssl",
    "jq", "yq",
}
# jq/yq options followed by values; the last value of --rawfile/--slurpfile is a file.
JQ_VALUE_FLAGS = {
    "--arg": 2, "--argjson": 2, "--indent": 1, "-L": 1, "-I": 1,
    "-p": 1, "--input-format": 1, "-o": 1, "--output-format": 1,
}
JQ_FILE_FLAGS = {"--rawfile": 2, "--slurpfile": 2, "-f": 1, "--from-file": 1}
DANGEROUS_RM_TARGETS = {"/", "/*", "~", "~/", "~/*", "*", ".", "..", "./*"}
SECRET_BASENAMES = (
    ".env", ".env.*", "*.pem", "id_rsa*", "id_ed25519*", "id_ecdsa*",
    "*.key", "*.p12", "*.pfx", ".npmrc", ".netrc", ".pgpass", ".git-credentials",
    "*.tfstate", "credentials.json", "kubeconfig", "prod.env",
)
# Cloud credentials whose basename alone is too generic, matched on the end of the path.
SECRET_PATH_SUFFIXES = (
    ".aws/credentials", ".kube/config",
    "gcloud/application_default_credentials.json", "gcloud/credentials.db", "gcloud/access_tokens.db",
    ".azure/msal_token_cache.json", ".azure/accessTokens.json",
)
SECRET_PATH_PARTS = ("gcloud/legacy_credentials/",)
SECRET_SAFE_SUFFIXES = (".example", ".sample", ".template", ".dist", ".pub")
SQL_DESTRUCTIVE = re.compile(r"\b(drop|truncate)\b", re.IGNORECASE)
SQL_DELETE = re.compile(r"\bdelete\s+from\b", re.IGNORECASE)
SQL_STRING = re.compile(r"'[^']*'|\"[^\"]*\"")
SQL_COMMENT = re.compile(r"(?<!^)--.*|/\*(?:.*?\*/|.*)", re.DOTALL)  # not at the start: that is a CLI flag
SQL_WHERE = re.compile(r"\bwhere\b", re.IGNORECASE)
# find tests that take a value. The second set actually narrows what gets deleted.
FIND_VALUE_FLAGS = {"-type", "-maxdepth", "-mindepth", "-perm", "-user", "-group", "-printf", "-fstype"}
FIND_FILTERS = {
    "-name", "-iname", "-path", "-ipath", "-wholename", "-regex", "-iregex", "-size", "-newer", "-samefile",
    "-mtime", "-mmin", "-atime", "-amin", "-ctime", "-cmin", "-inum", "-lname", "-ilname", "-iwholename",
    "-anewer", "-cnewer",
}
TERRAFORM_DESTROY_FLAG = re.compile(r"--?destroy(=true)?")
TERRAGRUNT_VALUE_FLAGS = {
    "--working-dir", "--terragrunt-working-dir", "--config", "--terragrunt-config", "--log-level",
    "--terragrunt-log-level", "--queue-include-dir", "--queue-exclude-dir", "--parallelism",
}
KUBECTL_VALUE_FLAGS = {"-n", "--namespace", "--context", "--cluster", "--user", "--kubeconfig", "-l", "--selector", "-f"}
KUBECTL_NAMESPACE_KINDS = {"ns", "namespace", "namespaces"}
# `[ -f X ] || cp A X` and `if [ ! -f X ]; then cp A X`: a copy that cannot overwrite X.
_WORD = r"""["']?([\w./-]+)["']?"""
COPY_IF_MISSING = re.compile(
    r"((^|&&|[;(]|\b(?:if|elif|then|else|do)\b)[ \t]*(!\s+)?(?:\[\[?|\btest)\s+(!\s+)?-[ef]\s+" + _WORD + r"(?:\s+\]\]?)?\s*"
    r"(\|\||&&|(?:;\s*)?then\b(?:\s*echo\b[^;&|\n]*[;\n])?)\s*)"
    r"cp\s+" + _WORD + r"\s+" + _WORD + r"(?=[ \t]*(?:$|[\n;&|)]))",
    re.MULTILINE,
)
SUBSTITUTION = "$_SUBSTITUTION"  # stands in for a $(...) whose output is unknown
QUOTED_HEREDOC = re.compile(r"<<-?\s*(?=['\"\\])['\"\\](\w+)")
PATCH_FILE_LINE = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+)$", re.MULTILINE)


def is_secret_path(path: str) -> bool:
    if not isinstance(path, str) or not path:
        return False
    path = path.strip().rstrip("/")
    if path.endswith(SECRET_SAFE_SUFFIXES):
        return False
    if path.endswith(SECRET_PATH_SUFFIXES) or any(part in path for part in SECRET_PATH_PARTS):
        return True
    base = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(base, pattern) for pattern in SECRET_BASENAMES)


def _tokenize(line: str) -> list[str]:
    try:
        lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""  # comments are already gone; shlex would also cut at the # in "fix#12"
        return list(lexer)
    except ValueError:  # unbalanced quotes: degrade to a crude split
        return line.split()


def _is_separator(token: str) -> bool:
    """`;`, `&&`, `|` and friends, also when glued to a parenthesis as in `);`."""
    return bool(token) and set(token) <= set(";|&()") and bool(set(token) & set(";|&"))


def _is_template_copy(source: str, target: str) -> bool:
    """`.env.example` -> `.env`: creates a secret file without exposing one."""
    return source.endswith(SECRET_SAFE_SUFFIXES) and is_secret_path(target)


def _drop_copies_if_missing(command: str) -> str:
    """Remove template copies that only run when the target does not exist yet."""

    def replace(match: re.Match[str]) -> str:
        condition, before, outer_not, inner_not, checked, operator, source, target = match.groups()
        checks_missing = bool(outer_not) != bool(inner_not)
        # In `a && [ -f X ] || cp A X` the copy also runs when a fails, whatever the check says.
        reliable = checks_missing if operator != "||" else not checks_missing and before != "&&"
        safe = reliable and checked == target and _is_template_copy(source, target)
        return condition + "true" if safe else match.group(0)

    return COPY_IF_MISSING.sub(replace, command)


def _closing_paren(text: str, start: int) -> int:
    """Index of the ")" that closes the "(" just before *start*, or len(text) when it is missing."""
    stack = [")"]
    i = start
    while i < len(text):
        char, top = text[i], stack[-1]
        if top == "'":
            if char == "'":
                stack.pop()
        elif char == "\\":
            i += 1
        elif char == top:
            stack.pop()
            if not stack:
                return i
        elif char == '"' or (char == "'" and top == ")"):
            stack.append(char)
        elif char == "(" and (top == ")" or text[i - 1] == "$"):
            stack.append(")")
        i += 1
    return len(text)


def _extract_substitutions(line: str) -> tuple[str, list[str]]:
    """Pull `$(...)`, `<(...)` and `>(...)` out of *line*; return the line with placeholders and the bodies."""
    out: list[str] = []
    bodies: list[str] = []
    quote = ""
    i = 0
    while i < len(line):
        char = line[i]
        if char == "\\" and quote != "'":
            out.append(line[i : i + 2])
            i += 2
            continue
        if quote != "'" and (line.startswith("$(", i) or (not quote and line.startswith(("<(", ">("), i))):
            end = _closing_paren(line, i + 2)
            body = line[i + 2 : end]
            bodies.append(body)
            out.append("$PWD" if body.strip() == "pwd" else SUBSTITUTION)
            i = end + 1
            continue
        if char == "#" and not quote and (i == 0 or line[i - 1].isspace()):
            break  # comment
        if char in "'\"" and quote in ("", char):
            quote = "" if quote else char
        out.append(char)
        i += 1
    return "".join(out), bodies


def _segments(command: str) -> tuple[list[list[str]], list[str]]:
    """Split a command into simple commands, plus the bodies of the substitutions found in it."""
    segments: list[list[str]] = []
    bodies: list[str] = []
    literal_until = ""  # delimiter of an open <<'EOF' heredoc, whose text the shell does not expand
    for line in command.splitlines():
        if literal_until:
            if line.strip() == literal_until:
                literal_until = ""
        else:
            heredoc = QUOTED_HEREDOC.search(line)
            line, found = _extract_substitutions(line)
            bodies.extend(found)
            literal_until = heredoc.group(1) if heredoc else ""
        current: list[str] = []
        for token in _tokenize(line):
            if _is_separator(token):
                if current:
                    segments.append(current)
                current = []
            else:
                current.append(token)
        if current:
            segments.append(current)
    return segments, bodies


def _split_redirects(tokens: list[str]) -> tuple[list[str], list[tuple[str, str]]]:
    """Separate `2>/dev/null`, `< file` and the like from the command: ([words], [(operator, target)])."""
    words: list[str] = []
    redirects: list[tuple[str, str]] = []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token and set(token) <= set("<>&|") and set(token) & set("<>"):
            if words and words[-1].isdigit():
                words.pop()  # the file descriptor in `2>`
            redirects.append((token, tokens[i + 1] if i + 1 < len(tokens) else ""))
            i += 2
        else:
            words.append(token)
            i += 1
    return words, redirects


def _strip_prefixes(tokens: list[str]) -> list[str]:
    """Drop keywords, `(`, VAR=x and wrappers such as `sudo -u me` or `timeout 5` from the front."""
    i = 0
    while i < len(tokens):
        token = tokens[i]
        wrapper = token.rsplit("/", 1)[-1]
        if re.fullmatch(r"\w+\+?=", token) and tokens[i + 1 : i + 2] and tokens[i + 1].startswith("("):
            return []  # array literal: a list of words, not a command
        if token in SHELL_KEYWORDS or set(token) == {"("} or re.fullmatch(r"\w+=.*", token, re.DOTALL):
            i += 1
        elif wrapper in COMMAND_WRAPPERS:
            i += 1
            while i < len(tokens) and tokens[i].startswith("-"):
                if wrapper == "command" and set(tokens[i]) & {"v", "V"}:
                    return []  # only looks the command up
                i += 2 if tokens[i] in COMMAND_WRAPPERS[wrapper] else 1
            if wrapper == "timeout":
                i += 1  # the duration
        else:
            break
    return tokens[i:]


def _inside(path: str, root: str) -> bool:
    """True when *path* is strictly below *root* (the root itself does not count)."""
    return path.rstrip("/").startswith(root.rstrip("/") + "/")


def _is_project(cwd: str) -> bool:
    """A cwd of "/" or $HOME would make nearly every absolute path "inside the project"."""
    return cwd.rstrip("/") not in {"", os.path.expanduser("~").rstrip("/")}


def _expand_pwd(target: str, cwd: str) -> str:
    return re.sub(r"^(\$PWD|\$\{PWD\})(?=/|$)", lambda _match: cwd, target)


def _covers_cwd(target: str, cwd: str) -> bool:
    """True when *target* is *cwd* itself or a parent of it."""
    resolved = os.path.normpath(os.path.join(cwd, os.path.expanduser(_expand_pwd(target, cwd))))
    root = os.path.normpath(cwd)
    return resolved == root or _inside(root, resolved)


def _is_broad_target(target: str, cwd: str) -> bool:
    """True when recursively deleting *target* would hit the whole project or anything outside it."""
    target = _expand_pwd(target, cwd)
    if target.startswith("/") and _inside(target, "/tmp") and ".." not in target.split("/"):
        return False
    if target.endswith("/*") and _covers_cwd(target[:-1], cwd):
        return True
    return (
        target in DANGEROUS_RM_TARGETS
        or target.startswith(("~", "$HOME", "${HOME}"))
        or ".." in target.split("/")
        or (target.startswith("/") and not (_is_project(cwd) and _inside(target, cwd)))
        or _covers_cwd(target, cwd)
    )


def _rm_reason(args: list[str], cwd: str) -> str | None:
    flags = [a for a in args if a.startswith("-")]
    recursive = any(
        a == "--recursive" or (not a.startswith("--") and ("r" in a[1:] or "R" in a[1:])) for a in flags
    )
    if not recursive:
        return None
    for target in (a for a in args if not a.startswith("-")):
        if _is_broad_target(target, cwd):
            return f"blocked: recursive rm on '{target}' (outside the project or too broad)"
    return None


def _find_reason(args: list[str], cwd: str) -> str | None:
    """Block `find ... -delete` / `-exec rm` outside the project, or on all of it."""
    i = 0
    while i < len(args) and args[i] in {"-H", "-L", "-P"}:
        i += 1
    roots: list[str] = []
    while i < len(args) and not args[i].startswith("-") and args[i] not in {"!", "("}:
        roots.append(args[i])
        i += 1
    # find evaluates left to right, so only filters placed before the action narrow it.
    deletes = filtered = unfiltered_delete = negated = False
    groups: list[tuple[bool, bool]] = []  # per open "(": (filtered outside, every "or" branch filtered so far)
    while i < len(args):
        flag = args[i]
        if flag in {"!", "-not"}:
            negated = True
            i += 1
            continue
        if negated and flag == "(":  # `! ( ... )` matches almost everything: not a filter
            depth = 1
            while depth and i + 1 < len(args):
                i += 1
                depth += {"(": 1, ")": -1}.get(args[i], 0)
        runs_rm = flag in {"-exec", "-execdir", "-ok", "-okdir"} and args[i + 1 : i + 2]
        if flag == "-delete" or (runs_rm and runs_rm[0].rsplit("/", 1)[-1] == "rm"):
            deletes = True
            unfiltered_delete = unfiltered_delete or not (filtered or any(outer for outer, _ in groups))
        elif flag == "(":
            groups.append((filtered, True))
            filtered = False
        elif flag == ")" and groups:
            outer, branches = groups.pop()
            filtered = outer or (branches and filtered)
        elif flag in {"-o", "-or", ","}:
            if groups:
                groups[-1] = (groups[-1][0], groups[-1][1] and filtered)
            filtered = False  # filters on the other side of an "or" do not apply here
        elif flag == "-empty":
            filtered = filtered or not negated
        elif flag in FIND_FILTERS or flag.startswith("-newer"):
            filtered = filtered or not negated
            i += 1
        elif flag in FIND_VALUE_FLAGS:
            i += 1
        negated = False
        i += 1
    if not deletes:
        return None
    for root in roots or ["."]:
        path = _expand_pwd(root, cwd).rstrip("/")
        narrowable = path == "/tmp" or (path in {".", cwd.rstrip("/")} and _is_project(cwd))
        if narrowable and not unfiltered_delete:
            continue
        if _is_broad_target(root, cwd):
            return f"blocked: find deleting files under '{root}' (outside the project or too broad)"
    return None


def _git_subcommand(args: list[str]) -> tuple[str, list[str]]:
    i = 0
    while i < len(args):
        if args[i] in {"-C", "-c"}:
            i += 2
        elif args[i].startswith("-"):
            i += 1
        else:
            return args[i], args[i + 1 :]
    return "", []


def _is_force_push(args: list[str]) -> bool:
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in {"-o", "--push-option"}:
            i += 2
            continue
        # Short flags combine (-uf); everything after an "o" is that option's value.
        short = arg[1:].split("o", 1)[0] if arg.startswith("-") and not arg.startswith("--") else ""
        if arg == "--force" or "f" in short or arg.startswith("+"):
            return True
        i += 1
    return False


def _clean_reason(args: list[str], cwd: str) -> str | None:
    flags: list[str] = []
    paths: list[str] = []
    i = 0
    while i < len(args):
        if args[i] in {"-e", "--exclude"}:
            i += 1  # skip the pattern
        elif args[i].startswith("-"):
            flags.append(args[i])
        else:
            paths.append(args[i])
        i += 1
    letters = "".join(a[1:] for a in flags if not a.startswith("--"))
    if "n" in letters or "--dry-run" in flags or not ("f" in letters or "--force" in flags):
        return None
    if "x" in letters:
        return "blocked: git clean -fdx deletes untracked and ignored files"
    # -X removes only ignored files (build output), so untracked work survives.
    broad = not paths or any(p in DANGEROUS_RM_TARGETS or p.startswith(":/") or _covers_cwd(p, cwd) for p in paths)
    if "d" in letters and "X" not in letters and broad:
        return "blocked: git clean -fd deletes all untracked files (preview with -n, or name a path)"
    return None


def _git_reason(args: list[str], cwd: str) -> str | None:
    sub, rest = _git_subcommand(args)
    flags = [a for a in rest if a.startswith("-")]
    if sub == "push" and _is_force_push(rest):
        return "blocked: git push --force or +refspec (use --force-with-lease)"
    if sub == "reset" and "--hard" in flags:
        return "blocked: git reset --hard discards uncommitted work"
    if sub == "clean":
        return _clean_reason(rest, cwd)
    return None


def _sql_reason(args: list[str]) -> str | None:
    sql = " ".join(args)
    if SQL_DESTRUCTIVE.search(sql):
        return "blocked: destructive SQL (DROP/TRUNCATE) from the shell"
    # An odd quote count means the statement continues on a line we cannot see here.
    if sql.count('"') % 2 or sql.count("'") % 2:
        return None
    statements = [part for arg in args for part in SQL_COMMENT.sub("", SQL_STRING.sub("''", arg)).split(";")]
    if any(SQL_DELETE.search(part) and not SQL_WHERE.search(part) for part in statements):
        return "blocked: SQL DELETE without WHERE from the shell"
    return None


def _terraform_reason(name: str, args: list[str]) -> str | None:
    if {"-help", "--help", "-h"} & set(args):
        return None
    words = [
        arg
        for previous, arg in zip(["", *args], args)
        if not arg.startswith("-") and not (name == "terragrunt" and previous in TERRAGRUNT_VALUE_FLAGS)
    ]
    sub = words[0] if words else ""
    if name == "terragrunt" and sub in {"run", "run-all", "stack"}:
        sub = next((w for w in words[1:] if w in {"destroy", "apply"}), "")
    if sub == "destroy" or (sub == "apply" and any(TERRAFORM_DESTROY_FLAG.fullmatch(a) for a in args)):
        return f"blocked: {name} destroy tears down real infrastructure"
    return None


def _kubectl_reason(args: list[str]) -> str | None:
    words: list[str] = []
    i = 0
    while i < len(args):
        if args[i] in KUBECTL_VALUE_FLAGS:
            i += 1
        elif not args[i].startswith("-"):
            words.append(args[i])
        i += 1
    if words[:1] != ["delete"] or any(a.startswith("--dry-run") and a != "--dry-run=none" for a in args):
        return None
    kinds = {kind for word in words[1:2] for kind in word.split("/", 1)[0].lower().split(",")}
    if kinds & KUBECTL_NAMESPACE_KINDS:
        return "blocked: kubectl delete namespace removes everything in it"
    return None


def _nested_command(name: str, args: list[str]) -> str | None:
    """The command string inside `bash -c '...'` or `eval ...`, if any."""
    if name == "eval":
        return " ".join(args)
    if name not in SHELLS:
        return None
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if not args[i].startswith("--") and "c" in args[i]:
            return args[i + 1] if i + 1 < len(args) else None
        # -o and -O take an option name, --rcfile/--init-file a path.
        i += 2 if args[i] in {"--rcfile", "--init-file"} or re.fullmatch(r"-\w*[oO]", args[i]) else 1
    return None


def _jq_files(args: list[str]) -> list[str]:
    """The file arguments of a jq/yq call, without the filter (`.data.key` looks like a *.key file)."""
    files: list[str] = []
    has_filter = False
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in JQ_FILE_FLAGS:
            i += JQ_FILE_FLAGS[arg]
            files.extend(args[i : i + 1])
            has_filter = has_filter or arg in {"-f", "--from-file"}
        elif arg in JQ_VALUE_FLAGS:
            i += JQ_VALUE_FLAGS[arg]
        elif arg in {"e", "eval", "ea", "eval-all"} or arg.startswith("-"):
            pass
        elif not has_filter and not arg.startswith(("/", "~", "./", "../", "$HOME", "${HOME}")):
            has_filter = True  # a leading path means the filter was left out (yq allows that)
        else:
            files.append(arg)
        i += 1
    return files


def _segment_reason(tokens: list[str], cwd: str, depth: int = 0) -> str | None:
    words, redirects = _split_redirects(tokens)
    for operator, target in redirects:
        if ">" in operator and is_secret_path(target):
            return f"blocked: writing to secret file '{target}'"
    tokens = _strip_prefixes(words)
    if not tokens:
        return None
    name, args = tokens[0].rsplit("/", 1)[-1], tokens[1:]

    nested = _nested_command(name, args)
    if nested is not None:
        reason = _shell_reason(nested, cwd, depth + 1)
    elif name == "rm":
        reason = _rm_reason(args, cwd)
    elif name == "git":
        reason = _git_reason(args, cwd)
    elif name == "find":
        reason = _find_reason(args, cwd)
    elif name in {"psql", "mysql", "mariadb"}:
        reason = _sql_reason(args)
    elif name in {"terraform", "tofu", "terragrunt"}:
        reason = _terraform_reason(name, args)
    elif name == "kubectl":
        reason = _kubectl_reason(args)
    else:
        reason = None
    if reason:
        return reason

    if name == "cp":
        paths = [a for a in args if not a.startswith("-")]
        letters = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
        no_clobber = ("n" in letters or "--no-clobber" in args) and "f" not in letters and "--force" not in args
        if no_clobber and len(paths) == 2 and _is_template_copy(*paths):
            return None
        if len(paths) == 2 and _is_template_copy(*paths):
            source, target = (f'"{path}"' if re.search(r"\s", path) else path for path in paths)
            return f"blocked: cp could overwrite '{paths[1]}' (use: cp -n {source} {target})"
    if name in FILE_READERS_WRITERS:
        inputs = [target for operator, target in redirects if operator == "<"]
        for arg in (_jq_files(args) if name in {"jq", "yq"} else args) + inputs:
            if is_secret_path(arg):
                return f"blocked: '{name}' on secret file '{arg}'"
    return None


def _shell_reason(command: str, cwd: str, depth: int = 0) -> str | None:
    if depth > MAX_NESTING:
        return None
    segments, bodies = _segments(_drop_copies_if_missing(command))
    for tokens in segments:
        reason = _segment_reason(tokens, cwd, depth)
        if reason:
            return reason
    for body in bodies:
        reason = _shell_reason(body, cwd, depth + 1)
        if reason:
            return reason
    return None


def _patch_paths(patch_text: str) -> list[str]:
    return PATCH_FILE_LINE.findall(patch_text)


def decide(payload: object) -> str | None:
    """Return a block reason, or None to allow."""
    if not isinstance(payload, dict):
        return None
    tool = str(payload.get("tool_name") or "").lower()
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        tool_input = {}
    cwd = str(payload.get("cwd") or os.getcwd())

    command = tool_input.get("command", payload.get("command"))
    if isinstance(command, str) and command:
        if tool in SHELL_TOOLS:
            reason = _shell_reason(command, cwd)
            if reason:
                return reason
        elif tool == "apply_patch":
            for path in _patch_paths(command):
                if is_secret_path(path):
                    return f"blocked: patch touches secret file '{path}'"

    for key in ("file_path", "path", "notebook_path"):
        path = tool_input.get(key, payload.get(key))
        if is_secret_path(path):
            return f"blocked: access to secret file '{path}'"
    return None


def _emit(cursor_format: bool, permission: str, reason: str | None = None) -> None:
    if cursor_format:
        payload = {"permission": permission}
        if reason:
            payload.update(user_message=reason, agent_message=reason)
        print(json.dumps(payload))


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    cursor_format = "--format=cursor" in argv or argv[-2:] == ["--format", "cursor"]
    if os.environ.get("VIBE_GUARDRAILS", "").lower() == "off":
        _emit(cursor_format, "allow")
        return 0
    try:
        reason = decide(json.loads(sys.stdin.read() or "null"))
    except Exception:  # noqa: BLE001 - fail open by design
        _emit(cursor_format, "allow")
        return 0
    if reason:
        message = f"{reason}. Set VIBE_GUARDRAILS=off to bypass if this is intentional."
        _emit(cursor_format, "deny", message)
        print(message, file=sys.stderr)
        return 2
    _emit(cursor_format, "allow")
    return 0


if __name__ == "__main__":
    sys.exit(main())
