# Bug Memory

This is the shared, provider-neutral bug register. Read [how work is managed](../WORK_MANAGEMENT.md) before starting or handing off work. Use [the template](TEMPLATE.md) for new records.

As recorded September 15, 2026: **5 open bug groups, 4 fixes verified on dev.** Claude Code fixed TW-BUG-0001 and TW-BUG-0002 on dev (main `99bce08d`). Codex independently verified both fixes and Afshin confirmed they worked; evidence is linked in each record. The five open records have no implementation owner; all are P2. Recording these bugs does not authorize their repair.

| ID | Priority | Status | User-visible issue |
|---|---|---|---|
| [TW-BUG-0001](TW-BUG-0001.md) | P1 | verified on dev | Mobile Rotation Can Crash the Viewer |
| [TW-BUG-0002](TW-BUG-0002.md) | P1 | verified on dev | The Right Resize Edge Can Change the Duration Without a Drag |
| [TW-BUG-0003](TW-BUG-0003.md) | P2 | open | Starting on the Chart's Last Date Puts the Highlight on the Left |
| [TW-BUG-0004](TW-BUG-0004.md) | P2 | open | Jan-Dec Highlights the Whole Year for Some PE Selections |
| [TW-BUG-0005](TW-BUG-0005.md) | P2 | open | February 29 Breaks the Date and Data Display |
| [TW-BUG-0006](TW-BUG-0006.md) | P2 | open | Invalid Typed Dates Can Blank the Chart |
| [TW-BUG-0007](TW-BUG-0007.md) | P2 | open | A Failed Trend Request Leaves an Empty Placeholder |
| [TW-BUG-0008](TW-BUG-0008.md) | P1 | verified on dev | Retained category labels garble a replaced trend curve |
| [TW-BUG-0009](TW-BUG-0009.md) | P2 | verified on dev | In-range start changes recenter the rolling chart |
| [TW-BUG-0010](TW-BUG-0010.md) | P2 | verified on dev | SMN daily edition counts an unfinished engine observation; publication held |

| [TW-BUG-0011](TW-BUG-0011.md) | P2 | verified | SMN review homepage hides retained earlier articles |

| [TW-BUG-0012](TW-BUG-0012.md) | P3 | verified on dev | AI future-entry message incorrectly blames time length |

| [TW-BUG-0013](TW-BUG-0013.md) | P2 | open | LRCX 60-day AI checkpoint fails profile validation |

Status belongs in each record and this index; update both together. Preserve resolved records and reopen recurrences. Verification is environment-specific. See the evidence setup for limitations; the audit was not an exhaustive guarantee and production was not tested.

| [TW-BUG-0014](TW-BUG-0014.md) | P2 | verified on dev | SMN comparison disclosure assumes twenty observed years |

| [TW-BUG-0015](TW-BUG-0015.md) | P2 | verified on Dev | Median labels overlap seasonal bars |
| [TW-BUG-0016](TW-BUG-0016.md) | P2 | code integrated; Dev activation blocked | SMN drops a flat year; TradeWave tie convention conflicts with current output |
| [TW-BUG-0017](TW-BUG-0017.md) | P2 | verified on dev (API) | TradeWave counts a flat long return as a loss |
| [TW-BUG-0018](TW-BUG-0018.md) | P2 | verified on dev | Wave Info displays SMA 50 where Sharpe Ratio belongs |
| [TW-BUG-0019](TW-BUG-0019.md) | P2 | open | Mobile Wave Stats shows raw Sharpe Ratio2 row |

| [TW-BUG-0020](TW-BUG-0020.md) | P2 | verified on dev | Scenario import heading spacing, phone layout and no-em-dash copy |

| [TW-BUG-0021](TW-BUG-0021.md) | P2 | verified on dev | CSP blocks Cloudflare Web Analytics beacon |

| [TW-BUG-0022](TW-BUG-0022.md) | P3 | deferred | Wave Viewer toolbar text slightly small at preferred zoom |

| [TW-BUG-0023](TW-BUG-0023.md) | P2 | verified on dev | Scenario Studio used a green palette instead of the TradeWave color scheme |

| [TW-BUG-0024](TW-BUG-0024.md) | P2 | in-progress | API scan load qualification fails intermittently after restart; blocks SMN auth promotion |

| [TW-BUG-0025](TW-BUG-0025.md) | P2 | verified on dev | SMN private editor images/charts restored; original MSFT draft/assets unchanged, anonymous access denied |

| [TW-BUG-0026](TW-BUG-0026.md) | P2 | verified on Dev | Mobile bar chart More control does not open extra controls |
| [TW-BUG-0027](TW-BUG-0027.md) | P1 | in-progress; October 9 six public and newsletter provider-sent | 21d1376 deployed; six public and one campaign 136 sent, delivery unknown; 49 jobs retained; 168 source + 81 operator checks; 21:21 all five timers active and automatic protected-day smoke passed; 21:37 disk headroom 295 MB, durable retention/alerts and three new scheduled weekdays remain |

| [TW-BUG-0028](TW-BUG-0028.md) | P2 | complete candidate privately verified; activation blocked | Webinar notification signup drops published Zoom link; scoped release provenance required |

| [TW-BUG-0029](TW-BUG-0029.md) | P3 | verified on dev | Wave Viewer Bias square and Help icon aligned |

| [TW-BUG-0030](TW-BUG-0030.md) | P3 | verified on dev | Desktop Reminder pill and bell aligned across viewport heights |

| [TW-BUG-0031](TW-BUG-0031.md) | P2 | verified on dev | SMN chart images omit the security identity and use unreadably small text |

| [TW-BUG-0032](TW-BUG-0032.md) | P2 | verified on dev | Published admin lists hidden by default for regular users |

| [TW-BUG-0033](TW-BUG-0033.md) | P2 | verified on Dev | Watchlist CSV rejects valid US ADRs accepted manually |
| [TW-BUG-0034](TW-BUG-0034.md) | P1 | verified on production | Fresh hero generation restored; nine October 14/15 images generated and verified live |


| [TW-BUG-0035](TW-BUG-0035.md) | P1 | verified on Dev | Manual watchlist validation accepts a different ticker from provider search |

| [TW-BUG-0036](TW-BUG-0036.md) | P2 | open, reproduced on Dev | IBM missing historical dividend adjustment; updater appends mixed vintages |

| [TW-BUG-0037](TW-BUG-0037.md) | P1 | fixed on branch, dev verification pending | Explorer row click leaves the chart blank when the pattern started before today |
| [TW-BUG-0038](TW-BUG-0038.md) | P1 | fixed on branch, dev verification pending | Explorer row click leaves the chart blank on weekends and holidays (row dated after today) |
| [TW-BUG-0039](TW-BUG-0039.md) | P1 | verified on dev | Shared report link says "SPX is not found" for a reader on a lower plan |
| [TW-BUG-0040](TW-BUG-0040.md) | P1 | open | Production daily pick and scorecard frozen since 2026-09-16: old prod ML scorer /health has no data_as_of, so the publication gate defers every pick |
