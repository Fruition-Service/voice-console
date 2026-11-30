// Plain-English labels for reason codes. Debug mode shows the raw codes instead.

const REASONS: Record<string, string> = {
  invalid_phone: "Invalid phone number",
  no_consent: "No consent",
  on_dnc: "On do-not-call list",
  duplicate_phone: "Duplicate phone",
  duplicate_external_id: "Duplicate lead ID in file",
  timezone_unknown: "Timezone unknown",
  missing_field: "Missing field",
  "missing_field:external_id": "Missing lead ID",
  "missing_field:first_name": "Missing first name",
  "missing_field:phone": "Missing phone",
  "missing_field:consent": "Missing consent",
  listed_debt_below_7k: "Listed debt under $7,000",
  state_out_of_scope: "State not in scope",
  not_decision_maker: "Not the decision maker",
  debt_below_7k: "Debt under $7,000",
  refused_card_closure: "Refused card closure",
  refused_affordability: "Refused program payment",
  dnc_requested: "Asked not to be called",
};

export function reasonLabel(code: string, debug: boolean): string {
  if (debug) return code;
  return REASONS[code] ?? code.replaceAll("_", " ");
}

export function slotLabel(slot: string): string {
  return slot.replace(/_usd$/, "").replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
}

export function fmtDateTime(iso: string): string {
  return new Date(iso).toLocaleString("en-AU", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}
