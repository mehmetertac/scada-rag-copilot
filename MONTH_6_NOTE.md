# Month 6 note

**Date:** 2026-12-23

## One gap to close

The twin's RUL path is not yet a number I would put in front of an operator without a warning. On the serving timeline, P10/P50/P90 are out of order on a large share of T06 days, and the API sorts them silently. `/twin/score` also returns no points when the turbine is not in an operating regime. Until those two behaviors are measured and labelled on real EDP, the copilot should keep flagging them.

## One repo to deepen

**wind-digital-twin.** It is the backend the copilot now calls. The next useful work is real-data serving and an honest RUL band, not another model family.

## Deferred item to pick

The study plan's deferred-items list was not in the repos. Send it and I will pick from that list. Until then, the deferred item I would pick is the twin handover's own next step: score the named T01/T06/T09 gearbox log on a longer SCADA history, then re-export serving models.
