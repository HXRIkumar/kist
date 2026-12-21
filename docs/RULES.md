# The rules, and where they come from

Read on 22 December 2026 from RBI's own pages. Short extracts only; follow the links for the full text.
The lender is made up, so this shows how rules become code. It is not legal advice.

**In force today:** [RBI (Non-Banking Financial Companies - Responsible Business Conduct) Directions, 2025](https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12942), RBI/DOR/2025-26/362.

**From 1 January 2027:** [Third Amendment Directions, 2026](https://rbi.org.in/scripts/NotificationUser.aspx?Mode=0&Id=13672), RBI/2026-27/230 of 6 August 2026. It replaces paragraphs 89 to 100 with 100A to 100AB.

| Rule | Today | From 2027 | Where in the code |
|---|---|---|---|
| Hours: 08:00 to 19:00 | Para 100 | Para 100Y(4). Outside them only if the borrower "has expressly given a request" | `may_call`, `callback_problem` |
| Discuss dues only with the borrower or guarantor | Para 100 bars intruding on the privacy of family, referees and friends | Para 100Y(1), 100Z(6), which adds co-workers | `check_speech`: `debt_before_identity` |
| No threats or intimidation | Para 100 | Para 100Z(1), (5), (7) | `check_speech`: `threat` |
| Nothing false about the debt or what happens if it is not paid | Para 100 | Para 100Z(8) | `amount_not_in_ledger`, `date_not_allowed`, `concession` |
| Avoid bereavement, medical emergencies, weddings | | Para 100Y(6) | Handover reason `sensitive_time` |
| Record calls, say so, keep them six months | | Para 100P | Opening line, `RETENTION_DAYS` |
| Grievance officer's details in every communication | | Para 100AA | Payment link message |

**Not rules, but our choices**

- The agent says at once that it is an AI. RBI's [AI guidance of 10 December 2026](https://www.rbi.org.in/scripts/NotificationUser.aspx?Id=13782&Mode=0) suggests this (para 149) and is voluntary.
- A dispute stops the repayment talk. A draft of the 2026 directions required something like it; the final text does not.
- Promises up to 10 days ahead, part payments from 25% of the dues: the made-up lender's policy.
- Microfinance loans have narrower hours (09:00 to 18:00, para 91 today). This lender does not give them.

**Why "Marigold" and not "Marigold Finance":** a caller who names a finance company has already said too much to whoever picked up.

**Why not ask for the last digits of the phone number:** whoever answered the phone knows them.
