# Settings

Searches and email settings live in `settings.toml`; `settings.example.toml` shows every setting. The email password is
`SMTP_PASSWORD` in `.env`. Both files, and the `data/` folder, are in the folder the command runs in, or in `--folder`.

## 1. The settings file
- *1.1 Several searches*
  - **WHEN** the file has several `[[search]]` sections
  - **THEN** each is a search with its own name, filters and texts to skip
- *1.2 Mistakes*
  - **WHEN** a setting is missing, misspelled, of the wrong kind, or names an area or amenity StreetEasy doesn't have
  - **THEN** the message says which setting in which search, and nothing is fetched
- *1.3 The example works*
  - **WHEN** `settings.example.toml` is copied as it is
  - **THEN** it is valid
- *1.4 No password*
  - **WHEN** there is an `[email]` section but no `SMTP_PASSWORD`, or one with characters it can't have
  - **THEN** the command says so, and nothing is fetched
