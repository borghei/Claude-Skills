---
description: Map a retired persona role to the matching agent and delegate to it.
---

Personas were retired. Each role now maps to a `cs-*` agent.

| Role | Agent | Plugin |
|---|---|---|
| `startup-cto` | cs-cto-advisor | c-level-skills |
| `solo-founder` | cs-ceo-advisor | c-level-skills |
| `finance-lead` | cs-ceo-advisor | c-level-skills |
| `growth-marketer` | cs-growth-marketer | marketing-skills |
| `content-strategist` | cs-marketing-lead | marketing-skills |
| `product-manager` | cs-product-manager | product-skills |
| `devops-engineer` | cs-platform-engineer | engineering-advanced-skills |
| `skill-creator` | no agent: use the `write-a-skill` skill in engineering | engineering-advanced-skills |

**Usage:** `/persona <role> [request]`

1. If a role was given, look it up in the table.
2. Delegate the user's request (the rest of the arguments, or ask for it if none) to that agent with the Agent tool. For `skill-creator`, read the `write-a-skill` skill instead.
3. If the agent is not installed, tell the user to run `npx @borghei/claude-skills add-agent <agent>`.
4. With no argument, print the table and ask which role fits.

See `agents/README.md` for the full agent index.
