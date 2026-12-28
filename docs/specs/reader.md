# Reader

`streeteasymonitor.reader` reads StreetEasy's search results into plain listings. It needs only `requests`.

## 1. Listings
- *1.1 What a listing has*
  - **WHEN** a results page is read
  - **THEN** each listing has its StreetEasy ID, link, address with unit, neighborhood, price, bedrooms, bathrooms,
    size, building type, move-in date, location and photos, and whether the owner listed it
- *1.2 Details stored elsewhere on the page*
  - **WHEN** a listing points to its location or photos instead of holding them
  - **THEN** they are looked up on the page, and never mistaken for text that looks the same
- *1.3 Any length*
  - **WHEN** a listing has many photos, or quotes in its text
  - **THEN** it is read like any other
- *1.4 Ads*
  - **WHEN** a listing is sponsored
  - **THEN** it is marked, because ads are shown whether or not they match the search; a listing shown both ways
    counts as a listing, not an ad
- *1.5 No street*
  - **WHEN** a listing has no street
  - **THEN** the street comes from its link
- *1.6 Odd listing*
  - **WHEN** a listing's location or photos make no sense, or the listing itself can't be read, such as a price that
    isn't a number
  - **THEN** it is returned without them, or left out and counted; the others are still read. If none can be read, that
    is an error

## 2. Searching
- *2.1 Filters*
  - **WHEN** price, bedrooms, bathrooms, areas or amenities are given
  - **THEN** each is in the search address, spelled the way StreetEasy accepts, and results are newest first
- *2.2 Unknown names*
  - **WHEN** an amenity, or one of several areas, isn't known
  - **THEN** that is an error; a single unknown area is taken as one of StreetEasy's own short names
- *2.3 Several pages*
  - **WHEN** more than one page is asked for
  - **THEN** they are read in order with a pause between, each listing is returned once, and reading stops at the last
    page or when a page adds nothing new
- *2.4 Unreadable page*
  - **WHEN** a page has no results data, or fails to load
  - **THEN** that is an error; a search that matches nothing is not

## 3. Refusals
- *3.1 One refusal*
  - **WHEN** StreetEasy answers 403 or 429 once
  - **THEN** the page is asked for once more, 45 seconds later
- *3.2 Refused*
  - **WHEN** it refuses twice, or shows a captcha
  - **THEN** nothing more is asked in that run, and every later search says why; a captcha is never retried

## 4. Reading back over a gap
- *4.1 Far enough*
  - **WHEN** the newest listing known before the gap is given
  - **THEN** pages are read until three in a row hold only older ones, ads aside, and never fewer than a given
    minimum or more than a limit (150 unless told)
- *4.2 Out of time*
  - **WHEN** the deadline passes
  - **THEN** no further page is read, and the results say they were cut short and which page to carry on from, never one
    before the page this read was to resume from
- *4.3 Carrying on*
  - **WHEN** a read is resumed from a page
  - **THEN** the three newest pages are read, then on from three pages before that one
