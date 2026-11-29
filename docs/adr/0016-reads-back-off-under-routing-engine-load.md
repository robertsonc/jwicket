# ADR 0016: Reads back off when the routing engine is busy

Status: Accepted (2026-11-29, owner decision D22, in the owner's words: "D22 - Accepted"; written
by a contributor, revised the same day from the owner's requests). Nothing in it is built, and
every number in it is provisional until Q-LOAD-04 measures it. Decision 6, sharing the level
across login classes, still needs the security reviewer (D1, Spec 004 open question 15).

## Context

J-Wicket's reads cost the same whatever the routing engine is doing. The admission path has three
guards, and none of them looks at routing-engine load:

- fixed per-operator read floors, 1.5 s for Spec 004's endpoints and 2 s for Spec 001's
  ([`api.throttle_read`](../../src/jwicket/api.py), `SESSIONS_INTERVAL_S` and `LOGS_INTERVAL_S` in
  [`live.py`](../../src/jwicket/live.py), `MIN_READ_INTERVAL_S` in `api.py`);
- the session-list refusal above `MAX_UNFILTERED = 5000` matching sessions
  ([`live._guard`](../../src/jwicket/live.py), [`junos/sessions.py`](../../src/jwicket/junos/sessions.py)),
  which is J-Wicket's own number and untested (Spec 004 section 7.4, Q-LOAD-02);
- one device turn per operator, waiting at most 5 s ([`api.device_turn`](../../src/jwicket/api.py)),
  and at most two read handlers per account ([`api.add_read_route`](../../src/jwicket/api.py)).

Routing-engine CPU is already read, by `GET /api/health`, but only to draw the Overview's chart
(Spec 004 section 5.7). The only feedback is indirect: the browser keeps one poll in flight
([`views/sessions.js`](../../src/jwicket/static/js/views/sessions.js), `poll`), so a slower device
answers fewer polls. That slows J-Wicket in proportion to latency, not to load, and not at all
while latency is still normal.

Two more facts shape the choice:

- The floors are per web session. With the default four operators (`[auth] max_sessions`), the
  device sees up to four times one operator's load, and nothing caps the total.
- A session list makes the data plane send every matching session to the routing engine, which a
  2015 community-forum reply links to "Idle 0 percent" (Spec 004 section 7.4; **inferred** for
  current releases). It is the one read whose cost grows with something J-Wicket does not control.

A review suggestion of 2026-11-27 proposed refusing lists and doubling read floors at 85 % RE CPU.
This record keeps the direction and changes the mechanism, for the reasons in Decision.

On 2026-11-29 the owner asked that the SRX itself be responsible for limiting J-Wicket, with the
browser playing no part, and that a taxed device answer 429. J-Wicket's daemon already runs on the
routing engine, so it can read CPU from its own operating system instead of asking mgd for it. The
revision below does that, and records which limits Junos itself already offers.

## Decision

1. **Two layers, both on the device.** Junos's own limits (NETCONF `connection-limit` and
   `rate-limit`, an ingress filter with a policer for J-Wicket's port) cap connections and packets;
   they are the device administrator's, and J-Wicket never writes them (Spec 002 check 9, Spec 007).
   They do not look at CPU, and no load-aware RPC admission in mgd was found, so J-Wicket adds its
   own admission for its own expensive reads. The browser only obeys what the server says.
2. **A device-wide pressure level gates the expensive reads.** The daemon keeps one level,
   `normal`, `elevated`, `high` or `unknown`. Only reads whose cost can grow (the session list,
   `get-log` of a whole file, report and buffer reads, the log-sources configuration read) consult
   it. The signals that measure the device (the counted summary, the summary-only gauge and
   `/api/health`) are never refused for pressure, so J-Wicket can always see the device recover and
   tell the operator how many sessions match.
3. **The CPU signal is read locally.** A sampler thread in the daemon reads the operating system's
   CPU counters every sampling interval: FreeBSD `kern.cp_time` (through `ctypes`, or by running
   `/sbin/sysctl` as an argument list with no shell and a timeout), else `os.getloadavg()`. Neither
   sends an RPC or writes a `UI_NETCONF_CMD` line, and both work whatever the operators' login
   classes allow. The `get-route-engine-information` sampler of the first draft stays only as a
   fallback for a device where neither local source works. The second signal is unchanged: the
   latency of the counted summary J-Wicket already sends before each list, which sees a saturated
   mgd that an all-CPU average can hide (**inferred**).
4. **Hysteresis, two windows, and steps of one.** A level is entered on the sustained window or on
   several consecutive short-window samples, left only after the sustained window has stayed a
   margin below the entry threshold for several samples and a minimum dwell, and changed one step
   at a time, so J-Wicket's own list pulls cannot flip the level on every poll.
5. **Degrade by cost; refuse with 429.** `elevated` lowers the list cap, raises floors, refuses the
   Overview's background list and allows one session list in flight for the whole daemon. `high`
   answers the session list, whole-file log reads and an uncached log-sources read with HTTP 429,
   `reason: "pressure"` and `Retry-After`, sending no RPC, except a session list whose device-side
   filter matches at most a small cap (100 by default), which still runs. One session list is in
   flight for the whole daemon at every level, not only under pressure. 429 rather than 503 because J-Wicket is
   up and answering the cheap reads, and because the browser already holds a request back until its
   `Retry-After`. The browser's hold-off key gains `rows` for `/api/sessions`, so a refused list
   does not also silence the count and gauge. The exact table is in
   [Spec 004 section 5.8](../specs/004-live-sessions-and-logs.md#58-read-pressure-backing-off-when-the-routing-engine-is-busy).
6. **The level is shared; the figures are not.** Every web session sees the level, its reason
   codes and its source, which describe J-Wicket's own admission. CPU figures, which the daemon
   reads outside any login class, reach only a web session whose own `/api/health` read returned
   routing-engine CPU, so a class denied that RPC learns a coarse level, never a number. The level
   is still derived from a device figure: with its reason code it tells such a class that busy is
   at or above a known threshold, and since when. On the `rpc` fallback the sample is one
   operator's own read, so there the level derived from one class's read reaches another. The
   security reviewer still has to agree to both (D1, Spec 004 open question 15).
7. **Failing.** A local sample that times out or takes longer than its limit counts as `high`. A
   sampler that stops, or a device where no source works, gives `unknown`, which reads as at
   `elevated` and says so: a broken guard fails closed. Every threshold is a setting with a provisional default.

## Consequences

- During the incidents J-Wicket is for, a busy routing engine refuses the full session list. The
  operator still gets the matching count, the gauge, health, bounded log reads and a list narrowed
  to at most 100 matching sessions, and the page says why the full list is paused and what to run
  instead (`show security flow session summary`). There is no other override.
- With one list slot at every level, a second operator listing at the same moment waits up to 5 s,
  then gets the busy 429. The owner expects two operators at most (one SOC, one administrator).
- Sampling costs no RPC and no mgd time on the local sources, and runs whether or not anyone is
  signed in. With `sysctl` it is 12 short processes a minute. The `rpc` fallback costs what the
  first draft said (at most 6 RPCs a minute, each a `UI_NETCONF_CMD` line).
- The daemon now reads a device figure outside the operator's login class for the first time.
  That is why figures stay tied to the operator's own health read, and why the security reviewer
  still has to agree that the shared coarse level is J-Wicket's state (D1, Spec 004 open question
  15). The case of a class that cannot read CPU mostly goes away.
- The local figure is the guest operating system's view. Whether it matches
  `show chassis routing-engine` on a virtualized routing engine such as the SRX4100's is unknown;
  Q-LOAD-04 phase 1 pairs them before any threshold is set.
- New on-box dependencies to prove: `ctypes`, or permission to run `/sbin/sysctl` from the daemon
  (Q-INST-05). `os.getloadavg()` is the standard library's and needs neither.
- One client change: the 429 hold-off key in `api.js`.
- J-Wicket backs off for load it did not cause (another administrator, a routing event). That is
  intended: it cannot fix that load and should not add to it. The banner does not blame J-Wicket.
- It does not settle `MAX_UNFILTERED`. Q-LOAD-02 still decides the normal cap; this record only adds
  a lower one under pressure.

## Would be proven wrong by

Q-LOAD-04 (adopted 2026-11-29, governance section 4.12), on the lab SRX4100 first:

- if J-Wicket's own reads are not a measurable share of routing-engine CPU even at the largest list
  it allows, the mechanism costs more (complexity, refused lists) than it saves;
- if no local source tracks `show chassis routing-engine` within its budget, the design falls back
  to the `rpc` sampler, whose own cost is then measured as the first draft planned;
- if no setting of the thresholds avoids repeated level changes at a steady load;
- if Junos turns out to offer load-aware admission or per-application limits that bound mgd's work
  for J-Wicket, layer 2 shrinks to what those do not cover (Spec 004 open question 22).

Any of the first three sends the design back to a fixed, lower list cap with no runtime sensor.
