# Workshop data dictionary

`hub` lists service locations. `work` has one row per work order, linked to its hub by `hid`. `charge` records parts or labor against an order, linked by `wid`.

| Column | Code | Meaning |
|---|---|---|
| `work.kind` | `T3` | Repair |
| `work.kind` | `L6` | Inspection |
| `work.kind` | `Q1` | Calibration |
| `work.phase` | `F4` | Queued |
| `work.phase` | `J9` | In progress |
| `work.phase` | `B2` | Completed |
| `work.phase` | `M5` | Cancelled |
| `charge.code` | `D7` | Billable labor, in minutes |
| `charge.code` | `G1` | Nonbillable labor, in minutes |
| `charge.code` | `Y5` | Parts issued, in units |
| `charge.code` | `P8` | Parts returned, in units |

`charge.qty` stores positive integers as text. Convert it to an integer before comparing or adding it. Parts issued add to usage, and returns subtract from usage. `work.opened_on` uses `YYYY-MM-DD`.
