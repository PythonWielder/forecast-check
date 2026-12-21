import { accuracyPage } from "./accuracy";
import { ready } from "./dom";
import { historyPage } from "./history";
import { nowPage } from "./now";
import { pipelinePage } from "./pipeline";

const page = document.getElementById("now") ? nowPage : document.getElementById("accuracy") ? accuracyPage : document.getElementById("history") ? historyPage : document.getElementById("pipeline") ? pipelinePage : null;
page?.().catch((error) => {
  console.error(error);
  const notice = document.getElementById("stale")!;
  notice.textContent = "Some data could not be loaded. Please try again shortly, or visit weather.gov for the forecast.";
  notice.hidden = false;
}).finally(ready);
