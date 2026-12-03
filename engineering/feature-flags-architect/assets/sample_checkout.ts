// Sound sample for flag_audit.py: every flag read here exists in the export, has an owner and is recent.
import { ldClient, flags } from "./flags";

export async function renderCheckout(user: { id: string }) {
  const newCheckout = await ldClient.boolVariation("release.new_checkout", user, false);
  const recsOff = flags.isEnabled("ops.recs.kill_switch");
  return { newCheckout, recsOff };
}
