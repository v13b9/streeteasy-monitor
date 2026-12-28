# Web page

A page on the user's own computer with a search form and the listings contacted so far.

## 1. The page
- *1.1 Shows listings*
  - **WHEN** the page is opened
  - **THEN** it shows the form and every contacted listing with its address, neighborhood and price
- *1.2 Runs a search*
  - **WHEN** the form is sent with valid values
  - **THEN** the search runs with those values and listings that haven't been contacted are shown, without ads, with links to
    StreetEasy
- *1.3 Invalid form*
  - **WHEN** a required value is missing
  - **THEN** no search runs, and the page says what is wrong
- *1.4 Search fails*
  - **WHEN** StreetEasy refuses or its page can't be read
  - **THEN** the page says why

## 2. Safe to run
- *2.1 This computer only*
  - **WHEN** the page is started
  - **THEN** only this computer can reach it, and the debugger is off
- *2.2 Secret key*
  - **WHEN** the page starts without a `SECRET_KEY` setting
  - **THEN** it makes a random one, never one written in the code
