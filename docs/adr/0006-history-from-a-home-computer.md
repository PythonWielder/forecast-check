# 6. NOAA's forecast archive was read on a home computer

Decided 2026-12-21.

**Situation.** Official forecasts since 2021 sit in 38 GB of national grid files. The project needs five points from each. The plan suggested reading them in AWS.

**Decision.** `scripts/ndfd.py` ran once on a PC and saved only those points. There is no monthly job in AWS to fill gaps.

**Result.** It cost nothing in AWS and added no part to maintain. A missed day in our own archive stays blank until someone runs the script.
