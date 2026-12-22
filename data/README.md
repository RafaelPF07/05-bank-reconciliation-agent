# Data folders

Nothing under `data/` is committed except this file and the `.gitkeep` files. The pre-commit hook (`scripts/check_private_data.py`) blocks attempts.

| Folder | What goes here | Committed | Claude Code can read |
|---|---|---|---|
| `synthetic/` | Output of `uv run fernrec synth` (fake bank CSV/OFX/QIF, ledger, truth) | no (regenerate from the seed) | yes |
| `processed/` | SQLite database `fernrec.db`, metric reports from synthetic runs | no | yes |
| `raw/` | Exports from the Xero Demo Company (fake data, but still kept out of git) | no | no (denied) |
| `private/` | Anything real from the pilot business: bank exports, ledger exports, Xero tokens, chase drafts, hand-labelled sets | never | no (denied) |

Rules for `private/`:
- Only with written permission from the business owner, and only on Rafael's own PC.
- Never paste its contents into a chat, an issue, a notebook output or a commit message.
- Real-data metrics leave this folder only as aggregate numbers (rates, counts), never rows.
- Delete raw exports once the labelled evaluation set is built.
