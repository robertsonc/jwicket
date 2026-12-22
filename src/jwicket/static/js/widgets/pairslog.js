// What the Zone pairs panel did, for a lab run (Spec 009 section 15, #172). Each line is a UTC time
// and words from fixed sets: never a zone, host, application, session or user name.
const MAX_LINES = 200;

export class PairsLog {
  constructor(h) {
    this.pre = h('pre', {});
    this.el = h('div', { class: 'sx-poll-log' },
      h('h2', { class: 'sx-cap' }, 'Zone pairs log'),
      h('p', {}, `The last ${MAX_LINES} changes of the panel, the policy inventory and the selection in this tab, without names. `
        + 'The last word says what changed the selection.'),
      this.pre);
    this.last = '';
    this.count = 0;
  }

  // Append, so that text the operator has selected to copy survives the next line.
  note({ panel, inventory, selection, cause }) {
    const line = `panel ${panel} · inventory ${inventory} · ${selection}`;
    if (line === this.last && !cause) return;
    this.last = line;
    this.pre.append(`${new Date().toISOString()} ${line}${cause ? ` · ${cause}` : ''}\n`);
    this.count += 1;
    if (this.count > MAX_LINES) this.pre.firstChild.remove();
  }
}
