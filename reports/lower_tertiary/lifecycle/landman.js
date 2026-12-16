// Inlined into both offline posters and the Explorer by their builders.
function renderLandman(panel) {
  const text = value => String(value ?? "Not reported").replace(/[&<>]/g, c =>
    ({"&": "&amp;", "<": "&lt;", ">": "&gt;"}[c]));
  const owners = row => (row.working_interest || []).map(owner => {
    const group = owner.group == null ? "" : " · group " + text(owner.group);
    const aliquot = owner.aliquot == null ? "" : " · aliquot " + text(owner.aliquot);
    const pct = owner.gwi_pct == null ? "Not reported" : text(owner.gwi_pct) + "%";
    return `<div><b>${pct}</b> ${text(owner.name ?? owner.name_reason)}<small>${group}${aliquot}</small></div>`;
  }).join("") || "Not reported";
  const rows = panel.leases.map(row => {
    const actual = row.expiration_date
      ? `Actual ${text(row.expiration_date)}` : "No actual date reported";
    const expected = row.expected_expiration_date
      ? `<br>Expected ${text(row.expected_expiration_date)}` : "";
    const depth = row.water_depth_ft == null
      ? "Not reported" : text(row.water_depth_ft.toLocaleString()) + " ft";
    return `<tr>
      <td><b>${text(row.lease_num)}</b><br>${text(row.area_block)}</td>
      <td>${depth}<br>${text(row.dev_system)}</td>
      <td>${text(row.status)}</td><td>${text(row.effective_date)}</td>
      <td>${actual}${expected}</td>
      <td>${owners(row)}</td>
    </tr>`;
  }).join("");
  const partners = (panel.working_interest || []).map(w =>
    `${text(w.name)} ${text(w.wi)}%${w.operator ? " (op)" : ""}`).join(" · ");
  const interestNote = partners && panel.bsee_retrieved
    ? `<p><small>Field WI is a field-level partner split; its ownership date is not supplied in this panel.
       It has not been reconciled with the BSEE lease-owner assignments retrieved ${text(panel.bsee_retrieved)};
       the percentages and legal entities can differ.</small></p>`
    : "";
  const note = panel.block_note ? ` (${text(panel.block_note)})` : "";
  const source = panel.bsee_retrieved
    ? `<a href="https://www.data.bsee.gov/Main/Leasing.aspx">BSEE Lease Data and Lease Owner</a>
       · Retrieved ${text(panel.bsee_retrieved)} · Expected dates do not establish expiration.`
    : "BSEE lease details unavailable";
  return `<p>Field operator <b>${text(panel.operator)}</b>${partners ? " · Field WI " + partners : ""}
      · Field blocks ${text(panel.blocks.join(", "))}${note}</p>
    ${interestNote}
    <div style="overflow-x:auto"><table>
      <thead><tr><th>Lease / block</th><th>Depth / system</th><th>Status</th>
        <th>Effective</th><th>Expiration</th><th>Gross working interest by lease owner</th>
      </tr></thead><tbody>${rows}</tbody>
    </table></div><small>${source}</small>`;
}
