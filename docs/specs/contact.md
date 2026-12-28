# Contacting

Sends one question about one listing through StreetEasy's own contact form, when someone presses its Contact button on
the web page. Nothing else sends messages.

## 1. Sending
- *1.1 What is sent*
  - **WHEN** a listing is contacted
  - **THEN** the form for that listing is opened, then sent with the name, email, message and phone from `.env`; the
    phone may be left out
- *1.2 Sent*
  - **WHEN** StreetEasy's answer says the message was accepted
  - **THEN** it counts as sent, and the answer's name for who gets it is returned
- *1.3 Not sent*
  - **WHEN** the form doesn't open, or StreetEasy turns the message down
  - **THEN** that is an error with the reason, whatever the HTTP status
- *1.4 Unclear*
  - **WHEN** the message goes out but no clear answer comes back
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
  - **THEN** the page says to check for a confirmation email, and the listing counts as contacted
- *2.4 No details*
  - **WHEN** NAME, EMAIL or MESSAGE is missing from `.env`
  - **THEN** there are no Contact buttons, the page says what to set, and nothing can be sent
- *2.5 Only this page*
  - **WHEN** another website tries to use the page
  - **THEN** requests without the page's token, or under another host name, are refused
