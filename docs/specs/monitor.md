# Monitor

`streeteasy-monitor check` runs every search in the settings once and sends what is new. Cron runs it on a schedule. It
never contacts anyone about a listing.

## 1. New listings
- *1.1 First run*
  - **WHEN** a search runs for the first time, or its filters were changed
  - **THEN** what is already listed is noted, not sent
- *1.2 New listing*
  - **WHEN** a later run finds a listing for the first time
  - **THEN** it is sent once, however many searches or runs find it
- *1.3 Reading back*
  - **WHEN** a search has run before
  - **THEN** it reads back to the newest listing it knew then, up to 20 pages
- *1.4 Left out*
  - **WHEN** a listing is an ad, or its address or neighborhood contains a text the search skips
  - **THEN** it isn't sent
- *1.5 New search beside an old one*
  - **WHEN** a search running for the first time and an older one both find a new listing
  - **THEN** it is still sent

## 2. Sending
- *2.1 Email*
  - **WHEN** there are new listings and an `[email]` section
  - **THEN** one email lists them all, newest first, with address, price, bedrooms, neighborhood and link
- *2.2 No email settings*
  - **WHEN** there is no `[email]` section
  - **THEN** they are printed
- *2.3 Sending fails*
  - **WHEN** the email can't be sent
  - **THEN** its listings go out with the next run, and the command exits with 1

## 3. Failures
- *3.1 One search fails*
  - **WHEN** a search can't be read
  - **THEN** the reason is printed, the others still run, and the command exits with 1
