// Inlined into both self-contained views. All source values are text.
function renderLeasePanel(panel, sourceHref) {
  const text = value => String(value ?? "—").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[c]));
  const percent = value => value == null ? "—" : text(value) + "%";
  const fieldWI = panel.working_interest.map(w => text(w.name) + " " + percent(w.wi)).join(" · ");
  const rows = panel.leases.map(row => {
    const operators = (row.current_operators || []).map(op =>
      text(op.operator_name ?? op.OPERATOR_NUM ?? op.operator_name_reason));
    const history = (row.operator_of_record_history || []).map(event =>
      text(event.designation_date ?? "Undated") + " · " + text(event.operator_name ?? event.operator_num));
    const owners = (row.current_owners || []).map(owner =>
      `<div>${text(owner.owner_name ?? owner.MMS_COMPANY_NUM ?? owner.owner_name_reason)} <b>${percent(owner.ASSIGNMENT_PCT)}</b>`
      + ` <small>(group ${text(owner.OWNER_GROUP_CODE)}, aliquot ${text(owner.OWNER_ALIQUOT_CD)})</small></div>`);
    return `<tr style="vertical-align:top;border-top:1px solid var(--line)">
      <th scope="row">${text(row.lease_num)}<br>${text(row.area_block)}</th>
      <td>${text(row.status)}<br>${text(row.effective_date)}</td>
      <td>${text(row.expiration_date)}<br>Expected ${text(row.expected_expiration_date)}</td>
      <td>${[...new Set(operators)].join("<br>") || text(row.operator_reason)}
        <details><summary>Designation history</summary>${history.join("<br>") || text(row.history_reason)}</details></td>
      <td>${owners.join("") || text(row.owner_reason)}</td></tr>`;
  }).join("");
  return `<p style="margin:0 0 10px">Field operator <b>${text(panel.operator)}</b>
    ${fieldWI ? " · Field WI " + fieldWI : ""} · Field blocks ${text(panel.blocks.join(", ") || null)}</p>
    <div style="overflow-x:auto"><table style="width:100%;min-width:760px;text-align:left;border-spacing:8px">
    <thead><tr><th>Lease / block</th><th>Status / effective</th><th>Actual expiry</th>
    <th>Designated operator</th><th>Lease working interest by assignment</th></tr></thead>
    <tbody>${rows}</tbody></table></div>
    <footer style="font-size:12px;color:var(--muted);margin-top:8px">
    ${text(panel.provenance)} · <a href="${text(sourceHref)}">Lease data and sources (JSON)</a><br>
    Field details come from the field registry and lifecycle facts. A dash means the source has no value.
    Designation dates show approvals only. Company names reflect retrieval.
    Interests are shown separately by owner group and aliquot. The records may contain errors and do not establish legal title.
    </footer>`;
}
