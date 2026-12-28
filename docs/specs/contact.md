# Contacting

Sends one question about one listing through StreetEasy's own contact form, when someone presses its Contact button on
the web page. Nothing else sends messages.

## 1. Sending
- *1.1 What is sent*
  - **WHEN** a listing is contacted
  - **THEN** the form for that listing is opened, then sent with the name, email, message and phone from `.env`, and
    from nowhere else; the phone may be left out. The page shows all of them
- *1.2 Sent*
  - **WHEN** StreetEasy's answer says the message was accepted
  - **THEN** it counts as sent, and the answer's name for who gets it is returned
- *1.3 Not sent*
  - **WHEN** the form doesn't open, StreetEasy clearly turns the message down, or it can't be reached at all
  - **THEN** that is an error with StreetEasy's reason, whatever the HTTP status
- *1.4 Unclear*
  - **WHEN** the message goes out but no clear answer comes back: a timeout, a
    redirect, a server error, or one that makes no sense
  - **THEN** it is reported as maybe sent

## 2. The Contact button
- *2.1 One listing, once*
  - **WHEN** Contact is pressed and confirmed
  - **THEN** one message is sent about that listing, the page says who it went to, and the listing moves to Contacted. A
    second press, even at the same moment, sends nothing
- *2.2 Not sent*
  - **WHEN** the message wasn't sent
  - **THEN** the page says why and the listing can be contacted again
- *2.3 Maybe sent*
  - **WHEN** it is unclear whether it was sent
  - **THEN** the page says to check for a confirmation email, and the listing counts as contacted until someone says it
    wasn't sent. The same goes for one the program was stopped in the middle of, after two minutes
- *2.4 No details*
  - **WHEN** NAME, EMAIL or MESSAGE is missing from `.env`
  - **THEN** there are no Contact buttons, the page says what to set, and nothing can be sent
- *2.5 Only this page*
  - **WHEN** another website tries to use the page
  - **THEN** requests without the page's token, or under another host name, are refused, and the page can't be shown inside
    another. The token lasts until the program restarts; the page then says to reload it
