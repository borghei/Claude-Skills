import kleur from "kleur";
import { access, mkdir, writeFile, rm } from "node:fs/promises";
import { join, relative, sep } from "node:path";
import { findAgent, resolveAgentSkills, rewriteAgent } from "../agents.js";
import { getTarget, getInstallPath } from "../detect.js";
import { downloadSkill, downloadText } from "../download.js";
import { loadLockfile, saveLockfile, recordInstall } from "../lockfile.js";
import { log } from "../ui.js";

async function pathExists(p) {
  try {
    await access(p);
    return true;
  } catch {
    return false;
  }
}

const toPosix = (p) => p.split(sep).join("/");

// Agents are Claude Code subagents, so they always install into .claude/: the agent file into
// .claude/agents/, and every skill it uses into .claude/skills/ (kept if already there).
export async function addAgentCommand(agentName, options = {}) {
  const cwd = process.cwd();
  const agent = await findAgent(agentName);
  const target = getTarget("claude");
  const agentPath = join(cwd, ".claude", "agents", `${agent.name}.md`);

  if ((await pathExists(agentPath)) && !options.force) {
    log.warn(`${agent.name} is already installed at ${toPosix(relative(cwd, agentPath))}`);
    log.dim("Re-run with --force to overwrite.");
    process.exit(1);
  }

  log.header(`Installing agent ${kleur.cyan(agent.name)}`);
  const uses = await resolveAgentSkills(agent);
  const lockfile = await loadLockfile(cwd);
  const installed = {};

  for (const use of uses) {
    const skillPath = getInstallPath(target, use.skill.name, cwd);
    installed[use.rel] = toPosix(relative(cwd, skillPath));
    if (await pathExists(join(skillPath, "SKILL.md"))) {
      log.dim(`  skill ${use.skill.name}: already installed`);
      continue;
    }
    try {
      await downloadSkill(use.skill, skillPath);
    } catch (err) {
      // A partial download would look installed on the next run; remove it.
      await rm(skillPath, { recursive: true, force: true });
      throw err;
    }
    recordInstall(lockfile, use.skill, target, installed[use.rel]);
    log.dim(`  skill ${use.skill.name}: installed`);
  }

  const text = rewriteAgent(await downloadText(agent.path), installed);
  await mkdir(join(cwd, ".claude", "agents"), { recursive: true });
  await writeFile(agentPath, text, "utf8");

  lockfile.agents = lockfile.agents || {};
  lockfile.agents[agent.name] = {
    domain: agent.domain,
    path: toPosix(relative(cwd, agentPath)),
    skills: uses.map((u) => u.skill.name),
    installed_at: new Date().toISOString(),
  };
  await saveLockfile(lockfile, cwd);

  log.success(`Installed ${agent.name} with ${uses.length} skill${uses.length === 1 ? "" : "s"}`);
  log.dim(
    `Next: restart Claude Code (or run /agents). It delegates to ${agent.name} on its own when a ` +
      `request matches; you can also ask "use the ${agent.name} agent to …".`,
  );
  if (agent.plugin) {
    log.dim(
      `Using plugins instead? /plugin install ${agent.plugin}@claude-code-skills installs this agent with its whole domain.`,
    );
  }
}

export async function agentsCommand(options = {}) {
  const { listAgents } = await import("../agents.js");
  const agents = await listAgents();
  if (options.json) {
    process.stdout.write(JSON.stringify(agents, null, 2) + "\n");
    return;
  }
  if (!agents.length) {
    log.warn("This catalog lists no agents yet.");
    return;
  }
  for (const a of agents) {
    process.stdout.write(`  ${kleur.cyan(a.name.padEnd(26))} ${kleur.dim(a.domain.padEnd(16))} ${a.description}\n`);
  }
  log.info("");
  log.dim(`${agents.length} agents. Install one with: claude-skills add-agent <name>`);
}
