# Monitor

`streeteasy-monitor search` prints new listings for the search in `config.py`.

## 1. New listings
- *1.1 What is new*
  - **WHEN** a search runs
  - **THEN** it returns the matching listings that haven't been contacted, without ads
- *1.2 Extra filters*
  - **WHEN** a listing's address or neighborhood contains text from the filters in `config.py`
  - **THEN** it is left out

## 2. Command
- *2.1 Prints listings*
  - **WHEN** `streeteasy-monitor search` runs
  - **THEN** it prints each new listing's address, neighborhood, price and link, and contacts nobody
- *2.2 Search fails*
  - **WHEN** the search can't be read
  - **THEN** the reason is printed and the command exits with 1
