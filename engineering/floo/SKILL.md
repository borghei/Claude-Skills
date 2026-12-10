---
name: floo
description: Build and run production web apps on Floo through its MCP server: hosting, managed Postgres, auth, scheduled jobs, storage, secrets, and logs. Use when deploying an agent-built app to production, adding Floo as the MCP platform in an agent workflow, or moving a prototype onto managed hosting with a database.
license: MIT + Commons Clause
metadata:
  version: 1.0.0
  author: borghei
  category: engineering
  domain: app-platform
  tier: POWERFUL
  updated: 2026-12-09
  frameworks: floo-mcp, managed-postgres, agent-deployment
  tags:
    - floo
    - deployment
    - hosting
    - postgres
    - mcp
    - internal-tools
---
# Floo

The agent builds and runs production web apps on Floo: hosting, managed Postgres, auth for people and agents, scheduled jobs, file storage, secrets, and logs, all managed through Floo's remote MCP server. Floo offers a 7-day free trial.

## Core Capabilities

- **App hosting** — the agent deploys a web app to production and reads back its URL, deploy status, and logs
- **Managed Postgres** — the agent provisions the app's database and runs schema changes through the platform instead of a separate database provider
- **Auth** — the agent wires sign-in for the app's users and agent access to the platform
- **Scheduled jobs** — the agent registers cron-style jobs that run inside the hosted app
- **Storage and secrets** — the agent stores files and sets environment variables and secrets without committing them to the repo
- **MCP management** — the agent does all of the above through 40 MCP tools, with no dashboard steps

## When to Use

- Deploying an agent-built internal tool or web app to production
- Moving a local prototype onto managed hosting with a real database
- Adding Postgres, auth, scheduled jobs, or file storage to an app the agent built
- Checking deploy status or reading production logs for an app on Floo

## Clarify First

Before deploying, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **App shape:** the framework and start command, and whether the app needs Postgres, auth, scheduled jobs, or storage (selects which Floo features the agent provisions).
- **Access:** a Floo API key in the `FLOO_KEY` environment variable, or OAuth sign-in (sets how the MCP client authenticates).
- **Environment:** which secrets the app needs in production, supplied as values to set on Floo, never as values to commit.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## MCP Server

Floo's MCP server is remote, over Streamable HTTP:

```json
{
  "mcpServers": {
    "floo": {
      "url": "https://api.getfloo.com/mcp",
      "headers": {
        "Authorization": "Bearer ${FLOO_KEY}"
      }
    }
  }
}
```

The agent can also connect with OAuth sign-in instead of a bearer key. Docs: https://getfloo.com/docs/guides/mcp

Validate: confirm the client lists Floo's tools after connecting, and confirm `FLOO_KEY` is set in the environment rather than pasted into a committed config file.

## Workflow

1. Connect the MCP client to `https://api.getfloo.com/mcp` with the bearer `FLOO_KEY` header or OAuth, as shown above.
   Validate: confirm the Floo tools appear in the client's tool list before touching the app.
2. Describe the app to Floo: framework, start command, and the features it needs (Postgres, auth, scheduled jobs, storage).
   Validate: confirm the created app's name and feature set match the request.
3. Set the app's secrets and environment variables on Floo, for example a session secret for an internal orders dashboard used by a 12-person operations team.
   Validate: confirm every variable the app reads at boot is set, and none of the values appear in the repo.
4. Deploy the app and wait for the deploy to finish.
   Validate: confirm the deploy status is successful and the returned production URL loads.
5. Read the production logs after the first real request and fix the first error before handing over.
   Validate: confirm the logs show the request handled with no unhandled exception.
6. Done when the app is live on its Floo URL, its database and jobs are provisioned, and the user has the URL plus the list of features the agent enabled.

## Related Skills

| Skill | Use When |
|-------|----------|
| **aws-solution-architect** | Designing an architecture that runs on AWS instead of a managed app platform |
| **saas-scaffolder** | Scaffolding the multi-tenant SaaS app itself before deploying it |
| **mcp-server-builder** | Building a new MCP server rather than connecting to Floo's |
| **env-secrets-manager** | Auditing how an app handles secrets across environments |

## Scope & Limitations

**This skill covers:**

- Deploying and managing web apps on Floo through its MCP server and API
- Floo managed Postgres, auth, scheduled jobs, storage, secrets, and logs
- Connecting an MCP client to Floo with a `FLOO_KEY` bearer key or OAuth

**This skill does NOT cover:**

- Building the app itself: framework code, UI, and business logic stay with the app's own skills
- Other hosting platforms (AWS, GCP, Azure, Vercel): see the cloud-architect skills in this domain
- Billing or plan changes on a Floo account, which the account owner does outside the agent workflow

## Anti-Patterns

### Committing the API Key

**Mistake:** Pasting a real Floo API key into `mcp.json` or another committed config file.
**Why it happens:** It makes the example run with no setup step.
**Instead:** Reference the `FLOO_KEY` environment variable in the config, as in the MCP Server section, and set the value only in the local environment.

### Declaring Success on a Started Deploy

**Mistake:** Reporting the app as deployed when the deploy has only started.
**Why it happens:** The deploy call returns before the build finishes.
**Instead:** Wait for the deploy status, open the production URL, and read the logs after the first request before reporting success.

### Recreating Platform Features in App Code

**Mistake:** Hand-rolling a cron runner, a file store, or a second database inside the app when Floo already provides it.
**Why it happens:** The agent reaches for the pattern it knows from unmanaged hosting.
**Instead:** Provision the Floo feature (scheduled job, storage, managed Postgres) through the MCP tools and keep the app code to the product logic.

### Setting Secrets by Editing the Repo

**Mistake:** Writing production secret values into `.env` files or source to make a deploy pass.
**Why it happens:** Local development works that way.
**Instead:** Set each value on Floo as a secret or environment variable in step 3 of the workflow, and keep only variable names in the repo.

## Files

| File | Purpose |
|------|---------|
| `SKILL.md` | This skill: Floo MCP connection, deploy workflow, and anti-patterns |
