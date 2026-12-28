# Storage

What the monitor remembers is in a SQLite file, `data/db.sqlite3`.

## 1. Listings
- *1.1 First use*
  - **WHEN** the file doesn't exist
  - **THEN** it is created, empty
- *1.2 Stored once*
  - **WHEN** a listing that is already stored is found again
  - **THEN** nothing about it changes
- *1.3 Contacted listings*
  - **WHEN** contacted listings are read
  - **THEN** only those are returned, the last one contacted first
- *1.4 Contacted once*
  - **WHEN** a listing is claimed to be contacted
  - **THEN** that works once: not again, not for a listing that isn't stored, and again only after the claim is undone.
    One whose message was sent can't be undone, and an attempt that was undone too early can't undo a later one

## 2. Upgrade
- *2.1 Database from 2024*
  - **WHEN** a database from the 2024 version is opened
  - **THEN** its listings are kept and count as contacted, at the time they were
- *2.2 Once*
  - **WHEN** an upgraded database is opened again
  - **THEN** nothing changes
