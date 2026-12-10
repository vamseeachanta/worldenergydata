# Private settings and private inputs

This repository is public. Logins and client files stay outside it, in paths that
`.gitignore` excludes.

## Settings file: `config/private/settings.env`

Plain `KEY=value` lines, one per line, quoted if the value has special characters. To keep
the file elsewhere, set `WED_PRIVATE_SETTINGS` to its path.

| Key | Used by |
|---|---|
| `IMO_USERNAME` | `scripts/download_imo_year_by_year.sh` and its copy in `scripts/marine_safety/` |
| `IMO_PASSWORD` | the same scripts |
| `BSEE_OUTPUT_DB_URL` | `output_bsee_db.connection_string` in `docs/modules/bsee/analysis/BSEE_analysis.yml` |

The two shell scripts load the file themselves. No current code reads `BSEE_analysis.yml`;
anything that does must fill in `${BSEE_OUTPUT_DB_URL}` before connecting.

## Client workbooks: `docs/modules/bsee/analysis/production/CLIENT_A_V30/`

The client-a V30 workbooks and scripts are kept in a private repository. To run the code
that reads them (the V30 reproduction, the drilling and completion day reports, the
workbook reconciliation and the default oil and gas price decks), copy the files into this
folder. Tests that need them are skipped when the folder is absent.
