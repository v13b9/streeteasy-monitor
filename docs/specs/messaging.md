# Messaging

Sends a question about a listing through StreetEasy's contact form. Nothing uses it yet: the Contact button comes next.

## 1. Sending
- *1.1 Two steps*
  - **WHEN** a listing is contacted
  - **THEN** a form is opened for that listing, then submitted with the name, email, phone and message it was
    given
- *1.2 Recorded*
  - **WHEN** StreetEasy accepts the message
  - **THEN** the listing is marked as contacted
- *1.3 Not accepted*
  - **WHEN** either step fails
  - **THEN** the listing isn't marked, and the next listing is still tried
