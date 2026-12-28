# Storage

Listings that were contacted are kept in a SQLite file, `data/db.sqlite3`.

## 1. Contacted listings
Each listing SHALL be stored once, by its StreetEasy ID.

- *1.1 First use*
  - **WHEN** the database doesn't exist
  - **THEN** it is created, empty
- *1.2 Stored once*
  - **WHEN** a listing that is already stored is added again
  - **THEN** nothing changes
- *1.3 Newest first*
  - **WHEN** the listings are read
  - **THEN** the one contacted last comes first
