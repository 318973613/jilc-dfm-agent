# EPRJ2 PCB parser

`.eprj2` is read from SQLite `documents.dataStr` where `docType=3`; PCB dimensions are stored in mil and converted with 0.0254 mm/mil. Record positions below are zero-based array indices (the human format-document ordinal is one-based). Field names and semantics follow the official [PCB primitive](https://prodocs.lceda.cn/cn/format/pcb/shape/), [pad/via](https://prodocs.lceda.cn/cn/format/pcb/pad_via/), and [text](https://prodocs.lceda.cn/cn/format/pcb/text/) pages.

| Record | Index | Meaning | Source |
|---|---:|---|---|
| LINE | 3,4,5-8,9 | net, layer, start/end xy, width | PCB shape / LINE |
| ARC | 3-10 | net, layer, start/end xy, sweep angle, width | PCB shape / ARC |
| VIA | 3,5-8 | net, center xy, drill diameter, copper diameter | PCB pad/via / VIA |
| PAD | 3,4,6-9 | net, layer, center xy, hole description, default pad shape description | PCB pad/via / PAD |
| PAD nested shape | 0-2 | shape token and dimensions (ROUND/RECT width-height; NGON diameter-count; POLY reference) | PCB pad/via / Pad |
| STRING | 3-6,8-10 | layer, xy, content, font size, stroke width, bbox width/height | PCB text / STRING |
| POUR | 5,6,10 | net, layer, polygon path | PCB shape / POUR |
| POLY | 3-6 | net, layer, width, path (type 11 is board outline in current projects) | PCB shape / POLY |

Pad association is inferred from the immediately preceding COMPONENT record; records with embedded component IDs are retained as provided by the stream. Optional model fields preserve compatibility with earlier JSON payloads.

## Example statistics

Counts are parsed records. The two examples without `docType=3` are reported as missing PCB documents rather than treated as empty boards.

| Example | Tracks | Vias | Pads | Text | Outline polygons | Pours | Arcs | Layers |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 3d-shell | — | — | — | — | — | — | — | — |
| fpc-reinforcement | 16 | 0 | 0 | 7 | 2 | 0 | 0 | 90 |
| color-silkscreen | 22 | 4 | 0 | 6 | 2 | 0 | 0 | 209 |
| quickstart | 98 | 0 | 1 | 19 | 1 | 0 | 0 | 119 |
| panel-print | — | — | — | — | — | — | — | — |

Machine-readable counts and DFM outputs are in each `samples/<name>/stats.json` and `check.json`. The original 3D-shell and panel-print examples contain no PCB document rows, so a PCB DFM check cannot be meaningfully run for them.

## 待规则组复核

- Existing engine checks ignore pad geometry except a circular approximation, and treats arc tracks as their endpoint chord. Reports involving these approximations should be reviewed against the native geometry.
- Examples without PCB documents cannot be checked; this is an input limitation, not an empty-board pass.
