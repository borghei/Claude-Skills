# Tooling, Workflows & Quality Bar

Read this when running the scaffolder or quality analyzer in depth, executing an
end-to-end project workflow, looking up the stack decision matrix / common issues,
troubleshooting tool behavior, or checking generated work against the quality bar.

## Tools

### Project Scaffolder

Generates fullstack project structures with boilerplate code.

**Supported Templates:**
- `nextjs` - Next.js 16 with App Router, React 19, TypeScript, Tailwind CSS v4
- `fastapi-react` - FastAPI backend + React frontend + PostgreSQL
- `mern` - MongoDB, Express, React, Node.js with TypeScript
- `django-react` - Django REST Framework + React frontend

**Usage:**

```bash
# List available templates
python3 scripts/project_scaffolder.py --list-templates

# Create Next.js project
python3 scripts/project_scaffolder.py nextjs my-app

# Create FastAPI + React project
python3 scripts/project_scaffolder.py fastapi-react my-api

# Create MERN stack project
python3 scripts/project_scaffolder.py mern my-project

# Create Django + React project
python3 scripts/project_scaffolder.py django-react my-app

# Specify output directory
python3 scripts/project_scaffolder.py nextjs my-app --output ./projects

# JSON output
python3 scripts/project_scaffolder.py nextjs my-app --output ./projects --format json
```

**Parameters:**

| Parameter | Description |
|-----------|-------------|
| `template` | Template name (nextjs, fastapi-react, mern, django-react) |
| `project_name` | Name for the new project directory |
| `--output, -o` | Output directory (required) |
| `--list-templates, -l` | List all available templates |
| `--format text\|json` | Output format (`--json` is an alias) |

**Output includes:**
- Project structure with all necessary files
- Package configurations (package.json, requirements.txt)
- TypeScript configuration
- Docker and docker-compose setup
- Environment file templates
- Next steps for running the project

---

### Code Quality Analyzer

Analyzes fullstack codebases for quality issues.

**Analysis Categories:**
- Security vulnerabilities (hardcoded secrets, injection risks)
- Code complexity metrics (cyclomatic complexity, nesting depth)
- Dependency health (outdated packages, known CVEs)
- Test coverage estimation
- Documentation quality

**Usage:**

```bash
# Analyze current directory
python3 scripts/code_quality_analyzer.py .

# Analyze specific project
python3 scripts/code_quality_analyzer.py /path/to/project

# Verbose output with detailed findings
python3 scripts/code_quality_analyzer.py . --verbose

# JSON output
python3 scripts/code_quality_analyzer.py . --format json

# Save report to file
python3 scripts/code_quality_analyzer.py . --output report.json
```

**Parameters:**

| Parameter | Description |
|-----------|-------------|
| `project_path` | Path to project directory (default: current directory) |
| `--verbose, -v` | Show detailed findings |
| `--format text\|json` | Output format (`--json` is an alias) |
| `--output, -o` | Write report to file |

**Output includes:** what was read (files, lines, test files), findings sorted by severity (each with the quoted line and a fix), up to three next actions, and a verdict line (`PASS` or `FIX n issues`). Exit 0 clean, 1 findings, 2 unusable input. No score or grade is produced.

---

## Workflows

### Workflow 1: Start New Project

1. Choose appropriate stack based on requirements
2. Scaffold project structure
3. Run initial quality check
4. Set up development environment

```bash
# 1. Scaffold project
python3 scripts/project_scaffolder.py nextjs my-saas-app

# 2. Navigate and install
cd my-saas-app
npm install

# 3. Configure environment
cp .env.example .env.local

# 4. Run quality check
python3 ../scripts/code_quality_analyzer.py .

# 5. Start development
npm run dev
```

### Workflow 2: Audit Existing Codebase

1. Run code quality analysis
2. Review security findings
3. Address critical issues first
4. Plan improvements

```bash
# 1. Full analysis
python3 scripts/code_quality_analyzer.py /path/to/project --verbose

# 2. Generate detailed report
python3 scripts/code_quality_analyzer.py /path/to/project --format json --output audit.json

# 3. Fix critical/high findings immediately
# 4. Create tickets for medium/low findings
```

### Workflow 3: Stack Selection

Use the tech stack guide to evaluate options:

1. **SEO Required?** → Next.js with SSR
2. **API-heavy backend?** → Separate FastAPI or NestJS
3. **Real-time features?** → Add WebSocket layer
4. **Team expertise** → Match stack to team skills

See `references/tech_stack_guide.md` for detailed comparison.

---

## Quick Reference

### Stack Decision Matrix

| Requirement | Recommendation |
|-------------|---------------|
| SEO-critical site | Next.js with SSR |
| Internal dashboard | React + Vite |
| API-first backend | FastAPI or Fastify |
| Enterprise scale | NestJS + PostgreSQL |
| Rapid prototype | Next.js API routes |
| Document-heavy data | MongoDB |
| Complex queries | PostgreSQL |

### Common Issues

| Issue | Solution |
|-------|----------|
| N+1 queries | Use DataLoader or eager loading |
| Slow builds | Check bundle size, lazy load |
| Auth complexity | Use Auth.js or Clerk |
| Type errors | Enable strict mode in tsconfig |
| CORS issues | Configure middleware properly |

---

## Troubleshooting

| Problem | Cause | Solution |
|---------|-------|----------|
| Scaffolder creates empty files | Template name misspelled or unsupported | Run `python project_scaffolder.py --list-templates` to verify available templates |
| Quality analyzer reports 0 files analyzed | Project path points to wrong directory or contains only non-code files | Confirm the path contains `.ts`, `.tsx`, `.js`, `.jsx`, `.py`, `.go`, `.java`, `.rb`, `.php`, or `.cs` files outside `node_modules/`, `.git/`, `dist/`, and other skip directories |
| False-positive hardcoded secret warnings | Regex matches long strings assigned to variables named `password`, `secret`, `token`, etc. | Review flagged lines manually; suppress by renaming variables or extracting values to `.env` files |
| No complexity findings for a JS/TS project | Per-function complexity is measured for Python only | Use ESLint's `complexity` rule for JS/TS |
| Dependency vulnerability check misses packages | Only a built-in subset of known CVEs is checked (lodash, axios, minimist, jsonwebtoken) | Supplement with `npm audit` or `pip-audit` for comprehensive CVE coverage |
| Docker Compose fails after scaffolding | Port 5432 already in use by a local PostgreSQL instance | Stop the local instance or remap the port in `docker-compose.yml` |
| Scaffolded Next.js project fails `npm install` | Node.js version below 18 or conflicting global packages | Use Node.js 18+ and run `npm install` in a clean shell without global `next` conflicts |

---

## Success Criteria

- **Analyzer exits 0** (no critical, high or medium findings) for all production codebases
- **Zero critical security findings** before merging to main branch
- **Test files present** for every module, plus the test runner's real coverage report
- **No Python function above complexity 10** (McCabe, 1976) without documented justification
- **Scaffolded projects build and start successfully** on first run after `npm install` / `pip install`
- **README and LICENSE present**

---

## Tool Reference

### project_scaffolder.py

**Purpose:** Generates complete fullstack project structures with boilerplate code, configuration files, Docker setup, and environment templates for four supported stack templates.

**Usage:**

```bash
python3 scripts/project_scaffolder.py <template> <project_name> [options]
python3 scripts/project_scaffolder.py --list-templates
```

**Flags:**

| Flag | Short | Type | Default | Description |
|------|-------|------|---------|-------------|
| `template` | -- | positional | (required) | Template name: `nextjs`, `fastapi-react`, `mern`, or `django-react` |
| `project_name` | -- | positional | (required) | Name for the new project directory |
| `--output` | `-o` | string | `.` (current directory) | Output directory where the project folder is created |
| `--list-templates` | `-l` | flag | false | List all available templates and exit |
| `--json` | -- | flag | false | Output result in JSON format |

**Example:**

```bash
# Scaffold a FastAPI + React project in a custom directory
python3 scripts/project_scaffolder.py fastapi-react my-api --output ./projects --json
```

**Output Formats:**

- **Human-readable (default):** Prints project name, template, location, file count, numbered next steps and a `PASS` verdict line.
- **JSON (`--format json`):** Returns a structured object with keys: `success`, `project_name`, `template`, `description`, `location`, `files_created`, `directories_created`, `next_steps`. Failures exit 2 with a one-line message on stderr.

---

### code_quality_analyzer.py

**Purpose:** Static analysis of fullstack codebases: security patterns, Python function complexity and length, large files, pinned dependencies against a small advisory list, test-file presence and README, each finding with quoted line and fix.

**Usage:**

```bash
python3 scripts/code_quality_analyzer.py [project_path] [options]
```

**Flags:**

| Flag | Short | Type | Default | Description |
|------|-------|------|---------|-------------|
| `project_path` | -- | positional | `.` (current directory) | Path to the project directory to analyze |
| `--verbose` | `-v` | flag | false | Show detailed findings including individual security issue locations |
| `--format` | -- | text/json | text | Output format; `--json` is an alias |
| `--output` | `-o` | string | (none) | Write the report to a file (writes JSON regardless of `--json` flag when used with human-readable mode) |

**Example:**

```bash
# Full verbose analysis with JSON report saved to disk
python3 scripts/code_quality_analyzer.py /path/to/project --verbose --format json --output audit.json
```

**Output Formats:**

- **Human-readable (default):** what was read, severity counts, findings (critical/high/medium; `--verbose` adds low/info) with `found:` and `fix:` lines, next actions, verdict.
- **JSON (`--format json`):** keys `verdict`, `read`, `counts`, `findings` (each `rule`, `severity`, `file`, `line`, `excerpt`, `message`, `fix`), `documentation`, `next_actions`, `notes`.
