---
name: clockify
description: "Kevin's rules for planning, rebooking or writing Clockify time entries."
disable-model-invocation: true
---

# Clockify booking rules

Show every change on a calendar page with approve/reject per entry before writing to Clockify.

- No bookings on Saturday or Sunday; move weekend work to weekdays.
- At most 6 h of work at a stretch (Austrian rule; gaps under 30 min don't count), then a break of random 30–45 min. The second stretch is at most 6 h, then a 1 h–1 h 20 break around 16–17 h; keep a break the existing entries already show.
- Days end by about 22:00. Start and end times are never round: random minutes and seconds (the Clockify MCP accepts `T08:03:48`).
- On a day without the break, split the entry that sits on it and shift it and all later entries.
- Few, consolidated entries per day. Adding time to a ticket already booked that day extends its last entry; make room by shifting later entries, or trim the next entry and add those minutes to another entry of the same ticket.
- No invented tickets.
- Prefer the Clockify value when it is higher than the timekeeper's; BSC is basically correct in Clockify.
- When shifting adjacent entries, move them in an order that avoids the overlap guard.
