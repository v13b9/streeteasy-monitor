"""Trace check: every scenario in docs/specs/ has a test, and every test cites a scenario; with
--coverage, every line of project code is run by some scenario's test, and every scenario's tests run
some project code. 

Specs: docs/specs/<spec>.md, file names in lowercase letters and hyphens (market-data.md) so their
IDs can be cited. A scenario is a line `- *1.2 Title*` on its own, with indented
`  - **GIVEN** / **WHEN** / **THEN** ...` lines under it; its ID is `<spec> 1.2`.
Tests: the first line of a test's docstring starts with the IDs it covers, then a colon:
`\"\"\"risk 2.1: ...\"\"\"`, or several IDs comma-separated: `\"\"\"risk 2.1, risk 2.2: ...\"\"\"`.
TypeScript and JavaScript tests (files `bun test` finds: `*.test.ts`, `*.spec.tsx`, `*_test.js`, ...,
anywhere under ROOT outside dot-folders, node_modules/, dist/, build/ and venvs) cite the same way in
the first string argument of `test(...)` or `it(...)`, bun's modifiers included (`test.only`,
`test.each(table)(...)`): `test("risk 2.1: ...", () => ...)`. `describe` titles neither cite nor need to.
Go tests (`func TestXxx` and `func FuzzXxx` in `*_test.go`, outside vendor/, testdata/, other modules and the
folders above) cite in the first line of the comment directly above them: `// risk 2.1: ...`. Subtests don't cite.

Usage: python scripts/trace.py [ROOT] [--coverage] [--map]   (ROOT: the project, default the current folder)
  (no flag)   exit 1 and a list of problems if anything doesn't trace
  --coverage  also check code against scenarios, from .coverage written by `pytest --cov --cov-context=test`;
              a scenario that only checks declarations gets `  - **DECLARED** in `path`` under it.
              Go (a go.mod at ROOT): from coverage.out, written by
              `go test -coverpkg=./... -coverprofile=coverage.out ./...`; `func main` of a `package main`
              is left out (keep it to one line that calls a function tests can call)
  --map       print spec -> scenario -> tests (-> files and lines, with --coverage) and exit 0
  --help      print this

Settings, in the project's pyproject.toml:
  [tool.trace]
  exempt = ["ops"]   # specs whose tests run code coverage can't see (shell scripts): no code check"""

import ast
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

SCENARIO = re.compile(r"^- \*(\d+\.\d+) (.+)\*$")
LOOKS_LIKE_SCENARIO = re.compile(r"^\s*[-*+]\s+\*+\s*\d+\.\d+")  # catches near-misses of SCENARIO
ID = r"[a-z][a-z-]* \d+\.\d+"
CITATION = re.compile(rf"^({ID}(?:, {ID})*):")
EXEMPT_FROM_CODE = {"checks", "trace"}  # specs whose scenarios test the checks themselves, not project code
SPEC_NAME = re.compile(r"^[a-z][a-z-]*$")
DECLARED = re.compile(r"^  - \*\*DECLARED\*\* in (`[^`]+`(?:, `[^`]+`)*)$")  # trace 2.5: the code a scenario declares
LOOKS_LIKE_DECLARED = re.compile(r"^\s*[-*+]\s+\*+\s*declared", re.IGNORECASE)
TEST_MODULE = re.compile(r"^(test_.*|.*_test)\.py$")
SCRIPT_TEST = re.compile(r"^.+[._](test|spec)\.(js|jsx|ts|tsx)$")  # trace 1.4: the files `bun test` runs
SCRIPT_TOKEN = re.compile(
    r"""(?P<skip>\s+|//[^\n]*|/\*.*?\*/)"""
    r"""|(?P<str>'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`)"""
    r"""|(?P<name>[A-Za-z_$][\w$]*)|(?P<num>\d[\w.]*)|(?P<punct>.)""",
    re.DOTALL,
)
REGEX_LITERAL = re.compile(r"/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*")
REGEX_AFTER = set("(,=:[!&|?{};+-*%<>~^") | {
    "", "return", "typeof", "case", "do", "else", "in", "of", "void", "yield", "await", "throw", "new", "delete",
    "instanceof",
}
TEST_MODIFIERS = {"only", "skip", "todo", "if", "skipIf", "todoIf", "each", "failing", "concurrent", "serial"}
SKIP_FOLDERS = {"node_modules", "dist", "build"}  # dependencies and build output, besides dot-folders and venvs
GO_TEST_FILE = re.compile(r"^[^._].*_test\.go$")  # trace 1.5
GO_SKIP_FOLDERS = {"vendor", "testdata"}  # the go tool ignores these, and folders starting with `_`
GO_TOKEN = re.compile(
    r"""//[^\n]*|/\*.*?\*/|`[^`]*`|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'""", re.DOTALL
)
GO_TEST = re.compile(r"^func\s+((?:Test|Fuzz)(?![a-z])\w*)\(")
GO_DIRECTIVE = re.compile(r"^//([a-z0-9]+:[a-z0-9]|nolint\b)")
GO_BLOCK = re.compile(r"^(.+):(\d+)\.\d+,(\d+)\.\d+ (\d+) (\d+)$")  # a coverage.out line: file, lines, statements, runs
GO_MAIN_PACKAGE = re.compile(r"^package\s+main\b", re.MULTILINE)
GO_MAIN = re.compile(r"^func\s+main\s*\(\s*\)")
GO_COVER = "run go test -coverpkg=./... -coverprofile=coverage.out ./..."

Lines = dict[str, set[int]]  # project file (relative to the root) -> line numbers


class TraceError(Exception):
    """Something trace can't check, with the message saying what to do."""


def scenarios(spec_dir: Path, errors: list[str] | None = None) -> dict[str, str]:
    """Scenario ID -> title, for every spec file. Duplicate IDs and malformed scenario lines go to `errors`."""
    out: dict[str, str] = {}
    errors = [] if errors is None else errors
    for path in sorted(spec_dir.glob("*.md")):
        for n, line in enumerate(path.read_text().splitlines(), 1):
            m = SCENARIO.match(line)
            if m:
                key = f"{path.stem} {m[1]}"
                if key in out:
                    errors.append(f"{path.name}:{n} repeats scenario {key!r}")
                out[key] = m[2]
            elif LOOKS_LIKE_SCENARIO.match(line):
                errors.append(f"{path.name}:{n} looks like a scenario but isn't `- *n.m Title*`: {line.strip()}")
    return out


def declared(spec_dir: Path, errors: list[str] | None = None) -> dict[str, list[str]]:
    """Scenario ID -> the paths its `**DECLARED** in `path`` bullet names (trace 2.5). The bullet belongs to
    the scenario directly above it (only indented or blank lines between); others go to `errors`."""
    out: dict[str, list[str]] = {}
    errors = [] if errors is None else errors
    for path in sorted(spec_dir.glob("*.md")):
        current = None
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if m := SCENARIO.match(line):
                current = f"{path.stem} {m[1]}"
            elif line.strip() and not line[0].isspace():
                current = None
            if d := DECLARED.match(line):
                if current is None:
                    errors.append(f"{path.name}:{n} has a DECLARED bullet that isn't under a scenario")
                else:
                    out.setdefault(current, []).extend(re.findall(r"`([^`]+)`", d[1]))
            elif LOOKS_LIKE_DECLARED.match(line):
                errors.append(
                    f"{path.name}:{n} looks like a DECLARED bullet but isn't `  - **DECLARED** in `path``: "
                    f"{line.strip()}"
                )
    return out


def _imports(test_file: Path) -> set[str]:
    """Every module a test file imports, as dotted names (`from a import b` gives `a` and `a.b`)."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(test_file.read_text())):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names |= {node.module} | {f"{node.module}.{alias.name}" for alias in node.names}
    return names


def _module(path: str) -> str:
    """`src/pkg/mod.py` -> `pkg.mod`; `src/pkg/__init__.py` -> `pkg`."""
    parts = Path(path).with_suffix("").parts
    parts = parts[1:] if parts[:1] == ("src",) else parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _tests(body: list[ast.stmt], prefix: str) -> list[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]]:
    """Test functions as pytest collects them: `test*` functions, also inside `Test*` classes."""
    out: list[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]] = []
    for node in body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith("test"):
            out.append((f"{prefix}::{node.name}", node))
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            out += _tests(node.body, f"{prefix}::{node.name}")
    return out


def citations(test_dir: Path) -> dict[str, list[str] | None]:
    """Test name (`path::[Class::]test`) -> the scenario IDs it cites, or None when its docstring cites none."""
    out: dict[str, list[str] | None] = {}
    files = sorted({*test_dir.rglob("test_*.py"), *test_dir.rglob("*_test.py")})
    for path in files:
        for name, node in _tests(ast.parse(path.read_text()).body, str(path.relative_to(test_dir))):
            doc = (ast.get_docstring(node) or "").splitlines()
            m = CITATION.match(doc[0]) if doc else None
            out[name] = m[1].split(", ") if m else None
    return out


def _files(root: Path, name: re.Pattern[str]) -> list[Path]:
    """Files under ROOT whose name matches, skipping dot-folders, node_modules/, dist/, build/ and Python
    virtual environments (trace 1.4)."""
    found: list[Path] = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = [
            d
            for d in dirs
            if d not in SKIP_FOLDERS and not d.startswith(".") and not (Path(folder) / d / "pyvenv.cfg").exists()
        ]
        found += [Path(folder) / f for f in files if name.match(f)]
    return sorted(found)


def _script_tokens(text: str) -> list[tuple[str, str, int]]:
    """(kind, text, line) for a JS/TS source, comments dropped. Kinds: str, name, punct (numbers and
    regex literals are `num`). A `/` where an operand is expected starts a regex literal, so quotes in
    one don't start a string."""
    out: list[tuple[str, str, int]] = []
    pos, line = 0, 1
    while pos < len(text):
        prev = out[-1][1] if out and out[-1][0] in ("punct", "name") else ("x" if out else "")
        if text[pos] == "/" and text[pos : pos + 2] not in ("//", "/*") and prev in REGEX_AFTER:
            m = REGEX_LITERAL.match(text, pos)
            if m:
                out.append(("num", m[0], line))
                pos = m.end()
                continue
        m = SCRIPT_TOKEN.match(text, pos)
        assert m and m.lastgroup  # (?P<punct>.) with DOTALL matches any character
        if m.lastgroup != "skip":
            out.append((m.lastgroup, m[0], line))
        line += m[0].count("\n")
        pos = m.end()
    return out


def _script_test_calls(tokens: list[tuple[str, str, int]]) -> list[tuple[int, str | None]]:
    """(line, title) for each `test(...)` / `it(...)` call, with bun's modifiers (`test.only`, `test.each(table)(...)`,
    `test.each<T>(...)`); title is the first argument's text when it is a string literal, else None. Other
    members (`it.next()`, `test.describe`) and definitions (`test(s) {`, `test(s: string): void`) aren't tests."""
    out: list[tuple[int, str | None]] = []
    for i, (kind, text, line) in enumerate(tokens):
        if kind != "name" or text not in ("test", "it") or (i and tokens[i - 1][1] in (".", "function")):
            continue
        j = i + 1
        while j < len(tokens):
            if tokens[j][1] == "." and j + 1 < len(tokens) and tokens[j + 1][1] in TEST_MODIFIERS:
                j += 2
            elif tokens[j][0] == "str" and tokens[j][1][0] == "`":  # test.each`table`(...)
                j += 1
            elif tokens[j][1] == "<" and tokens[j - 1][1] == "each":  # test.each<[number]>(...)
                j = _closing(tokens, j, "<", ">") + 1
            elif tokens[j][1] == "(":
                end = _closing(tokens, j)
                after = tokens[end + 1][1] if end + 1 < len(tokens) else ""
                if after in ("(", "."):  # test.each(table)(...), test.if(x)(...), test.skipIf(x).only(...)
                    j = end + 1
                    continue
                if after not in ("{", ":"):  # a method or signature named test / it
                    first = tokens[j + 1] if j + 1 < len(tokens) else ("punct", ")", line)
                    out.append((line, first[1][1:-1] if first[0] == "str" else None))
                break
            else:
                break
    return out


def _closing(tokens: list[tuple[str, str, int]], start: int, opens: str = "([{", closes: str = ")]}") -> int:
    """Index of the bracket closing tokens[start] (the last token if it never closes)."""
    depth = 0
    for k in range(start, len(tokens)):
        if tokens[k][0] == "punct":
            depth += (tokens[k][1] in opens) - (tokens[k][1] in closes)
        if depth == 0:
            return k
    return len(tokens) - 1


def script_tests(root: Path) -> list[Path]:
    """TypeScript and JavaScript test files under ROOT (trace 1.4)."""
    return _files(root, SCRIPT_TEST)


def script_citations(root: Path, errors: list[str] | None = None) -> dict[str, list[str] | None]:
    """Test name (`path/from/root.test.ts::title`, or `...:line` when the title isn't a string literal) ->
    the scenario IDs its title cites, or None (trace 1.4). Files that can't be read go to `errors`."""
    out: dict[str, list[str] | None] = {}
    errors = [] if errors is None else errors
    for path in script_tests(root):
        rel = path.relative_to(root).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            errors.append(f"{rel} can't be read: {e}")
            continue
        for line, title in _script_test_calls(_script_tokens(text)):
            m = CITATION.match(title) if title is not None else None
            out[f"{rel}::{title}" if title is not None else f"{rel}:{line}"] = m[1].split(", ") if m else None
    return out


def _go_main(text: str) -> range:
    """The lines of `func main` in a `package main` file, or none (trace 2.6). Comments and strings are
    reduced to their newlines first; gofmt puts the func and its closing brace at the start of a line."""
    code = GO_TOKEN.sub(lambda m: "\n" * m[0].count("\n"), text).split("\n")
    if not GO_MAIN_PACKAGE.search("\n".join(code)):
        return range(0)
    for n, line in enumerate(code, 1):
        if GO_MAIN.match(line):
            if line.rstrip().endswith("}"):
                return range(n, n + 1)
            end = next((m for m, rest in enumerate(code[n:], n + 1) if rest.rstrip() == "}"), len(code))
            return range(n, end + 1)
    return range(0)


def go_citations(root: Path, errors: list[str] | None = None) -> dict[str, list[str] | None]:
    """Test name (`path/from/root_test.go::TestXxx`) -> the scenario IDs its doc comment cites, or None
    (trace 1.5). Files that can't be read go to `errors`."""
    out: dict[str, list[str] | None] = {}
    errors = [] if errors is None else errors
    for path in _files(root, GO_TEST_FILE):
        rel = path.relative_to(root)
        if any(d in GO_SKIP_FOLDERS or d.startswith("_") for d in rel.parts[:-1]):
            continue
        if any((root / folder / "go.mod").is_file() for folder in rel.parents[:-1]):  # another module's tests
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            errors.append(f"{rel.as_posix()} can't be read: {e}")
            continue
        # Raw strings and block comments can hold lines that look like tests: keep only their newlines.
        lines = GO_TOKEN.sub(lambda m: "\n" * m[0].count("\n") if m[0][:2] == "/*" or m[0][0] == "`" else m[0], text)
        comment: list[str] = []  # the // lines directly above, without directives
        for line in lines.split("\n"):
            if line.startswith("//"):
                comment += [] if GO_DIRECTIVE.match(line) else [line[2:].strip()]
                continue
            if (test := GO_TEST.match(line)) and test[1] != "TestMain":
                m = CITATION.match(comment[0]) if comment else None
                out[f"{rel.as_posix()}::{test[1]}"] = m[1].split(", ") if m else None
            comment = []
    return out


def all_citations(root: Path, errors: list[str] | None = None) -> dict[str, list[str] | None]:
    """Python tests under ROOT/tests (named from there), then TypeScript, JavaScript and Go tests anywhere
    under ROOT (named from ROOT)."""
    return citations(root / "tests") | script_citations(root, errors) | go_citations(root, errors)


def is_go(root: Path) -> bool:
    return (root / "go.mod").is_file()


def go_coverage(root: Path) -> tuple[int, Lines]:
    """From ROOT/coverage.out: how many Go statements must be reached, and the lines of the blocks no test
    runs (trace 2.6). A block is listed once per test package, and counts as run if any of them ran it."""
    profile = root / "coverage.out"
    rows = profile.read_text(encoding="utf-8").splitlines()[1:] if profile.is_file() else []
    if not rows:
        raise TraceError(f"no Go coverage data in {profile}: {GO_COVER}")
    m = re.search(r'^module\s+"?([^\s"]+)', (root / "go.mod").read_text(encoding="utf-8"), re.MULTILINE)
    module = f"{m[1] if m else ''}/"
    runs: dict[tuple[str, int, int, str], tuple[int, int]] = {}  # block -> its statements, times run
    for n, row in enumerate(rows, 2):
        b = GO_BLOCK.match(row)
        if not b:
            raise TraceError(f"line {n} of coverage.out isn't a coverage line: {GO_COVER}")
        block = (b[1], int(b[2]), int(b[3]), row.split(" ")[0])
        runs[block] = (int(b[4]), runs.get(block, (0, 0))[1] + int(b[5]))
    statements = 0
    missing: Lines = defaultdict(set)
    mains: dict[str, range] = {}
    for (name, first, last, _), (count, ran) in runs.items():
        rel = name.removeprefix(module)
        if rel not in mains:
            if rel == name:
                raise TraceError(f"{name} isn't in this module: {GO_COVER}")
            if not (root / rel).is_file():
                raise TraceError(f"{rel} is in the coverage data but not on disk: {GO_COVER}")
            mains[rel] = _go_main((root / rel).read_text(encoding="utf-8"))
        if first in mains[rel] or not count:  # main, or an empty func
            continue
        statements += count
        if not ran:
            missing[rel] |= set(range(first, last + 1))
    return statements, missing


def has_python(root: Path) -> bool:
    """Whether --coverage reads Python's data: always, except in a Go project with no Python tests."""
    return not is_go(root) or bool(citations(root / "tests"))


def coverage_by_test(root: Path, data_file: Path | None = None) -> tuple[Lines, dict[str, Lines]]:
    """From ROOT/.coverage (recorded with test contexts): every statement of project code, and the lines
    each test runs (setup, run and teardown together; parametrized cases merged). Project code is every
    measured file under ROOT outside tests/. Lines run only on import count as run by the test named ''."""
    try:
        import coverage
    except ImportError as e:
        raise TraceError("--coverage needs the coverage package (pytest-cov installs it)") from e
    root = root.resolve()
    data_file = data_file or root / ".coverage"
    if not data_file.is_file():
        raise TraceError(f"no coverage data at {data_file}: run pytest --cov --cov-context=test first")
    cov = coverage.Coverage(data_file=str(data_file), config_file=_coverage_config(root))
    cov.load()
    data = cov.get_data()
    if not data.measured_contexts() - {""}:
        raise TraceError("coverage data has no test contexts: run pytest --cov --cov-context=test")
    test_files = {name.split("::")[0] for name in citations(root / "tests")}
    statements: Lines = {}
    by_test: dict[str, Lines] = defaultdict(lambda: defaultdict(set))
    for measured in sorted(data.measured_files()):
        path = (root / measured).resolve()  # relative_files = true stores paths relative to the root
        if (
            not path.is_relative_to(root)
            or path.is_relative_to((root / "tests").resolve())
            or TEST_MODULE.match(path.name)
        ):
            continue
        rel = path.relative_to(root).as_posix()
        if not path.is_file():
            raise TraceError(f"{rel} is in the coverage data but not on disk: rerun the tests with coverage")
        _, stmts, excluded, *_ = cov.analysis2(str(path))
        statements[rel] = set(stmts)
        for line, contexts in (data.contexts_by_lineno(measured) or {}).items():
            first = line if line in excluded else _statement_start(line, statements[rel])
            for context in contexts:
                by_test[_test_name(context, test_files)][rel].add(first)
    return statements, by_test


def _statement_start(line: int, statements: set[int]) -> int:
    """The statement a run line belongs to. Coverage counts a statement at its first line but may record
    it as run on a later one (`if (` ... `):`), so a line that isn't a statement maps to the nearest
    statement above it."""
    if line in statements:
        return line
    return max((s for s in statements if s < line), default=line)


def _coverage_config(root: Path) -> str | bool:
    """The file coverage itself would read its settings from, looked up in ROOT rather than the current folder."""
    for name, section in (  # pytest-cov's --cov-config and COVERAGE_RCFILE are not read
        (".coveragerc", ""),
        ("setup.cfg", "[coverage:"),
        ("tox.ini", "[coverage:"),
        ("pyproject.toml", "[tool.coverage"),
    ):
        path = root / name
        if path.is_file() and section in path.read_text():
            return str(path)
    return False


def _test_name(context: str, test_files: set[str]) -> str:
    """`tests/test_a.py::TestA::test_x[p|1]|run` -> `test_a.py::TestA::test_x`, as citations() names tests.
    The context's path is relative to pytest's rootdir, which may be above ROOT, so it is matched to a
    test file by what follows a `tests/` folder."""
    node = context.rsplit("|", 1)[0] if "|" in context else context
    path, _, name = node.partition("::")
    if "[" in name and name.endswith("]"):
        name = name[: name.index("[")]
    parts = path.split("/")
    for i in range(len(parts)):  # left to right: the longest match wins (tests/sub/tests/...)
        if parts[i] == "tests" and "/".join(parts[i + 1 :]) in test_files:
            path = "/".join(parts[i + 1 :])
            break
    return f"{path}::{name}" if name else path


def _ranges(lines: set[int]) -> str:
    """{1, 2, 3, 7} -> '1-3, 7'."""
    out: list[list[int]] = []
    for n in sorted(lines):
        if out and out[-1][1] == n - 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(f"{a}-{b}" if a != b else f"{a}" for a, b in out)


def exempt_specs(root: Path, errors: list[str]) -> set[str]:
    """Specs exempt from 2.2 and 2.5: the checks' own, plus the project's `[tool.trace] exempt` (trace 3.2)."""
    path = root / "pyproject.toml"
    if not path.is_file():
        return set(EXEMPT_FROM_CODE)
    import tomllib  # here, not at the top: a project without pyproject.toml runs on any Python 3

    try:
        tool = tomllib.loads(path.read_text(encoding="utf-8")).get("tool", {})
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        errors.append(f"pyproject.toml isn't valid TOML: {e}")
        return set(EXEMPT_FROM_CODE)
    settings = tool.get("trace", {}) if isinstance(tool, dict) else None
    if not isinstance(settings, dict):
        errors.append("pyproject.toml: [tool.trace] must be a table")
        return set(EXEMPT_FROM_CODE)
    errors += [f"pyproject.toml: [tool.trace] has unknown setting {key!r}" for key in settings if key != "exempt"]
    exempt = settings.get("exempt", [])
    if not isinstance(exempt, list) or not all(isinstance(e, str) and SPEC_NAME.match(e) for e in exempt):
        errors.append("pyproject.toml: [tool.trace] exempt must be a list of spec names")
        return set(EXEMPT_FROM_CODE)
    return EXEMPT_FROM_CODE | set(exempt)


def problems(root: Path, coverage: bool = False) -> list[str]:
    out: list[str] = []
    exempt = exempt_specs(root, out)
    known = scenarios(root / "docs" / "specs", out)
    cited = all_citations(root, out)
    for test, ids in cited.items():
        if ids is None:
            out.append(f"{test} cites no scenario")
        else:
            out += [f"{test} cites unknown scenario {i!r}" for i in ids if i not in known]
    used = {i for ids in cited.values() if ids for i in ids}
    out += [f"scenario {i!r} ({title}) has no test" for i, title in known.items() if i not in used]
    declares = declared(root / "docs" / "specs", out)
    if coverage and is_go(root):
        out += [f"{p}:{_ranges(lines)} runs in no scenario's test" for p, lines in sorted(go_coverage(root)[1].items())]
    if coverage and has_python(root):
        out += _code_problems(root / "tests", known, cited, declares, exempt, *coverage_by_test(root))
    return out


def _code_problems(
    test_dir: Path,
    known: dict[str, str],
    cited: dict[str, list[str] | None],
    declares: dict[str, list[str]],
    exempt: set[str],
    statements: Lines,
    by_test: dict[str, Lines],
) -> list[str]:
    out: list[str] = []
    for path, stmts in statements.items():
        run = set().union(*(files.get(path, set()) for files in by_test.values()))
        if missing := stmts - run:
            out.append(f"{path}:{_ranges(missing)} runs in no scenario's test")
    for scenario, title in known.items():
        if scenario.split()[0] in exempt:
            continue
        tests = [t for t, ids in cited.items() if ids and scenario in ids]
        if any(t.split("::")[0].endswith(".go") for t in tests):
            continue  # Go's coverage doesn't say which test ran what
        runs_code = any(lines for t in tests for lines in by_test.get(t, {}).values())
        if scenario in declares:
            if runs_code:
                out.append(
                    f"scenario {scenario!r} ({title}) is marked DECLARED but its tests run project code: "
                    "remove the marker"
                )
                continue
            for path in declares[scenario]:
                if path not in statements:
                    out.append(f"scenario {scenario!r} ({title}) declares {path}, which isn't measured project code")
                    continue
                module = _module(path)
                out += [
                    f"scenario {scenario!r} ({title}) declares {path}, but {t}'s module doesn't import {module}"
                    for t in tests
                    if t.split("::")[0].endswith(".py") and module not in _imports(test_dir / t.split("::")[0])
                ]
            continue
        if not runs_code:
            out.append(f"scenario {scenario!r} ({title}): its tests run no project code")
    return out


def trace_map(root: Path, coverage: bool = False) -> str:
    """spec -> scenario -> its tests, then (with coverage) the files and lines those tests run together."""
    known = scenarios(root / "docs" / "specs")
    cited = all_citations(root)
    by_test = coverage_by_test(root)[1] if coverage and has_python(root) else {}
    declares = declared(root / "docs" / "specs")
    out: list[str] = []
    spec = None
    for scenario, title in known.items():
        if scenario.split()[0] != spec:
            spec = scenario.split()[0]
            out.append(f"{spec}.md")
        out.append(f"  {scenario} {title}")
        tests = [t for t, ids in cited.items() if ids and scenario in ids]
        out += [f"    {test}" for test in tests]
        code: Lines = defaultdict(set)
        for test in tests:
            for path, lines in by_test.get(test, {}).items():
                code[path] |= lines
        out += [f"    -> {path}: {_ranges(lines)}" for path, lines in sorted(code.items()) if lines]
        out += [f"    -> declared in {path}" for path in declares.get(scenario, [])]
    return "".join(f"{line}\n" for line in out)


def main(argv: list[str]) -> int:
    flags = {a for a in argv[1:] if a.startswith("--")}
    if "--help" in flags:  # trace 1.3
        print(__doc__)
        return 0
    args = [a for a in argv[1:] if not a.startswith("--")]
    if unknown := flags - {"--coverage", "--map"}:
        print(f"unknown option {sorted(unknown)[0]}; usage: trace.py [ROOT] [--coverage] [--map]")
        return 2
    root = Path(args[0]) if args else Path.cwd()
    coverage = "--coverage" in flags
    try:
        if "--map" in flags:
            print(trace_map(root, coverage), end="")
            return 0
        found = problems(root, coverage)
    except TraceError as e:
        print(e)
        return 1
    for p in found:
        print(p)
    if found:
        return 1
    cited = all_citations(root)  # read once: a big project's tests take seconds to parse
    summary = f"trace: {len(scenarios(root / 'docs' / 'specs'))} scenarios, {len(cited)} tests"
    if coverage and is_go(root):
        summary += f", {go_coverage(root)[0]} Go statements all reached"
    if coverage and has_python(root):
        summary += f", {sum(map(len, coverage_by_test(root)[0].values()))} lines of code all reached"
    print(summary)
    known = scenarios(root / "docs" / "specs")
    if len(known) > 3:  # trace 1.2: a pointer for cleanup, not a failure
        counts = {s: sum(s in (ids or []) for ids in cited.values()) for s in known}
        top = sorted(counts, key=lambda s: -counts[s])[:3]  # sorted is stable: ties stay in spec order
        print("most tests: " + ", ".join(f"{s} ({counts[s]})" for s in top))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv))
