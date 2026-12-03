import { loadManifest } from "./manifest.js";

const SAFE_NAME = /^cs-[a-z0-9][a-z0-9-]*$/;
const PLUGIN_ROOT = "${CLAUDE_PLUGIN_ROOT}";

export async function listAgents() {
  const manifest = await loadManifest();
  return Array.isArray(manifest.agents) ? manifest.agents : [];
}

export async function findAgent(name) {
  const agents = await listAgents();
  const wanted = name.startsWith("cs-") ? name : `cs-${name}`;
  const agent = agents.find((a) => a.name === wanted);
  if (!agent) {
    const err = new Error(
      agents.length
        ? `Agent not found: ${name}. Available: ${agents.map((a) => a.name).join(", ")}`
        : `Agent not found: ${name}. This catalog lists no agents yet; update the CLI.`,
    );
    err.code = "NOT_FOUND";
    throw err;
  }
  if (!SAFE_NAME.test(agent.name)) {
    throw new Error(`Refusing agent with an unsafe name: ${agent.name}`);
  }
  return agent;
}

// The skills an agent needs, resolved by repo path (skill names are not unique across domains).
export async function resolveAgentSkills(agent) {
  const manifest = await loadManifest();
  return (agent.uses || []).map((use) => {
    const skill = manifest.skills.find((s) => s.path === use.path);
    if (!skill) throw new Error(`${agent.name} needs ${use.path}, which is missing from the catalog`);
    return { ...use, skill };
  });
}

function escapeRegExp(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

// Agents are written for the plugin layout: ${CLAUDE_PLUGIN_ROOT}/<skill folder>/scripts/...
// Outside a plugin nothing substitutes that variable, so point each path at the folder the
// skill was installed into. `installed` maps a use's `rel` to that folder (posix, from the
// project root). Longest rel first, so "discovery/x" is not eaten by a shorter prefix.
export function rewriteAgent(text, installed) {
  let out = text;
  const rels = Object.keys(installed).sort((a, b) => b.length - a.length);
  for (const rel of rels) {
    const re = new RegExp(`${escapeRegExp(PLUGIN_ROOT)}/${escapeRegExp(rel)}(?![\\w.-])`, "g");
    out = out.replace(re, installed[rel]);
  }
  const left = out.match(/\$\{CLAUDE_PLUGIN_ROOT\}\/[\w./-]*/);
  if (left) {
    throw new Error(`Cannot resolve ${left[0]}: the agent refers to a skill it does not declare`);
  }
  return out;
}
