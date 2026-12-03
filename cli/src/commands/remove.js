import { rm } from "node:fs/promises";
import { resolve } from "node:path";
import { loadLockfile, saveLockfile, removeInstall } from "../lockfile.js";
import { log } from "../ui.js";

export async function removeCommand(skillName) {
  const lockfile = await loadLockfile();
  const agent = Object.hasOwn(lockfile.agents ?? {}, skillName) ? lockfile.agents[skillName] : undefined;
  if (agent) {
    await rm(resolve(process.cwd(), agent.path), { force: true });
    delete lockfile.agents[skillName];
    await saveLockfile(lockfile);
    log.success(`Removed agent ${skillName} from ${agent.path} (its skills stay installed)`);
    return;
  }

  const record = Object.hasOwn(lockfile.installed ?? {}, skillName) ? lockfile.installed[skillName] : undefined;

  if (!record) {
    log.error(`${skillName} is not installed here.`);
    process.exit(1);
  }

  await rm(resolve(process.cwd(), record.path), { recursive: true, force: true });
  removeInstall(lockfile, skillName);
  await saveLockfile(lockfile);
  log.success(`Removed ${skillName} from ${record.path}`);
}
