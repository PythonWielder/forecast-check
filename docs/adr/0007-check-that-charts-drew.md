# 7. Explore checks that a chart was really drawn

Decided 2026-12-21.

**Situation.** In the test version of Safari's engine, the chart library reported success and drew nothing.

**Decision.** After the first chart, the page looks for colored lines in the picture. If there are none, it shows the same view as a table and says so.

**Result.** No visitor sees an empty box, whatever their browser claims. It depends on a drawing mode that lets the page read the picture back.
